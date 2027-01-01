"""Investigation agent. The language model decides which evidence to collect next, but it can only pick from the actions below;
each one runs normal GeoPulse code and returns numbered evidence. Steps are limited and logged. The final report is written
from the collected evidence only, checked by `grounding`, and its uncertainty level comes from countable facts."""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from collections import Counter
import json
import re
from typing import Any, Callable

from . import event_store, intelligence, llm, rag
from .evidence import event_items, label, landcover_item, landcover_years, related_events
from .geo import area_km2, bbox_to_polygon, roi_bounds
from .grounding import CONTEXT, OBSERVATION, PREDICTION, Evidence, as_prompt, check_claims, number, uncertainty_level

MAX_STEPS = 8
FREE_STEPS = 2
ACTIONS = {
    "list_events": "find the stored change events of the area (those that fit the question first)",
    "event_history": "all detections, dates and history of one event (needs event_id)",
    "compare_dates": "the satellite index inside one event on two dates (needs event_id, date_a, date_b)",
    "related_events": "other events within 500 m of one event (needs event_id)",
    "landcover_history": "yearly land-cover maps since 2017 for one event, or for the whole area without event_id",
    "radar_check": "independent Sentinel-1 radar comparison before and after one event (needs event_id, takes about a minute)",
    "area_timeline": "changed land per year and kind in the area, with the years that were analysed",
    "optical_radar": "how many optical changes of the area are also seen by radar, and the other way round",
    "similar_events": "stored events elsewhere that are most like one event (needs event_id)",
    "area_prediction": "the stored prediction of built-up land for the area",
    "search_records": "search all stored records and documents (needs query)",
    "forecast": "the stored forecast of one event (needs event_id)",
    "finish": "stop collecting and write the report",
}
# Which signals a question is about, so that the investigation starts with events that can answer it and not only with the largest ones.
TOPICS = {("new_construction_signal", "builtup_or_bare_increase_signal"): r"\b(build|built|construct|hous|urban|cit(y|ies)|settle|industr)",
          ("vegetation_loss_signal", "vegetation_gain_signal"): r"\b(plant|vegetat|tree|forest|mangrove|green|crop|farm|field|deforest)",
          ("water_increase_signal", "water_decrease_signal"): r"\b(water|flood|lake|river|reservoir|coast|shore)",
          ("radar_backscatter_increase_signal", "radar_backscatter_decrease_signal"): r"\b(radar|rough)"}
# What a question needs before it can be answered. These steps come first; the language model decides about the rest.
NEEDS = (("development over the years", r"\b(year|years|when|develop\w*|over time|since|trend|history|timeline|how fast|grow\w*|most|began|started?)\b", "area_timeline"),
         ("optical against radar", r"\b(radar|sar|sentinel-1|confirm\w*|sure|certain|reliable)\b", "optical_radar"),
         ("similar events", r"\b(similar|alike|comparable|elsewhere|other cases|like this|before)\b", "similar_events"),
         ("prediction", r"\b(future|will|predict\w*|forecast\w*|next (few )?\w* ?years?|20(2[7-9]|3\d))\b", "area_prediction"))
ABOUT_YEARS = re.compile(r"\b(years?|develop\w*|over time|trend|timeline)\b", re.I)
KIND_NAMES = {"building": "building", "vegetation": "vegetation", "water": "water", "radar": "radar"}
USES = {"compare_dates": ("event_id", "date_a", "date_b"), "search_records": ("query",), "list_events": (), "area_timeline": (), "optical_radar": (), "area_prediction": ()}   # all other actions use only event_id
PLAN_SCHEMA = {"type": "object", "additionalProperties": False, "required": ["reason", "action", "event_id", "query", "date_a", "date_b"], "properties": {
    "reason": {"type": "string", "maxLength": 160}, "action": {"type": "string", "enum": list(ACTIONS)}, "event_id": {"type": "string", "maxLength": 40},
    "query": {"type": "string", "maxLength": 120}, "date_a": {"type": "string", "maxLength": 10}, "date_b": {"type": "string", "maxLength": 10}}}
