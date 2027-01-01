"""Investigation agent. It works through fixed stages: understand the question, find the events, read their history, check them with other sources, compare, explain.
Which step comes next follows from what the evidence still lacks (`_gap`), and every step names that reason. Each step runs normal GeoPulse code and returns numbered evidence.

What can be counted is stated at once, in sentences put together from the evidence. The language model is used once, for what rules cannot do: connections and possible
explanations. Its statements are checked by `grounding`, and the level of uncertainty comes from countable facts.

Until 1.3 the language model also chose the steps. That took 30 to 60 seconds per investigation, and it chose among the same few checks (experiments/ai_1_4/RESULTS.md)."""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from collections import Counter
import json
import re
from typing import Any, Callable

from . import event_store, intelligence, llm, overview, rag
from .evidence import event_items, label, landcover_item, landcover_years, related_events
from .geo import area_km2, bbox_to_polygon, roi_bounds
from .grounding import CONTEXT, OBSERVATION, PREDICTION, Evidence, as_prompt, check_claims, number, uncertainty_level

MAX_STEPS = 10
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
# The rules come first and are the same for every request about evidence, so the model server reads them once and keeps them.
SYSTEM = rag.SYSTEM
REPORT_TASK = ("Write the part of the investigation report that needs judgement. The facts that were counted are already in it, do not repeat them. "
               "First what the evidence says beyond them about the question (part finding), then how events are connected in place and time (connection), then possible causes in the light of land cover and season (explanation), then one conclusion. "
               "The reader plans a town or wants to buy a plot: use everyday words and say what it means on the ground, not what an index or the radar echo did. "
               "Each statement is one or two short sentences with the events, dates or sizes that it rests on. Leave out a part for which there is no evidence.")
READ_CHARS = 4800
PARTS = {"finding": "observation", "connection": "observation", "explanation": "interpretation", "prediction": "prediction", "conclusion": "interpretation"}
REPORT_SCHEMA = {"type": "object", "additionalProperties": False, "required": ["claims"], "properties": {"claims": {"type": "array", "minItems": 2, "maxItems": 4, "items": {
    "type": "object", "additionalProperties": False, "required": ["part", "text", "evidence"], "properties": {
        "part": {"type": "string", "enum": list(PARTS)}, "text": {"type": "string", "maxLength": 280},
        "evidence": {"type": "array", "minItems": 1, "maxItems": 4, "items": {"type": "string", "pattern": "^E[0-9]{1,2}$"}}}}}}}
STAGES = ("Understand the question", "Find the events", "Read their history", "Check with other sources", "Compare", "Explain")
STAGE_OF = {"list_events": 1, "area_timeline": 1, "event_history": 2, "compare_dates": 2, "forecast": 2, "landcover_history": 3, "optical_radar": 3, "radar_check": 3, "related_events": 4, "similar_events": 4, "area_prediction": 4, "search_records": 4}