# One text for planning and for the report, and in every request the question and the evidence come first and only ever grow at the end. The model server
# keeps what it has read, so each piece of evidence is read once and not again at every step.
SYSTEM = (rag.SYSTEM + "\n\nYou work on one investigation. The last lines of each message say whether to choose the next action or to write the report.\n"
          "Choosing: exactly one action that adds missing evidence for the question. Do not repeat a done action. Look at the events first, then at the history of the most important ones, "
          "then check them with an independent source (radar or land cover). Use an empty string for unused fields.\nActions:\n" + "\n".join(f"- {k}: {v}" for k, v in ACTIONS.items()))
REPORT_TASK = ("Write the investigation report: findings first, then the timeline, connections between events, possible explanations (kind interpretation) and one conclusion. "
               "The first finding answers the question directly. Each statement is one or two short sentences about one event or one point that no other statement covers. Name the events, places, dates and sizes that the evidence gives. If the evidence answers only a part, say which part.")
READ_CHARS = 9000
REPORT_SCHEMA = {"type": "object", "additionalProperties": False, "required": ["claims"], "properties": {"claims": {"type": "array", "minItems": 3, "maxItems": 7, "items": {
    "type": "object", "additionalProperties": False, "required": ["section", "text", "kind", "evidence"], "properties": {
        "section": {"type": "string", "enum": ["finding", "timeline", "connection", "explanation", "conclusion"]}, "text": {"type": "string", "maxLength": 320},
        "kind": {"type": "string", "enum": ["observation", "interpretation", "prediction"]},
        "evidence": {"type": "array", "minItems": 1, "maxItems": 4, "items": {"type": "string", "pattern": "^E[0-9]{1,2}$"}}}}}}}