class Investigation:
    def __init__(self, question: str, geometry: dict | None, event_id: str | None = None, *, radar: Callable | None = None, landcover: Callable = landcover_years,
                 prediction: Callable[[dict], dict | None] = lambda geometry: None, say: Callable[[str, float], None] = lambda m, f: None,
                 partial: Callable[[dict], None] | None = None, name: str | None = None):
        self.name, self.told, self.card = name or "this area", None, None      # the plain answer about the area, or about the one change
        self.partial = partial
        self.question, self.geometry, self.event_id = question, geometry, event_id
        self.items: list[Evidence] = []
        self.steps: list[dict] = []
        self.stage = 0
        self.events: dict[str, dict] = {}
        self.done: set[str] = set()
        self.say, self.landcover, self.radar = say, landcover, radar or radar_check
        self.focus: list[str] = [event_id] if event_id else []   # the events that the evidence names, most fitting first
        self.radar_agrees: dict[str, bool | None] = {}
        self.prediction = prediction
        low = question.lower()
        self.kinds = sorted({intelligence.FAMILY[c] for cs, words in TOPICS.items() if re.search(words, low) for c in cs} - {"radar"})
        self.sure = bool(re.search(NEEDS[1][1], low))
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
        best = (lambda e: -size(e)) if re.search(r"\b(largest|biggest|main|major)\b", self.question.lower()) else lambda e: (-min(_detectors(e), 2), -min(_dates(e), 3), -size(e))
        fit = sorted((e for e in evs if e["change_category"] in cats), key=best)[:5]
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
            if self.geometry is not None and not re.search(r"\b(largest|biggest)\b", self.question.lower()):        # the places that matter come first, not the largest fields
                first = [p["event_id"] for p in self._overview()["look_first"]]
                known = {e["event_id"]: e for e in top}
                top = [e for e in (known.get(i) or event_store.get_change_event(i, with_history=False) for i in first) if e] + [e for e in top if e["event_id"] not in first][:max(0, 6 - len(first))]
            self.focus = [e["event_id"] for e in top]
            for e in top:
                self.events[e["event_id"]] = e
            found = intelligence.find(geometry=self.area, limit=1)
            rows = found["by_category"] or [{"category": e["change_category"], "events": 1, "area_ha": e.get("affected_area_ha") or 0} for e in evs]
            return [Evidence(OBSERVATION, f"{found['total'] or len(evs)} change events are stored for this area: " + "; ".join(f"{r['events']} of type '{label(r['category'])}' with {r['area_ha']:.2f} ha in total" for r in rows) + ".",
                             "GeoPulse event database", None, {"count": found["total"]})] + [
                Evidence(OBSERVATION, f"Event {e['event_id']}: {label(e['change_category'])}, {e.get('affected_area_ha') or 0:.2f} ha, at {place(e)}, first seen {e['first_observed_at']}, last supported {e['last_observed_at']}, "
                         f"seen on {_dates(e)} date{"" if _dates(e) == 1 else "s"} by {_detectors(e)} detector{"" if _detectors(e) == 1 else "s"}.", f"GeoPulse event {e['event_id']}", e["last_observed_at"], {"event_id": e["event_id"]}) for e in top] + self._places()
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
            return event_items(self._event(a["event_id"]), max_detections=3, with_forecast=False)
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
            self.stage = max(self.stage, STAGE_OF.get(a["action"], 1))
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

    def _overview(self) -> dict[str, Any]:
        """What changed, why it matters, how sure it is and what to do next: counted by rules, so it can be read from the first step on."""
        if self.told is None:
            self.told = overview.build(self.area, self.name, families=self.kinds or None)
        return self.told

    def _places(self) -> list[Evidence]:
        """The places of the plain answer, for the model to read: with names, sizes and reasons instead of codes."""
        if not self.told or not self.told["look_first"]:
            return []
        said, look = overview.as_sentences(self.told), self.told["look_first"]
        return [Evidence(OBSERVATION, t, f"Place {p['rank']}, {p['where'] or 'in this area'}", p["last"], {"event_id": p["event_id"]}) for p, t in zip(look, said[1:])] + \
            [Evidence(OBSERVATION, t, "Counted in the GeoPulse database", None, {}) for t in said[1 + len(look):]]

    def _plain(self, c: dict[str, list[dict]]) -> dict[str, list[dict]]:
        """The statements without codes and positions. The sources keep them."""
        names = {p["event_id"]: overview.name_of(p) for p in ([self.card] if self.card else []) + (self.told["look_first"] if self.told else [])}
        for eid in set(self.events) - set(names):
            if (p := overview.of_event(eid)):
                names[eid] = overview.name_of(p)
        return {k: [x | {"text": overview.plain(x["text"], names)} for x in rows] for k, rows in c.items()}

    # ---------------------------------------------------------------- loop and report
    def run(self, max_steps: int = MAX_STEPS) -> dict[str, Any]:
        if self.geometry is not None:
            self._overview()
        elif self.event_id:
            self.card = overview.of_event(self.event_id)
        self._tell()
        first = {"action": "event_history", "event_id": self.event_id} if self.event_id else {"action": "list_events"}
        self.run_action(first | {"reason": "Start with what is already known."}, "fixed first step")
        calls: list[dict] = []
        stop = self._not_enough() if self.events else None
        if stop:
            return self._empty(calls, stop)
        for p in self.plan:
            self.run_action({"action": p["action"], "event_id": self._main_event() or "", "reason": f"The question asks about {p['need']}."}, "needed by the question")
            p["status"] = "covered" if self.steps[-1]["status"] == "ok" else "not available"
            self._tell()
        while self.events and len(self.steps) < max_steps and (missing := self._gap()) is not None:
            self.run_action(missing, "gap in the evidence")
            self._tell()
        return self.report(calls)

    def _tell(self) -> None:
        """What is already certain can be read while the work goes on."""
        if self.partial:
            self.partial(self._base([]) | {"observations": [], "interpretations": [], "predictions": [], "rejected": []} | self._plain(self._counted()) | {"partial": True})

    def _guesses(self, main: str) -> list[dict]:
        """Other explanations for the main changes, which nobody has checked. Listed only when something in the stored data speaks for them."""
        from . import insights

        out: list[dict] = []
        for eid in dict.fromkeys([main, *self.focus[:2]]):
            if (i := insights.of_event(eid)) and i["review"] == "pending":       # a person who looked at the pictures has settled it
                out += _guess_rows(i)
        return out[:6]

    def _asked(self) -> set[str]:
        return {i for st in self.steps if st["planned_by"] == "needed by the question" and (st["action"] != "area_timeline" or ABOUT_YEARS.search(self.question)) for i in st.get("evidence", [])}

    def _counted(self) -> dict[str, list[dict]]:
        """Statements that need no language model, put together from the evidence: what the question asked to be counted, the main events, and whether the main one lasted.
        The model once turned "52 % of the optical changes" into "52 % of the radar changes"."""
        asked, main = self._asked(), self.focus[:2]
        rows: dict[str, list[dict]] = {"observations": [], "predictions": []}

        def add(e: Evidence, section: str) -> None:
            rows["predictions" if e.kind == PREDICTION else "observations"].append({"text": e.text, "evidence": [e.id], "section": section, "counted": True})
        for e in [e for e in self.items if e.id in asked and e.kind in (OBSERVATION, PREDICTION)][:3]:
            add(e, "finding")
        for eid in main:
            e = next((e for e in self.items if e.ref.get("event_id") == eid and e.text.startswith(("Event ", "Change event of type"))), None)
            if e and e.id not in asked:
                add(e, "finding")
        e = next((e for e in self.items if main and e.ref.get("event_id") == main[0] and e.text.startswith("Does the change last?")), None)
        if e and e.id not in asked:
            add(e, "timeline")
        return rows

    def _checked(self, raw: dict) -> dict[str, list[dict]]:
        """The statements of the model after the check, behind those that were counted."""
        claims = [{"text": k["text"], "evidence": k["evidence"], "kind": PARTS[k["part"]]} for k in raw["claims"]]
        c, known = check_claims(claims, self.items), self._counted()
        part_of = [(" ".join(k["text"].split()).lower(), k["part"]) for k in raw["claims"]]
        for rows in c.values():
            for r in rows:
                r["section"] = next((p for t, p in part_of if t.startswith(r["text"].lower().rstrip("."))), None)
        for part, x in known.items():
            c[part][:0] = x
        return self._plain(c)

    def _show(self, raw: dict) -> None:
        """Finished statements can be read while the model still writes. They pass the same check as the final report, and `say` ends the work when it was cancelled."""
        n = len(raw["claims"])
        self.say(f"Explaining: {n} statement{'s' if n > 1 else ''} so far", min(0.85 + 0.03 * n, 0.98))
        self.partial(self._base([]) | self._checked(raw) | {"partial": True})

    def _read(self) -> str:
        """The evidence for the model: first what the question asks for and the main events, then the rest, until the limit. Shown in the order of collection."""
        asked, main = self._asked(), self.focus[:2]
        rank = lambda e: 0 if e.id in asked else 1 if e.ref.get("event_id") in main[:1] else 2 if e.ref.get("event_id") in main else 3
        used, keep = 0, set()
        for e in sorted(self.items, key=rank):
            n = len(as_prompt([e], 10 ** 6)) + 1
            if used + n <= READ_CHARS:
                used += n
                keep.add(e.id)
        return f"Evidence:\n{as_prompt([e for e in self.items if e.id in keep], 10 ** 6)}\n\nQuestion: {self.question}"

    def _main_event(self) -> str | None:
        if self.event_id:
            return self.event_id
        return self.focus[0] if self.focus else max(self.events, key=lambda k: self.events[k].get("affected_area_ha") or 0, default=None)

    def _gap(self) -> dict | None:
        """The next step, from what the evidence lacks. Two main events get their history, an independent source and their neighbours; None when nothing useful is left."""
        done = {(s["action"], s["arguments"].get("event_id")) for s in self.steps}
        main = self.focus[:2]
        for action, events, why in (
                ("event_history", main, "The report needs the dates and detections of the main events."),
                ("landcover_history", main, "An independent source is needed for the main events."),
                ("radar_check", [e for e in main[:1] if self.sure and "sar-logratio-v1" not in ((self.events.get(e) or {}).get("confidence") or {}).get("detectors", [])], "The question asks how sure this is, and radar has not seen the event yet."),
                ("related_events", main[:1], "Connections need the events around the main one.")):
            for eid in events:
                if (action, eid) not in done:
                    return {"action": action, "event_id": eid, "reason": why}
        return None

    def _base(self, calls: list[dict]) -> dict[str, Any]:
        return ({"overview": self.told} if self.told else {}) | ({"place": self.card} if self.card else {}) | {"question": self.question, "plan": self.plan, "stages": [{"name": n, "status": "done" if i < self.stage else "working" if i == self.stage else "waiting"} for i, n in enumerate(STAGES)], "steps": self.steps, "evidence": [e.to_dict() for e in self.items], "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "model_calls": calls,
                "events_examined": sorted({s["arguments"]["event_id"] for s in self.steps if s["arguments"].get("event_id") and s["status"] == "ok"})}

    def _empty(self, calls: list[dict], why: dict) -> dict[str, Any]:
        """Stops without a report, because every sentence of it would be a guess."""
        return self._base(calls) | {"enough": False, "observations": [], "interpretations": [], "predictions": [], "rejected": [], "uncertainty": "high", "reasons": ["the stored evidence does not cover the question"]} | why

    def report(self, calls: list[dict]) -> dict[str, Any]:
        if not self.events:
            return self._empty(calls, {"message": "No change event is stored for this area. Run an analysis first.", "suggestion": {"action": "analyse", "kinds": self.kinds}})
        base = self._base(calls)
        self.stage = len(STAGES) - 1
        self.say("Explaining the collected evidence", 0.85)
        said = ", ".join(dict.fromkeys(i for part in self._counted().values() for x in part for i in x["evidence"]))
        offline = None
        try:
            raw, info = llm.chat_json(SYSTEM, f"{self._read()}\n\n{REPORT_TASK}\nAlready in the report: the facts of {said}.", REPORT_SCHEMA, max_tokens=700, on_part=self._show if self.partial else None)
            calls.append(info)
        except llm.ModelOffline as exc:         # everything that was counted and checked stands without the model
            raw, offline = {"claims": []}, str(exc)
        self.stage = len(STAGES)
        base |= {"stages": self._base(calls)["stages"]}
        c = self._checked(raw)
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
        return base | c | level | {"enough": True, "main_event": ev["event_id"], "not_available": gaps, "without_ai": offline, "open_guesses": self._guesses(ev["event_id"]),
                                   "limits": ["Satellite evidence shows that something changed, not why. Possible explanations are not confirmed.", "No visit on the ground was made."]}


def _guess_rows(i: dict) -> list[dict]:
    return [{"event_id": i["event_id"], "place": f"{i['headline']}, {i['where']}" if i.get("where") else i["headline"], "text": o["text"], "because": o["because"], "test": i["action"]["text"]} for o in i["could_also_be"]]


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