class Investigation:
    def __init__(self, question: str, geometry: dict | None, event_id: str | None = None, *, radar: Callable | None = None, landcover: Callable = landcover_years,
                 prediction: Callable[[dict], dict | None] = lambda geometry: None, say: Callable[[str, float], None] = lambda m, f: None,
                 partial: Callable[[dict], None] | None = None):
        self.partial = partial
        self.question, self.geometry, self.event_id = question, geometry, event_id
        self.items: list[Evidence] = []
        self.steps: list[dict] = []
        self.events: dict[str, dict] = {}
        self.done: set[str] = set()
        self.say, self.landcover, self.radar = say, landcover, radar or radar_check
        self.focus: list[str] = [event_id] if event_id else []   # the events that the evidence names, most fitting first
        self.radar_agrees: dict[str, bool | None] = {}
        self.prediction = prediction
        low = question.lower()
        self.kinds = sorted({intelligence.FAMILY[c] for cs, words in TOPICS.items() if re.search(words, low) for c in cs} - {"radar"})
        self.plan = [{"need": n, "action": a, "status": "open"} for n, words, a in NEEDS if re.search(words, low) and not (n == "optical against radar" and event_id)]

    @property
    def area(self) -> dict:
        """The investigated area. For a single event it is the event with 1 km around it."""
        if self.geometry is not None:
            return self.geometry
        w, s, e, n = self._event(self.event_id)["bbox"]
        return bbox_to_polygon(w - 0.01, s - 0.01, e + 0.01, n + 0.01)

    def _rank(self, evs: list[dict]) -> list[dict]:
        """Up to five events with a signal that the question asks about, best supported first, and the largest others."""
        cats = {c for cs, words in TOPICS.items() if re.search(words, self.question.lower()) for c in cs}
        size = lambda e: e.get("affected_area_ha") or 0
        fit = sorted((e for e in evs if e["change_category"] in cats), key=lambda e: (-min(_detectors(e), 2), -min(_dates(e), 3), -size(e)))[:5]
        used = {e["event_id"] for e in fit}
        return fit + sorted((e for e in evs if e["event_id"] not in used), key=lambda e: -size(e))[:2 if fit else 6]

    # ---------------------------------------------------------------- actions
    def _event(self, eid: str) -> dict:
        ev = event_store.get_change_event(eid.strip())
        if ev is None:
            raise ValueError(f"event '{eid}' does not exist")
        if self.geometry is not None and eid not in self.events:
            w, s, e, n = roi_bounds(self.geometry)
            b = ev["bbox"]
            if b[2] < w or b[0] > e or b[3] < s or b[1] > n:
                raise ValueError("this event is outside the investigated area")
        self.events[ev["event_id"]] = ev
        return ev

    def do(self, a: dict) -> list[Evidence]:
        act = a["action"]
        if act == "list_events":
            if self.geometry is None:
                evs = [self._event(self.event_id)]
            else:
                evs = self._stored()
            if not evs:
                return [Evidence(OBSERVATION, "No change event is stored for this area.", "GeoPulse event database", None, {})]
            top = self._rank(evs)
            self.focus = [e["event_id"] for e in top]
            for e in top:
                self.events[e["event_id"]] = e
            found = intelligence.find(geometry=self.area, limit=1)
            rows = found["by_category"] or [{"category": e["change_category"], "events": 1, "area_ha": e.get("affected_area_ha") or 0} for e in evs]
            return [Evidence(OBSERVATION, f"{found['total'] or len(evs)} change events are stored for this area: " + "; ".join(f"{r['events']} of type '{label(r['category'])}' with {r['area_ha']:.2f} ha in total" for r in rows) + ".",
                             "GeoPulse event database", None, {"count": found["total"]})] + [
                Evidence(OBSERVATION, f"Event {e['event_id']}: {label(e['change_category'])}, {e.get('affected_area_ha') or 0:.2f} ha, at {place(e)}, first seen {e['first_observed_at']}, last supported {e['last_observed_at']}, "
                         f"seen on {_dates(e)} date{"" if _dates(e) == 1 else "s"} by {_detectors(e)} detector{"" if _detectors(e) == 1 else "s"}.", f"GeoPulse event {e['event_id']}", e["last_observed_at"], {"event_id": e["event_id"]}) for e in top]
        if act == "area_timeline":
            years = intelligence.timeline(geometry=self.area, families=self.kinds or None)
            if not years:
                raise ValueError("no dated change is stored for this kind")
            looked = intelligence.coverage(self.area)["years"]
            kinds: dict[str, dict[int, float]] = {}
            for y in years:
                for c, v in y["by_category"].items():
                    kinds.setdefault(c, {})[y["year"]] = v["area_ha"]
            out = []
            for c, v in sorted(kinds.items(), key=lambda kv: -sum(kv[1].values()))[:4]:
                top_year = max(v, key=v.get)
                out.append(Evidence(OBSERVATION, f"Land with {label(c)} per year in the area: " + ", ".join(f"{y} {a:.1f} ha" for y, a in sorted(v.items())) + f". The most was in {top_year} with {v[top_year]:.1f} ha. Images of {', '.join(map(str, looked))} were compared.",
                                    "GeoPulse event database", f"{max(v)}-12-31", {"years": sorted(v)}))
            return out
        if act == "optical_radar":
            return [self._optical_radar()]
        if act == "similar_events":
            ev = self._event(a["event_id"])
            rows = intelligence.similar(ev["event_id"], elsewhere=True) or intelligence.similar(ev["event_id"])
            if not rows:
                return [Evidence(OBSERVATION, f"No other stored event resembles {ev['event_id']} in kind, size, duration and season.", "GeoPulse event database", None, {"event_id": ev["event_id"]})]
            return [Evidence(OBSERVATION, f"Most like event {ev['event_id']} ({label(ev['change_category'])}, {ev.get('affected_area_ha') or 0:.2f} ha) in kind, size, duration and season: " + "; ".join(
                f"{r['event_id']}{' in ' + r['place'] if r.get('place') else ''}, {r['area_ha']:.2f} ha, first seen {r['first']}" for r in rows[:4]) + ". Likeness does not prove the same cause.", "GeoPulse event database", None, {"event_id": ev["event_id"], "related": [r["event_id"] for r in rows]})]
        if act == "area_prediction":
            r = self.prediction(self.area)
            if not r:
                raise ValueError("no prediction is stored for this area; one can be started under Predictions")
            last = r["history"][-1]
            return [Evidence(PREDICTION, f"Built-up land in {r['roi']['name']}: {last['built_ha']:.0f} ha were mapped in {last['year']}. Predicted: " + "; ".join(f"{h['built_ha']:.0f} ha in {h['year']} (80 % range {h['low_ha']:.0f} to {h['high_ha']:.0f} ha{'' if h['tested_horizon'] else ', this far ahead is untested'})" for h in r["horizons"]) + ".",
                             "GeoPulse built-up prediction", None, {"prediction": r.get("prediction_id")})]
        if act == "event_history":
            return event_items(self._event(a["event_id"]), max_detections=5, with_forecast=False)
        if act == "compare_dates":
            ev = self._event(a["event_id"])
            out = []
            da, db = sorted((date.fromisoformat(a["date_a"]), date.fromisoformat(a["date_b"])))
            for name, rows in (ev.get("observation_series") or {}).items():
                near = [min(rows, key=lambda r: abs((date.fromisoformat(r["date"]) - d).days)) for d in (da, db)]
                if near[0]["date"] != near[1]["date"]:
                    out.append(f"{name.upper()} {near[0]['mean']:.2f} on {near[0]['date']} and {near[1]['mean']:.2f} on {near[1]['date']}")
            if not out:
                raise ValueError("no stored observations on two different dates for this event")
            return [Evidence(OBSERVATION, f"Inside event {ev['event_id']}: " + "; ".join(out[:4]) + ".", "Satellite series of this event", None, {"event_id": ev["event_id"]})]
        if act == "related_events":
            ev = self._event(a["event_id"])
            rel = related_events(ev)
            if not rel:
                return [Evidence(OBSERVATION, f"No other event lies within 500 m of {ev['event_id']}.", "GeoPulse event database", None, {"event_id": ev["event_id"]})]
            return [Evidence(OBSERVATION, f"Within 500 m of {ev['event_id']}: " + "; ".join(f"{r['event_id']} ({label(r['change_category'])}), {r['distance_m']} m away, first seen {r['first_observed_at']}" for r in rel[:5])
                             + ". Being near does not prove a common cause.", "GeoPulse event database", None, {"event_id": ev["event_id"], "related": [r["event_id"] for r in rel]})]
        if act == "landcover_history":
            if a.get("event_id"):
                ev = self._event(a["event_id"])
                g, where = ev["geometry"], f"inside event {ev['event_id']}"
            else:
                g, where = self.geometry or self._event(self.event_id)["geometry"], "for the whole area"
            if area_km2(g) > 2500:
                raise ValueError("the area is too large for this step")
            years = self.landcover(g)
            if not years:
                raise ValueError("no land-cover map covers this place")
            return [landcover_item(years, a.get("event_id") or None, where)]
        if act == "radar_check":
            ev = self._event(a["event_id"])
            r = self.radar(ev)
            self.radar_agrees[ev["event_id"]] = r["agrees"]
            return [Evidence(OBSERVATION, r["text"], "Sentinel-1 radar (Copernicus, AWS open data)", r.get("date"), {"event_id": ev["event_id"], "item_ids": r.get("scenes", [])})]
        if act == "search_records":
            if not a.get("query"):
                raise ValueError("the search needs a query")
            res = rag.retrieve(a["query"], 3, bbox=list(roi_bounds(self.geometry)) if self.geometry else None, understand_question=False)
            if not res["items"]:
                raise ValueError("nothing found")
            return [Evidence(rag.KINDS[d["kind"]], f"{d['title']}. {d['text']}"[:900], d["source"], d["date_end"], {"doc_id": d["doc_id"], "url": d["url"]}) for d in res["items"]]
        if act == "forecast":
            ev = self._event(a["event_id"])
            f = [e for e in event_items(ev) if e.kind == PREDICTION]
            return f or [Evidence(CONTEXT, f"No forecast exists for {ev['event_id']}: {(ev.get('forecast') or {}).get('reason', 'not calculated')}.", "GeoPulse event forecast", None, {"event_id": ev["event_id"]})]
        raise ValueError(f"unknown action {act}")

    def _stored(self) -> list[dict]:
        """The events worth reading in full: the most important and the largest ones, first those of the kind that was asked about."""
        ids: list[str] = []
        for fam in ([self.kinds] if self.kinds else []) + [None]:
            for sort in ("largest", "priority"):
                ids += [e["event_id"] for e in intelligence.find(geometry=self.area, families=fam, sort=sort, limit=25)["events"]]
        evs = [event_store.get_change_event(i, with_history=False) for i in dict.fromkeys(ids)]
        return [e for e in evs if e]

    def _optical_radar(self) -> Evidence:
        """Two independent sensors compared by place: does an optical change overlap one that radar saw, and the other way round?"""
        import shapely

        cov = intelligence.coverage(self.area)
        if "sar" not in cov["detectors"]:
            raise ValueError("this area was never analysed with radar")
        rows = intelligence.find(geometry=self.area, limit=1_000_000)["events"]
        with event_store._connect() as c:
            data = c.execute("SELECT event_id, geometry_geojson, (CASE WHEN doc_json LIKE '%sar-logratio%' THEN 1 ELSE 0 END) AS sar FROM tm_events WHERE event_id IN (SELECT value FROM json_each(?))", (json.dumps([r["event_id"] for r in rows]),)).fetchall()
        fam = {r["event_id"]: r["family"] for r in rows}
        opt = [(shapely.make_valid(shapely.from_geojson(d[1])), bool(d[2])) for d in data if fam[d[0]] != "radar"]
        rad = [shapely.make_valid(shapely.from_geojson(d[1])) for d in data if fam[d[0]] == "radar"]
        if not opt or not (rad or any(s for _, s in opt)):
            raise ValueError("only one of the two sensors has stored changes here")
        tree = shapely.STRtree(rad) if rad else None
        both = sum(s or bool(tree is not None and len(tree.query(g, predicate="intersects"))) for g, s in opt)
        otree = shapely.STRtree([g for g, _ in opt])
        rad_both = sum(bool(len(otree.query(g, predicate="intersects"))) for g in rad)
        return Evidence(OBSERVATION, f"Radar also shows change at {both} of {len(opt)} places where the optical images show change ({100 * both / len(opt):.0f} %). Of {len(rad)} changes found first by radar, {rad_both} overlap an optical change. "
                        "Radar sees rough surfaces and structures and hardly sees a change of plant colour, so a missing match does not disprove a change.", "Sentinel-2 and Sentinel-1 results of GeoPulse", None, {"both": both, "optical": len(opt)})

    def _not_enough(self) -> dict | None:
        """The question is about a kind of change that is not stored here. Says whether it was looked for, and stops."""
        if self.event_id or not self.kinds or any(p["action"] == "area_prediction" for p in self.plan):
            return None
        if intelligence.find(geometry=self.area, families=self.kinds, limit=1)["total"]:
            return None
        cov = intelligence.coverage(self.area)
        need = {"building": {"cnn"}, "vegetation": {"index"}, "water": {"index"}}
        looked = all(need[k] & set(cov["detectors"]) and (k != "water" or any(r["index"] == "mndwi" for r in cov["runs"])) for k in self.kinds)
        kinds = " or ".join(KIND_NAMES[k] for k in self.kinds)
        if looked:
            return {"message": f"No {kinds} change is stored here, although the area was analysed for it on images of {', '.join(map(str, cov['years']))}. There is nothing to investigate."}
        return {"message": f"The stored evidence cannot answer this: the area has not been analysed for {kinds} change yet.", "suggestion": {"action": "analyse", "kinds": self.kinds}}

    def run_action(self, a: dict, planned_by: str) -> None:
        a = {k: v for k, v in a.items() if k in ("action", "reason", *USES.get(a["action"], ("event_id",)))}
        key = json.dumps([a["action"], *(a.get(k) or "" for k in ("event_id", "query", "date_a", "date_b"))])
        t = datetime.now(timezone.utc)
        step = {"n": len(self.steps) + 1, "action": a["action"], "arguments": {k: a[k] for k in ("event_id", "query", "date_a", "date_b") if a.get(k)}, "reason": a.get("reason"), "planned_by": planned_by,
                "started_at": t.isoformat(timespec="seconds")}
        if key in self.done:
            step.update(status="skipped", result="already done")
        else:
            self.done.add(key)
            self.say(f"Step {step['n']}: {ACTIONS[a['action']].split(' (')[0]}", min(0.1 + 0.09 * step["n"], 0.8))
            try:
                known = {e.text for e in self.items}
                new = [e for e in self.do(a) if e.text not in known]
                self.items += new
                number(self.items)
                step.update(status="ok", result=f"{len(new)} evidence items", evidence=[e.id for e in new])
            except Exception as exc:  # a failed step is part of the record; the investigation goes on without it
                step.update(status="failed", result=f"{type(exc).__name__}: {str(exc)[:200]}")
        step["seconds"] = round((datetime.now(timezone.utc) - t).total_seconds(), 1)
        self.steps.append(step)

    # ---------------------------------------------------------------- loop and report
    def run(self, max_steps: int = MAX_STEPS) -> dict[str, Any]:
        first = {"action": "event_history", "event_id": self.event_id} if self.event_id else {"action": "list_events"}
        self.run_action(first | {"reason": "Start with what is already known."}, "fixed first step")
        calls: list[dict] = []
        stop = self._not_enough() if self.events else None
        if stop:
            return self._empty(calls, stop)
        for p in self.plan:
            self.run_action({"action": p["action"], "event_id": self._main_event() or "", "reason": f"The question asks about {p['need']}."}, "needed by the question")
            p["status"] = "covered" if self.steps[-1]["status"] == "ok" else "not available"
        if self.partial and any(self._counted().values()):      # what was asked to be counted is known now, minutes before the report
            self.partial(self._base([]) | {"observations": [], "interpretations": [], "predictions": [], "rejected": []} | self._counted() | {"partial": True})
        if self.plan and all(p["status"] == "covered" for p in self.plan):   # what was asked for is there: only a few more checks, each takes up to a minute
            max_steps = min(max_steps, len(self.steps) + FREE_STEPS)
        while len(self.steps) < max_steps and self.events:
            schema = json.loads(json.dumps(PLAN_SCHEMA))   # only actions and events that exist can be chosen
            known = sorted({e.ref["event_id"] for e in self.items if e.ref.get("event_id")} | set(self.focus))
            schema["properties"]["event_id"] = {"type": "string", "enum": ["", *known]}
            schema["properties"]["action"]["enum"] = [k for k in ACTIONS if k != "list_events" and not (k in USES and not USES[k] and json.dumps([k, "", "", "", ""]) in self.done)]
            log = "\n".join(f"- {s['action']} {json.dumps(s['arguments'])}: {s['status']}, {s['result']}" for s in self.steps)
            plan, info = llm.chat_json(SYSTEM, f"{self._read()}\n\nDone actions:\n{log}\n\nChoose the next action.", schema, max_tokens=200)
            calls.append(info)
            if len(plan["reason"]) >= 130 and plan["reason"][-1] not in ".!?":   # the reason ran into its length limit
                plan["reason"] = plan["reason"].rsplit(" ", 1)[0].rstrip(" ,;:(") + " …"
            if plan["action"] == "finish":
                self.steps.append({"n": len(self.steps) + 1, "action": "finish", "arguments": {}, "reason": plan["reason"], "planned_by": "language model", "status": "ok", "result": "the model has enough evidence"})
                break
            self.run_action(plan, "language model")
            if self.steps[-1]["status"] == "skipped":
                break  # the model repeats itself: complete the evidence and write the report
        while self.events and (missing := self._minimum()) is not None:
            self.run_action(missing, "required check before the report")
        return self.report(calls)

    def _asked(self) -> set[str]:
        return {i for st in self.steps if st["planned_by"] == "needed by the question" and (st["action"] != "area_timeline" or ABOUT_YEARS.search(self.question)) for i in st.get("evidence", [])}

    def _counted(self) -> dict[str, list[dict]]:
        """What the question asked to be counted is answered with the counted text itself. The model once turned "52 % of the optical changes" into "52 % of the radar changes"."""
        asked = self._asked()
        return {part: [{"text": e.text, "evidence": [e.id], "section": "finding", "counted": True} for e in self.items if e.id in asked and e.kind == kind][:2] for kind, part in ((OBSERVATION, "observations"), (PREDICTION, "predictions"))}

    def _show(self, raw: dict) -> None:
        """Finished statements can be read while the model still writes. They pass the same check as the final report, and `say` ends the work when it was cancelled."""
        n = len(raw["claims"])
        self.say(f"Writing the report: {n} statement{'s' if n > 1 else ''} so far", min(0.85 + 0.02 * n, 0.98))
        c = check_claims([dict(k) for k in raw["claims"]], self.items)
        for part, known in self._counted().items():
            c[part][:0] = known
        self.partial(self._base([]) | c | {"partial": True})

    def _read(self) -> str:
        return f"Question: {self.question}\n\nEvidence:\n{as_prompt(self.items, READ_CHARS)}"

    def _main_event(self) -> str | None:
        if self.event_id:
            return self.event_id
        return self.focus[0] if self.focus else max(self.events, key=lambda k: self.events[k].get("affected_area_ha") or 0, default=None)

    def _minimum(self) -> dict | None:
        """Every report rests on the history of its two main events and on land cover as an independent source, whatever the model decides."""
        done = {(s["action"], s["arguments"].get("event_id")) for s in self.steps}
        for eid in self.focus[:2]:
            if ("event_history", eid) not in done:
                return {"action": "event_history", "event_id": eid, "reason": "The report needs the dates and detections of the main events."}
        for eid in self.focus[:2]:
            if ("landcover_history", eid) not in done:
                return {"action": "landcover_history", "event_id": eid, "reason": "The report needs an independent source for the main events."}
        return None

    def _base(self, calls: list[dict]) -> dict[str, Any]:
        return {"question": self.question, "plan": self.plan, "steps": self.steps, "evidence": [e.to_dict() for e in self.items], "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "model_calls": calls,
                "events_examined": sorted({s["arguments"]["event_id"] for s in self.steps if s["arguments"].get("event_id") and s["status"] == "ok"})}

    def _empty(self, calls: list[dict], why: dict) -> dict[str, Any]:
        """Stops without a report, because every sentence of it would be a guess."""
        return self._base(calls) | {"enough": False, "observations": [], "interpretations": [], "predictions": [], "rejected": [], "uncertainty": "high", "reasons": ["the stored evidence does not cover the question"]} | why

    def report(self, calls: list[dict]) -> dict[str, Any]:
        if not self.events:
            return self._empty(calls, {"message": "No change event is stored for this area. Run an analysis first.", "suggestion": {"action": "analyse", "kinds": self.kinds}})
        base = self._base(calls)
        self.say("Writing the report from the collected evidence", 0.85)
        known = self._counted()
        said = "".join(f"\n- {x['text']}" for part in known.values() for x in part)
        schema = json.loads(json.dumps(REPORT_SCHEMA))
        if said:            # a repeated statement would be thrown away below, after half a minute of writing
            schema["properties"]["claims"]["maxItems"] = 5
        task = REPORT_TASK + (f" These statements are already in the report. Do not repeat them, go on from them:{said}" if said else "")
        raw, info = llm.chat_json(SYSTEM, f"{self._read()}\n\n{task}", schema, max_tokens=1100, on_part=self._show if self.partial else None)
        calls.append(info)
        c = check_claims([k | {"kind": k["kind"]} for k in raw["claims"]], self.items)
        asked = self._asked()
        for part in ("observations", "predictions", "interpretations"):
            c[part] = [x for x in c[part] if not set(x["evidence"]) <= asked]
        for part, x in known.items():
            c[part][:0] = x
        sect = [(" ".join(k["text"].split()).lower(), k["section"]) for k in raw["claims"]]
        for part in c.values():
            for r in part:
                r["section"] = r.get("section") or next((sec for t, sec in sect if t.startswith(r["text"].lower().rstrip("."))), None)
        # The certainty belongs to the event that the report is about: the one that its statements cite most.
        ref = {e.id: e.ref.get("event_id") for e in self.items}
        cited = Counter(ref[i] for part in ("observations", "interpretations") for x in c[part] for i in x["evidence"] if ref.get(i) in self.events)
        ev = self.events[cited.most_common(1)[0][0] if cited else self._main_event()]
        conf, unc = ev.get("confidence") or {}, ev.get("uncertainty") or {}
        dets = set(conf.get("detectors") or ["index"])
        agree = self.radar_agrees.get(ev["event_id"])
        level = uncertainty_level(detectors=len(dets) + (1 if agree and "sar-logratio-v1" not in dets else 0), dates=conf.get("supporting_observation_dates") or 1, flags=len(unc.get("flags", [])),
                                  ambiguous=bool(unc.get("association_ambiguity")), reviewed=ev.get("review_status"))
        if agree is False:
            level["uncertainty"] = "high" if level["uncertainty"] != "low" else "medium"
            level["reasons"].append("radar did not show a clear change at the same place")
        gaps = [f"{s['action'].replace('_', ' ')}: {s['result']}" for s in self.steps if s["status"] == "failed"]
        return base | c | level | {"enough": True, "main_event": ev["event_id"], "not_available": gaps,
                                   "limits": ["Satellite evidence shows that something changed, not why. Possible explanations are not confirmed.", "No visit on the ground was made."]}


def _dates(ev: dict) -> int:
    return (ev.get("confidence") or {}).get("supporting_observation_dates") or 1


def _detectors(ev: dict) -> int:
    return len((ev.get("confidence") or {}).get("detectors") or [1])


def place(ev: dict) -> str:
    w, s, e, n = ev["bbox"]
    lat, lon = (s + n) / 2, (w + e) / 2
    return f"{abs(lat):.4f}° {'N' if lat >= 0 else 'S'}, {abs(lon):.4f}° {'E' if lon >= 0 else 'W'}"


def radar_check(ev: dict) -> dict:
    """Radar backscatter inside the event outline against its surroundings, before the onset and after the last detection."""
    import numpy as np

    from . import sar_analysis as sa
    from .geo import bbox_to_polygon
    from .raster_analysis import make_grid, roi_mask

    w, s, e, n = ev["bbox"]
    m = 0.006
    area = bbox_to_polygon(w - m, s - m, e + m, n + m)
    if area_km2(area) > 400:
        raise ValueError("the event is too large for a quick radar check")
    ow = ev.get("onset_window") or {}
    d0 = date.fromisoformat((ow.get("after") or ev["first_observed_at"])[:10]) - timedelta(days=12)
    d1 = min(date.fromisoformat(ev["last_observed_at"][:10]) + timedelta(days=12), date.today())
    ser = sa.series(area, [d0, d1])
    if len(ser["groups"]) < 2:
        raise RuntimeError("no radar scenes of one orbit track on both sides of the event")
    grid = make_grid(area, 10.0, 800)
    b, a = ser["groups"]
    r = sa.detect(b["scenes"], a["scenes"], grid, area)
    inside = roi_mask(ev["geometry"], grid)
    d, ok = r["change_db"], r["valid"]
    if (inside & ok).sum() < 5 or (~inside & ok).sum() < 50:
        raise RuntimeError("too few radar pixels inside the event outline")
    vi, vo = d[inside & ok], d[~inside & ok]
    z = (float(vi.mean()) - float(np.median(vo))) / max(float(np.std(vo)), 0.1)
    strong = float((np.abs(vi) >= sa.DEFAULT_THRESHOLD_DB).mean())
    agrees = abs(z) >= 1.0 or strong >= 0.25
    ref = [s_.product_id for g in (b, a) for s_ in g["scenes"]]
    return {"agrees": agrees, "z": z, "scenes": ref, "date": a["scenes"][-1].date,
            "text": f"Radar inside event {ev['event_id']} changed by {vi.mean():+.1f} dB on average between {b['date']} and {a['date']}, against a median of {np.median(vo):+.1f} dB around it; {100 * strong:.0f} % of the outline changed by at least "
                    f"{sa.DEFAULT_THRESHOLD_DB:g} dB. This {'supports' if agrees else 'does not clearly support'} a real change of the surface." + (" The two dates are of different seasons, so a part of it can be the season." if sa.same_month_before(date.fromisoformat(b["date"]), date.fromisoformat(a["date"])) else "")}
