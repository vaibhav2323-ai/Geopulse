"""The assistant of the map workspace: a sentence becomes steps, every step runs a real tool, and the reply is built from what the tool returned.

A step is only called done when its tool returned. Work in the background is called started and is looked up again until it ends.
Regular checks and very long analyses wait for a yes. Conversations belong to one user and nobody else can read them."""
from __future__ import annotations

import contextvars
import json
import logging
import re
import threading
import uuid
from datetime import date, datetime, timezone
from typing import Annotated, Any

from fastapi import APIRouter, Request
from pydantic import BaseModel, Field

from terramind import accounts, analytics, area_report, dialog, event_engine, event_store, gazetteer, imagery, intelligence, llm, overview, planner, questions, rag, replies, research_report, scan, smalltalk, tiling
from terramind import insights as _insights
from terramind.geo import area_km2, bbox_to_polygon, roi_bounds

from . import actions, auth, platform, schemas, storage
from .errors import ApiError

log = logging.getLogger("terramind.assistant")
router = APIRouter(prefix="/api")
LABELS = {"overview": "What changed", "show_changes": "Search stored changes", "rank_places": "Rank places", "compare_years": "Compare two years", "show_pictures": "Satellite pictures", "similar_events": "Find similar changes",
          "predict": "Prediction", "monitor": "Regular check", "investigate": "Investigation", "report": "Report", "analyse": "New analysis", "answer": "Answer from stored evidence", "status": "Work in progress", "event": "One change", "method": "How it works", "count": "Counted", "cause": "Stored changes", "decide": "Your decision"}
LABELS_START = {"analyse", "predict", "monitor", "investigate", "report", "decide"}        # these start work or change something, so they are written into the audit log
KIND_WORDS = {"building": "building", "vegetation": "vegetation", "water": "water", "radar": "radar"}
ASK_ABOVE_KM2, REFUSE_ABOVE_KM2 = 400.0, actions.MAX_SCAN_KM2
MAX_OPEN = 3
_TIME = re.compile(r"\b((?:19|20)\d\d|all (?:the )?(?:years|time)|ever|(?:last|past|recent) (?:\w+ )?(?:year|month|week)s?|since|before|until)\b", re.I)
_EVERYWHERE = re.compile(r"\b(everywhere|worldwide|world|overall|all (?:analy[sz]ed |scanned )?(?:areas|places|regions|cities)|(?:which|what) (?:areas|cities|regions|towns|districts)|(?:per|by|each|every) (?:area|city|region))\b", re.I)


class Problem(Exception):
    """The step cannot be done; the text tells the user why and what helps."""


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def _d(iso: str | None) -> str:
    return area_report._d(iso)


def _report_kind(text: str) -> str:
    """Which of the research reports the words of a request mean. A request without such words gets the one on the whole study area."""
    low = text.lower()
    for kind, words in (("environment", r"\b(environment\w*|vegetation|plants?|trees?|green|forest|water|ecolog\w*)\b"), ("urban", r"\b(urban|cit(?:y|ies) growth|construction|buildings?|built|development|infrastructure)\b"),
                        ("temporal", r"\b(temporal|over time|time ?line|history|years?|trend\w*|seasonal)\b")):
        if re.search(words, low):
            return kind
    return "area"


def _count(n: int, one: str, many: str | None = None) -> str:
    return f"{n:,} {one if n == 1 else many or one + 's'}"


# ------------------------------------------------------------------------------------------------------------ one request

class Work:
    """Carries out the steps of one request for one user."""

    def __init__(self, user: dict, ctx: dict[str, Any], text: str):
        self.user, self.ctx, self.text = user, ctx, text
        self.partial = lambda got: None
        self.request = type("R", (), {"state": type("S", (), {"user": user})()})()     # the action routes read the user from here

    @property
    def can_edit(self) -> bool:
        return bool(self.user.get("can_edit", self.user["role"] in ("analyst", "admin")))

    def need_edit(self) -> None:
        if not self.can_edit:
            raise Problem("Your account can look at results but cannot start work in this project. Switch to your own project, or ask its owner for the editor role.")

    # ---------- place

    def scope(self, s: dict) -> dict[str, Any] | None:
        """{name, geometry, km2, event_id?} or None for the whole world."""
        if s["where"] == "point":
            lon, lat = s["point"]
            return self._area(f"{s['km']:g} km around {lat:.4f}, {lon:.4f}", intelligence.circle(lon, lat, s["km"]))
        if s["where"] == "named":
            a = self._named(s["place"])
        elif s["where"] == "selected":
            a = self._selected(wide=bool(s.get("wide")))
        else:
            return None
        if a and s.get("km"):
            w, so, e, n = roi_bounds(a["geometry"])
            a = self._area(f"{s['km']:g} km around {a['name']}", intelligence.circle((w + e) / 2, (so + n) / 2, s["km"]))
        return a

    @staticmethod
    def _area(name: str, geometry: dict, **k) -> dict[str, Any]:
        return {"name": name, "geometry": geometry, "km2": area_km2(geometry), "bbox": list(roi_bounds(geometry)), **k}

    def _named(self, place: str) -> dict[str, Any]:
        with event_store._connect() as c:
            known = next((r for r in intelligence.areas(c) if r["name"].lower() == place.lower()), None)
        if known:
            return self._area(known["name"], known["geometry"])
        items = gazetteer.search(place, 5)["items"]
        if not items:
            raise Problem(f"I do not know a place called “{place}”. Search it in the box above the map, or draw the area.")
        p = items[0]
        full = gazetteer.get(p["id"]) if p["kind"] == "country" and p.get("id") else p
        others = [i["label"] for i in items[1:] if i["name"].lower() == p["name"].lower() and i["label"] != p["label"]][:2]
        return self._area(p["name"], (full or p).get("geometry") or bbox_to_polygon(*p["bbox"]), label=p["label"], others=others)

    def _selected(self, wide: bool = False) -> dict[str, Any] | None:
        """The open change, else the chosen area, else the part on the map. `wide` skips the change, for a question about several changes."""
        if self.ctx.get("event_id") and not (wide and (self.ctx.get("area") or _town(self.ctx.get("view")))):
            ev = event_store.get_change_event(self.ctx["event_id"], with_history=False)
            if ev:
                w, s, e, n = ev["bbox"]
                return self._area("the selected change", bbox_to_polygon(w - 0.01, s - 0.01, e + 0.01, n + 0.01), event_id=ev["event_id"])
        a = self.ctx.get("area")
        if a:
            return self._area(a["name"], a["geometry"])
        v = self.ctx.get("view")
        if not v or v[2] - v[0] >= 3:
            return None
        near = gazetteer.reverse((v[1] + v[3]) / 2, (v[0] + v[2]) / 2, max_km=50)
        return self._area(f"the map around {near['name']}" if near else "the part on the map", bbox_to_polygon(*v), view=True)

    def _near(self, sel: dict | None) -> dict[str, Any] | None:
        """A place that the sentence names in small letters, when it lies in or beside the chosen ground: "near jammu cantonment"."""
        if not sel or sel.get("event_id"):
            return None
        w, s, e, n = sel["bbox"]
        for m in re.finditer(r"\b(?:near|around|in|at|of|for|beside)\s+(?=((?:[^\W\d_]+\s*){1,3}))", self.text.lower()):
            words = m[1].split()
            for k in range(len(words), 0, -1):
                for p in gazetteer.search(" ".join(words[:k]), 1, online=False)["items"]:
                    if p["name"].lower() == " ".join(words[:k]) and w - 0.3 < p["lon"] < e + 0.3 and s - 0.3 < p["lat"] < n + 0.3 and p["name"].lower() != sel["name"].lower():
                        return self._area(p["name"], bbox_to_polygon(*p["bbox"]))
        return None

    def must(self, a: dict | None, what: str) -> dict[str, Any]:
        if not a:
            raise Problem(f"Which area should I {what}? Name a place, or choose an area on the map first.")
        return a

    def flt(self, s: dict) -> dict[str, Any]:
        return {"families": s.get("kinds") or None, "start": f"{s['from']}-01-01" if s.get("from") else None, "end": f"{s['to']}-12-31" if s.get("to") else None}

    def words(self, s: dict) -> str:
        if s.get("what"):
            return s["what"].removesuffix("s") if s["what"].endswith("changes") else s["what"] + " change"
        kinds = " and ".join(KIND_WORDS[k] for k in s.get("kinds") or [])
        return f"{kinds} change" if kinds else "change"

    # ---------- tools

    def run(self, s: dict) -> dict[str, Any]:
        a = None if s["tool"] in ("answer", "status", "event", "method", "decide") else self.scope(s)
        if a and s["where"] in ("named", "point"):
            self.ctx["area"], self.ctx["event_id"] = {"name": a["name"], "geometry": a["geometry"]}, None
        if not s.get("kinds") and self.ctx.get("kinds") and re.search(r"\b(them|these|those|they|it)\b", self.text.lower()) and s["tool"] in ("compare_years", "rank_places", "show_changes", "report"):
            s["kinds"] = self.ctx["kinds"]          # "compare them with 2022" means the changes shown before
        years = None if a and a.get("event_id") and s["tool"] in ("overview", "report") else self._chosen_years(s)
        r = getattr(self, "do_" + s["tool"])(s, a)
        if years and r.get("status") != "ask":
            r["note"] = " ".join(filter(None, [r.get("note"), f"This covers {years}, as chosen on the timeline."]))
        if s["tool"] in ("show_changes", "rank_places", "compare_years"):
            self.ctx["kinds"] = s.get("kinds") or []
        if a:
            r.setdefault("map", {})["area"] = {"name": a["name"], "geometry": a["geometry"], "bbox": a["bbox"], "km2": round(a["km2"], 2)} if not a.get("event_id") and not a.get("view") else None
            if a.get("others"):
                r["text"] += f" I took {a['label']}. There is also {' and '.join(a['others'])}."
        return r

    def _chosen_years(self, s: dict) -> str | None:
        """Fills in the years of the timeline, unless the request names a time itself. Returns them in words."""
        y = self.ctx.get("years")
        if not y or s["tool"] not in ("show_changes", "overview", "rank_places", "report", "count") or any(s.get(k) for k in ("from", "to", "start", "end", "new")) or _TIME.search(self.text):
            return None
        if s["tool"] == "count":
            s["start"], s["end"] = f"{y[0]}-01-01", f"{y[1]}-12-31"
        else:
            s["from"], s["to"] = y
        return str(y[0]) if y[0] == y[1] else f"{y[0]} to {y[1]}"

    def do_show_changes(self, s, a) -> dict[str, Any]:
        if a and a.get("event_id"):
            a = self._area("the area of the selected change", a["geometry"])
        f = self.flt(s)
        if s.get("new"):
            f = {k: v for k, v in f.items() if k not in ("start", "end")} | {"first_seen": (f["start"] or "1900-01-01", f["end"] or "2999-12-31")}
        elif s.get("what") and (f["start"] or f["end"]):       # "in 2022" means seen on an image of that year, as in the counts
            f = {k: v for k, v in f.items() if k not in ("start", "end")} | {"seen": (f["start"] or "1900-01-01", f["end"] or "2999-12-31")}
        if s.get("categories"):
            f |= {"families": None, "categories": s["categories"]}
        if s.get("review"):
            f["review"] = s["review"]
        if s.get("grade"):
            f["sure" if s["grade"] == "likely" else "weak"] = True
        known_area = self._region(s, a)
        r = intelligence.find(geometry=None, roi_ids=known_area["roi_ids"], sort=s.get("sort") or "priority", limit=12, **f) if known_area else intelligence.find(geometry=a["geometry"] if a else None, sort=s.get("sort") or "priority", limit=12, **f)
        sure = None
        if not s.get("grade") and not s.get("sort") and r["total"]:        # the well supported ones first, so that a large weak patch is not called the most important
            best = intelligence.find(geometry=a["geometry"] if a and not known_area else None, sort="priority", limit=12, **({"roi_ids": known_area["roi_ids"]} if known_area else {}), **f, sure=True)
            sure, first = best["total"], {e["event_id"] for e in best["events"]}
            r["events"] = (best["events"] + [e for e in r["events"] if e["event_id"] not in first])[:12]
        self.ctx["events"] = [e["event_id"] for e in r["events"]]
        where = f"in {a['name']}" if a else "in all analysed areas"
        when = f" from {s['from']} to {s['to']}" if s.get("from") and s.get("to") and s["from"] != s["to"] else f" in {s['from']}" if s.get("from") else f" until {s['to']}" if s.get("to") else ""
        fam = s.get("kinds") or sorted({intelligence.FAMILY[c] for c in s.get("categories") or []})
        out: dict[str, Any] = {"events": r["events"], "map": {"filters": {"families": fam, "from": s.get("from"), "to": s.get("to")}}}
        cov = intelligence.coverage(a["geometry"]) if a else None
        known = not cov or (cov["share"] >= 0.5 and (not s.get("from") or any(y >= s["from"] for y in cov["years"])) and self._method_used(s, cov))
        if r["total"]:
            big = r["events"][0]
            graded = f" {sure:,} of them {'has' if sure == 1 else 'have'} strong or some evidence." if sure is not None else ""
            order = {"largest": "The largest", "first": "The first", "newest": "The latest", "longest": "The longest"}.get(s.get("sort"), "The most important")
            out["text"] = f"I found {_count(r['total'], 'stored ' + self.words(s))} {where}{when}, {area_report._ha(r['area_ha'])} in total.{graded} {order} is {big['name'][0].lower() + big['name'][1:]} of {area_report._ha(big['area_ha'])}, first seen {_d(big['first'])}."
            out["sources"] = [{"label": f"All {r['total']:,} as a list", "link": replies.register_link({"families": s.get("kinds"), "categories": s.get("categories"), "review": s.get("review"), "seen": (f"{s['from']}-01-01" if s.get("from") else None, f"{s['to']}-12-31" if s.get("to") else None)}, known_area["name"] if known_area else None)}] if known_area or not a else []
            if cov and cov["share"] < 0.95:
                out["text"] += f" Only {max(1, round(cov['share'] * 100))} % of this area has been analysed so far."
            return out
        if known:
            out["text"] = f"No {self.words(s)} is stored {where}{when}. " + (f"The area was analysed on images from {cov['years'][0]} to {cov['years'][-1]}, so none was found rather than none looked for." if cov else "Choose a place to look for new ones.")
            return out
        return out | self._look(s, a, f"No {self.words(s)} is stored {where} yet, because it has not been analysed for this. ")

    @staticmethod
    def _method_used(s: dict, cov: dict) -> bool:
        need = {"building": {"cnn"}, "radar": {"sar"}, "vegetation": {"index"}, "water": {"index"}}
        return all(need.get(k, set(cov["detectors"])) & set(cov["detectors"]) for k in [*(s.get("kinds") or []), *(intelligence.FAMILY[c] for c in s.get("categories") or [])])

    def _look(self, s, a, lead: str, yes: bool = False) -> dict[str, Any]:
        """Starts a satellite analysis, or asks first when it would run for long."""
        if not self.can_edit:
            return {"text": lead + "Your account cannot start an analysis. Ask an analyst to do it."}
        if a["km2"] > REFUSE_ABOVE_KM2:
            return {"text": lead + f"{a['name']} has {a['km2']:,.0f} km². One scan covers up to {REFUSE_ABOVE_KM2:,.0f} km². Choose a city or a district, or draw a smaller area."}
        first = max(2017, s.get("from") or date.today().year - 5)
        if a["km2"] > ASK_ABOVE_KM2 and not yes:
            n = max(2, round(a["km2"] / tiling.SCAN_TILE_KM ** 2))
            return {"text": lead + f"The area has {a['km2']:,.0f} km², which means about {n} parts. They run in the background for about {max(2, round(a['km2'] * scan.seconds_per_km2(['index', 'cnn', 'sar']) / 60))} minutes, and changes appear as soon as a part is ready. Should I start?", "confirm": {**s, "tool": "analyse", "yes": True}, "status": "ask"}
        if not yes and not re.search(r"\b(scan|re-?analy[sz]e|analy[sz]e|look for new|search for new)\b", self.text.lower()):       # a question about stored changes is no order to start work
            return {"text": lead + f"I can scan {a['name']} now. This takes a few minutes for a town and longer for large areas. Should I start?", "confirm": {**s, "tool": "analyse", "yes": True}, "status": "ask"}
        # the first year needs an image from before it to be compared with
        j = actions.start_changes(actions.Changes(name=a["name"][:100], geometry=a["geometry"], start=date(max(2017, first - 1), 1, 1), end=date(s["to"], 12, 31) if s.get("to") and s["to"] < date.today().year else None, kinds=s.get("kinds") or []), self.request)
        return {"text": lead + f"I started a satellite analysis of {a['name']} from {max(2017, first - 1)} on. It takes a few minutes for a town and longer for large areas. The result will appear here.", "job_id": j["job_id"], "link": j["url"], "status": "running"}

    def _region(self, s: dict, a: dict | None) -> dict | None:
        """The analysed area that is meant, when it is exactly one of the stored ones. Its changes are then those of its own scans, as in the register."""
        if not a or s.get("where") == "point" or s.get("km") or a.get("event_id") or a.get("view"):
            return None
        r = next((r for r in analytics.regions() if r["name"].lower() == a["name"].lower()), None)
        if r is None or s.get("where") == "named":
            return r
        return r if all(abs(x - y) < 1e-4 for x, y in zip(r["bbox"], a["bbox"])) else None

    def do_event(self, s, a) -> dict[str, Any]:
        r = replies.about(s["event_id"], s["asked"])
        if r is None:
            raise Problem(f"There is no change with the number {s['event_id']} in this project.")
        self.ctx["last_event"] = s["event_id"]
        if s["asked"] != "near":
            r["events"] = intelligence.find(event_ids=[s["event_id"]], limit=1, include_rejected=True)["events"]
        elif r["events"]:
            self.ctx["events"] = [e["event_id"] for e in r["events"]]
        return r

    def do_method(self, s, a) -> dict[str, Any]:
        r = replies.explain(s["asked"])
        if r is None:
            raise Problem("I have no note about this.")
        return r

    def do_count(self, s, a) -> dict[str, Any]:
        if s["where"] != "world" and not a:
            a = self.must(a, "count in")
        if a and a.get("event_id"):
            a = self._area("the area of the selected change", a["geometry"])
        region = self._region(s, a)
        r = replies.count(s["form"], geometry=a["geometry"] if a else None, region=region, name=a["name"] if a else "all scanned areas", families=s.get("kinds"), categories=s.get("categories"), what=s["what"], start=s.get("start"), end=s.get("end"), new=s.get("new", False), review=s.get("review"), grade=s.get("grade"))
        if a and not r["total"] and not intelligence.coverage(a["geometry"])["runs"]:
            return {"text": f"No analysis has covered {a['name']} yet, so there is nothing to count. This does not mean that nothing changed there.", "suggest": [f"Scan {a['name'].split(',')[0]}"] if self.can_edit else []}
        if s["form"] == "count" and a and r["total"] and s.get("kinds") == ["building"] and not s.get("start") and not s.get("review"):       # many marks are one site, so the number alone misleads
            told = overview.build(a["geometry"], a["name"], families=["building"])
            if told["counts"]["real"]:
                r["reading"] = [f"Many of them belong to the same building site or are weak. {told['headline']}"]
        r["map"] = {"filters": {"families": s.get("kinds") or sorted({intelligence.FAMILY[c] for c in s.get("categories") or []}), "from": int(s["start"][:4]) if s.get("start") else None, "to": int(s["end"][:4]) if s.get("end") else None}}
        return r

    def do_cause(self, s, a) -> dict[str, Any]:
        r = self.do_show_changes(s, a)
        return {k: v for k, v in r.items() if k not in ("confirm", "status", "job_id", "link")} | {"text": "That cannot be seen from space. The stored data does not show who did it, why, or whether it was allowed." + (f" This is what it shows. {r['text']}" if r.get("events") else ""), "limits": replies.LIMIT,
                "next": "Ask the local planning or forest office about owners and permits.", "events": r.get("events") or []}

    def do_decide(self, s, a) -> dict[str, Any]:
        """Writes the decision of the person, never one of the program. Always asked first, because everybody in the project sees it."""
        self.need_edit()
        if not event_store.get_change_event(s["event_id"], with_history=False):
            raise Problem(f"There is no change with the number {s['event_id']} in this project.")
        name = intelligence.find(event_ids=[s["event_id"]], limit=1, include_rejected=True)["events"]
        what = {"decide_real": "mark it as real", "decide_not": "mark it as not real", "aside": "put it aside", "note": f"add this note: “{s.get('note', '')}”"}[s["asked"]]
        if s["asked"] == "note" and not s.get("note"):
            raise Problem("What should the note say? Write for example: Add a note: looks like a school building.")
        if not s.get("yes"):
            return {"text": f"Should I {what}? It is stored under your name ({self.user['username']}), and everybody in this project can see it.", "events": name, "confirm": {**s, "yes": True}, "status": "ask"}
        if s["asked"] == "aside":
            _insights.decide(s["event_id"], self.user["username"], dismissed=True, reason="")
        else:
            with event_store.lock("linking"):           # reading, changing and saving is one step, as in the routes of an event
                ev = event_store.get_change_event(s["event_id"])
                if s["asked"] == "note":
                    event_engine.add_note(ev, s["note"], self.user["username"])
                else:
                    event_engine.review(ev, "confirmed" if s["asked"] == "decide_real" else "rejected", self.user["username"], "")
                event_store.upsert_change_event(ev)
        return {"text": {"decide_real": "It is marked as real now.", "decide_not": "It is marked as not real now and no longer counts.", "aside": "It is put aside. It stays stored.", "note": "The note is stored."}[s["asked"]], "events": name, "refresh": f"{s['event_id']}-{s['asked']}"}

    def do_overview(self, s, a) -> dict[str, Any]:
        """The same short answer as in the panel: what changed, why it matters, how sure it is, what to do next."""
        if a and a.get("event_id"):
            p = overview.of_event(a["event_id"])
            if p:
                return {"text": f"{p['what']} {p['why']} {p['sure']}. {p['next']}", "events": intelligence.find(event_ids=[a["event_id"]], limit=1)["events"]}
        a = self.must(a, "describe")
        f = self.flt(s)
        o = overview.build(a["geometry"], a["name"], f["start"], f["end"], f["families"])
        if not o["checked"]["seen_share"] and not o["counts"]["changes"]:
            return self._look(s, a, f"Nobody has scanned {a['name']} yet. ") if not a.get("view") else {"text": f"Nobody has scanned {a['name']} yet. Search a place or draw an area, and I can scan it."}
        self.ctx["events"] = [p["event_id"] for p in o["look_first"]]
        return {"text": "", "overview": o}

    def do_analyse(self, s, a) -> dict[str, Any]:
        a = self.must(a, "analyse")
        self.need_edit()
        return self._look(s, a, "", yes=bool(s.get("yes")))

    def do_rank_places(self, s, a) -> dict[str, Any]:
        rows = rank(self.flt(s), a)
        if not rows:
            raise Problem("No analysed area has such changes yet. Choose a place and ask me to analyse it first.")
        rate = "fast" in self.text.lower() or "rapid" in self.text.lower()
        rows.sort(key=lambda r: -(r["ha_per_year"] if rate else r["share_pct"]))
        t = rows[0]
        lead = f"I compared {_count(len(rows), 'part')} of {a['name']}." if a else f"I compared {_count(len(rows), 'analysed area')}. Places that were never analysed are not in this list."
        by = f"{t['ha_per_year']:.1f} ha of {self.words(s)} per year" if rate else f"{self.words(s)} on {t['share_pct']:.1f} % of its land"
        return {"text": f"{lead} {t['name']} comes first with {by}.", "table": {"columns": ["Place", "Changes", "Area (ha)", "Share of land (%)", "Per year (ha)"], "rows": [[f"{i}. {r['name']}", r["events"], r["ha"], r["share_pct"], r["ha_per_year"]] for i, r in enumerate(rows[:6], 1)]},
                "map": {"boxes": [{"name": r["name"], "bbox": r["bbox"]} for r in rows[:6]], "filters": {"families": s.get("kinds") or [], "from": s.get("from"), "to": s.get("to")}}}

    def do_compare_years(self, s, a) -> dict[str, Any]:
        a = self.must(a, "compare")
        y1, y2 = s["from"], s["to"]
        cov = intelligence.coverage(a["geometry"])
        if not cov["runs"]:
            return self._look(s | {"from": y1}, a, f"{a['name']} has not been analysed yet, so there is nothing to compare. ")
        by = {y["year"]: y for y in intelligence.timeline(geometry=a["geometry"], families=s.get("kinds") or None)}
        rows, names = [], sorted({k for y in by.values() for k in y["by_category"]}, key=lambda k: intelligence.PLAIN.get(k, k))
        get = lambda y, k: by.get(y, {}).get("by_category", {}).get(k, {"events": 0, "area_ha": 0.0})
        for k in names:
            p, q = get(y1, k), get(y2, k)
            rows.append([intelligence.PLAIN.get(k, k), p["area_ha"], q["area_ha"], round(q["area_ha"] - p["area_ha"], 1)])
        t1, t2 = sum(r[1] for r in rows), sum(r[2] for r in rows)
        missing = [y for y in (y1, y2) if y not in cov["years"]]
        out: dict[str, Any] = {"table": {"columns": ["Kind", f"{y1} (ha)", f"{y2} (ha)", "Difference (ha)"], "rows": rows}, "map": {"compare": {"bbox": a["bbox"], "a": f"{y1}-12-15", "b": min(f"{y2}-12-15", date.today().isoformat())} if a["km2"] < 3000 else None}}
        if missing:
            out["text"] = f"No image of {' or '.join(map(str, missing))} was analysed for {a['name']}, so the change of that year is unknown, not zero. Analysed years are {', '.join(map(str, cov['years']))}."
        else:
            more = "more" if t2 > t1 else "less"
            out["text"] = f"In {a['name']}, {area_report._ha(t1)} changed in {y1} and {area_report._ha(t2)} in {y2}" + (f", {area_report._ha(abs(t2 - t1))} {more}." if abs(t2 - t1) >= 0.1 else ", about the same.") + " Each year is compared with the image before it."
        return out

    def do_show_pictures(self, s, a) -> dict[str, Any]:
        a = self.must(a, "show")
        if a.get("event_id") and not s.get("from"):
            d = imagery.for_event(a["event_id"])
            if len(d["images"]) > 1:
                return {"text": f"The pictures of {_d(d['images'][0]['date'])} and {_d(d['images'][-1]['date'])} are on the map. Move the divider to compare them.", "map": {"event_pictures": {"event_id": a["event_id"], "sensor": d["sensor"], "frame": d["frame"], "before": d["images"][0]["date"], "after": d["images"][-1]["date"]}}}
        if a["km2"] > 3000:
            raise Problem(f"{a['name']} is too large for one picture. Choose an area up to about 55 km wide.")
        today = date.today().isoformat()
        d1 = f"{s['from']}-12-15" if s.get("from") else f"{date.today().year - 6}-12-15"
        d2 = min(today, f"{s['to']}-12-15") if s.get("to") and s["to"] != s.get("from") else today
        fr = imagery.frame(a["bbox"])
        x, y = imagery.near(fr, min(d1, today)), imagery.near(fr, d2)
        return {"text": f"The clearest Sentinel-2 images near these dates are from {_d(x['date'])} and {_d(y['date'])}. Both are on the map. Move the divider to compare them.", "map": {"compare": {"bbox": a["bbox"], "a": min(d1, today), "b": d2}}}

    def do_similar_events(self, s, a) -> dict[str, Any]:
        eid = (a or {}).get("event_id") or next(iter(self.ctx.get("events") or []), None)
        if not eid:
            raise Problem("Similar to which change? Open a change on the map first.")
        rows = intelligence.similar(eid, elsewhere=bool(re.search(r"elsewhere|other (areas?|cit|countr|places?)", self.text.lower())))
        if not rows:
            return {"text": f"No other stored change resembles {eid}."}
        return {"text": f"These {_count(len(rows), 'change')} are most like {eid} in kind, size, duration and season. This is likeness in the numbers and does not mean the same cause.", "events": rows}

    def do_predict(self, s, a) -> dict[str, Any]:
        a = self.must(a, "predict")
        want = date.today().year + s["years_ahead"]
        for j in area_report.predictions_for(a["geometry"]):
            r = self._prediction(j["job_id"])
            h = next((h for h in (r or {}).get("horizons", []) if h["year"] >= want), None) if r and r.get("status") == "ok" else None
            if h:
                return self._prediction_text(j["job_id"], r, h)
        self.need_edit()
        if a["km2"] > 5000:
            raise Problem(f"{a['name']} has {a['km2']:,.0f} km². One prediction can cover up to 5,000 km². Choose a smaller area.")
        if not s.get("yes"):
            return {"text": f"No forecast is stored for {a['name']} yet. I can calculate one from the yearly land-cover maps since 2017. It takes a few minutes and is a model result, not an observation. Should I start?", "confirm": {**s, "yes": True}, "status": "ask"}
        last = 2025      # last year of the yearly maps; horizons count from there
        years = sorted({1, max(1, min(10, want - last)), max(1, min(10, (want - last + 1) // 2))})
        j = platform.start_prediction(platform.PredictionIn(name=a["name"][:120], geometry=a["geometry"], horizons=years), self.request)
        return {"text": f"I started a prediction of built-up land for {a['name']} up to {last + years[-1]}. The result will appear here.", "job_id": j["job_id"], "link": f"/predictions/?id={j['job_id']}", "status": "running"}

    @staticmethod
    def _prediction(pid: str) -> dict | None:
        p = storage.run_dir(pid) / "manifest.json"
        return storage.read_json(p) if p.exists() else None

    @staticmethod
    def _prediction_text(pid: str, r: dict, h: dict) -> dict[str, Any]:
        last = r["history"][-1]
        return {"text": f"Prediction, not an observation: built-up land in {r['roi']['name']} may go from {area_report._ha(last['built_ha'])} in {last['year']} to {area_report._ha(h['built_ha'])} by {h['year']}, with an 80 % range of {area_report._ha(h['low_ha'])} to {area_report._ha(h['high_ha'])}."
                + ("" if h["tested_horizon"] else " This far ahead the method is untested.") + " Red on the map shows where it is most likely.", "map": {"prediction": {"job_id": pid, "year": h["year"]}}, "link": f"/predictions/?id={pid}"}

    def do_monitor(self, s, a) -> dict[str, Any]:
        a = self.must(a, "check")
        self.need_edit()
        if a["km2"] > 2500:
            raise Problem(f"{a['name']} has {a['km2']:,.0f} km². One regular check can cover up to 2,500 km². Choose a smaller area.")
        n = s["every_days"]
        every = {1: "every day", 7: "every week", 30: "every 30 days"}.get(n, f"every {n} days")
        if not s.get("yes"):
            return {"text": f"I will check {a['name']} {every} for new images and send an alert here when something changed. It runs until you switch it off under Monitoring. Should I start?", "confirm": {**s, "yes": True}, "status": "ask"}
        kinds = s.get("kinds") or []
        det = [d for d, on in (("index", not kinds or {"vegetation", "water"} & set(kinds)), ("cnn", not kinds or "building" in kinds), ("sar", "radar" in kinds)) if on]
        m = platform.create_monitor(platform.MonitorIn(name=a["name"][:120], geometry=a["geometry"], interval_minutes=n * 1440, params=platform.MonitorParams(detectors=det, index="mndwi" if kinds == ["water"] else "ndvi")), self.request)
        return {"text": f"{a['name']} is now checked {every}. The first check has started. Alerts appear under Monitoring.", "link": "/monitoring/", "monitor_id": m["monitor_id"]}

    def do_investigate(self, s, a) -> dict[str, Any]:
        a = self.must(a, "investigate")
        self.need_edit()
        if a["km2"] > 5000:
            raise Problem(f"{a['name']} is too large for one investigation. Choose a city, a district or one change.")
        if not a.get("event_id"):
            if not intelligence.find(geometry=a["geometry"], limit=1, **self.flt(s))["total"]:
                return self._look(s, a, f"There is no stored {self.words(s)} in {a['name']} to investigate yet. ")
        if not s.get("yes"):
            return {"text": f"I can investigate {a['name']}: I collect the evidence step by step and write a report. This takes about five minutes and uses the AI model. Should I start?", "confirm": {**s, "yes": True, "question": self.text[:480]}, "status": "ask"}
        self.text = s.get("question") or self.text
        r = platform.start_agent(platform.AgentIn(question=self.text if len(self.text) >= 5 else "What happened here?", geometry=None if a.get("event_id") else a["geometry"], event_id=a.get("event_id")), self.request)
        return {"text": f"The investigation of {a['name']} has started. The agent collects evidence step by step and writes a report. This takes about five minutes.", "job_id": r["job_id"], "report_id": r["report_id"], "link": f"/agent/?id={r['report_id']}", "status": "running"}

    def do_report(self, s, a) -> dict[str, Any]:
        a = self.must(a, "describe")
        self.need_edit()
        if a.get("event_id"):
            r = actions.event_report(a["event_id"], actions.EventReportIn(), self.request)
            return {"text": "I am making the investigation report on this change. It is ready in a minute or two, as a web page and a PDF.", "job_id": r["job_id"], "report_id": r["report_id"], "status": "running"}
        f = self.flt(s)
        r = actions.area_report(actions.ReportIn(name=a["name"][:100], geometry=a["geometry"], start=f["start"], end=f["end"], kinds=s.get("kinds") or [], type=(kind := _report_kind(self.text))), self.request)
        return {"text": f"I am making the report on {a['name']}: {research_report.TITLES[kind].lower()}. It is ready in a minute or two, as a web page and a PDF.", "job_id": r["job_id"], "report_id": r["report_id"], "status": "running"}

    def do_answer(self, s, a) -> dict[str, Any]:
        # a question about change means the place on the map, unless it names another place or asks about all of them
        about = re.search(questions._ABOUT, self.text.lower()) and not _EVERYWHERE.search(self.text) and not rag.understand(self.text)["place"]
        sel = self._selected() if s["where"] == "selected" or about else None
        sel = self._near(sel) or sel
        r = rag.ask(self.text, bbox=sel["bbox"] if sel else None, partial=lambda c: self.partial({"text": "", "claims": c, "overview": c.get("overview")}))
        if st := r.get("statistics"):
            if st["intent"] == "count" and sel and st["facts"] is not None and (kind := rag._families(self.text)) == ["building"]:       # many marks are one site, so the number alone misleads
                told = overview.build(sel["geometry"], sel["name"], families=kind)
                if told["counts"]["real"]:
                    st = st | {"text": st["text"] + f" Many of them belong to the same building site or are weak. {told['headline']}"}
            out = {"text": st["text"], "table": st["table"], "note": st["coverage"], "counted": True}
            ids = st.get("events") or []
            if ids:         # the rows can be opened on the map, and "them" in the next request means these
                found = {e["event_id"]: e for e in intelligence.find(event_ids=ids, limit=len(ids))["events"]}
                self.ctx["events"] = [i for i in ids if i in found]
                out |= {"events": [found[i] for i in self.ctx["events"]], "table": None if st["intent"] in ("list", "largest", "recent", "began") else st["table"]}
            if st.get("regions"):
                out["map"] = {"boxes": st["regions"]}
            return out
        n = sum(len(r[k]) for k in ("observations", "predictions", "interpretations"))
        return {"text": "" if r["answered"] else (r["message"] or "The stored evidence does not answer this."), "claims": {k: r[k] for k in ("observations", "interpretations", "predictions", "rejected", "evidence")} if n else None, "overview": r.get("overview"),
                "evidence_only": None if n or r.get("overview") else [{"title": e["text"][:160], "source": e["source"], "ref": e["ref"]} for e in r["evidence"][:4]]}

    def do_status(self, s, a) -> dict[str, Any]:
        jobs = [j for k in ("running", "queued") for j in event_store.list_jobs(None, limit=200) if j["status"] == k and not j.get("parent_id")]
        done = [j for j in event_store.list_jobs(None, limit=40) if j["status"] in ("succeeded", "failed") and j["created_by"] == self.user["username"] and not j.get("parent_id")][:5]
        name = lambda j: f"{KIND_NAMES.get(j['kind'], j['kind'])} “{j['params'].get('roi_name') or j['params'].get('question') or ''}”"
        rows = [[name(j), "waiting" if j["status"] == "queued" else f"{j['progress'] * 100:.0f} %, {j['message']}"] for j in jobs[:8]] + [[name(j), "finished" if j["status"] == "succeeded" else "failed: " + ((j["error"] or {}).get("message") or "")] for j in done]
        return {"text": f"{_count(len(jobs), 'job')} {'is' if len(jobs) == 1 else 'are'} running or waiting." if jobs else "Nothing is running at the moment.", "table": {"columns": ["Work", "State"], "rows": rows} if rows else None}


KIND_NAMES = {"ask": "Question", "investigation": "Analysis", "large_area": "Large area", "prediction": "Prediction", "monitor": "Regular check", "agent": "Investigation", "area_report": "Report", "explain": "Explanation", "event_forecast": "Forecast", "area_check": "Five-year check", "index": "Search index"}


def rank(flt: dict[str, Any], a: dict | None) -> list[dict[str, Any]]:
    """Changed land per analysed area, or per square of a grid inside one area. Overlapping outlines are counted once."""
    import shapely
    from shapely.geometry import mapping, shape

    if a:
        w, s, e, n = a["bbox"]
        k = 3 if a["km2"] < 25 else 4
        g = shape(a["geometry"])
        cells = [(None, g.intersection(shapely.box(w + i * (e - w) / k, s + j * (n - s) / k, w + (i + 1) * (e - w) / k, s + (j + 1) * (n - s) / k))) for j in range(k) for i in range(k)]
    else:
        with event_store._connect() as c:
            cells = [(r["name"], shape(r["geometry"])) for r in intelligence.areas(c)]
    out = []
    for name, g in cells:
        if g.is_empty:
            continue
        m = mapping(g)
        f = intelligence.find(geometry=m, limit=1_000_000, **flt)
        if not f["total"]:
            continue
        with event_store._connect() as c:
            ids = json.dumps([x["event_id"] for x in f["events"]])
            shapes = shapely.make_valid(shapely.from_geojson([r[0] for r in c.execute("SELECT geometry_geojson FROM tm_events WHERE event_id IN (SELECT value FROM json_each(?))", (ids,))]))
        land = area_km2(m) * 100
        ha = shapely.intersection(shapely.union_all(shapes), g).area / g.area * land
        years = max(1.0, (date.fromisoformat(f["last"]) - date.fromisoformat(f["first"])).days / 365.25)
        c0 = g.centroid
        if name is None:
            p = gazetteer.reverse(c0.y, c0.x, max_km=8)
            row, col = (["south", "middle", "north"][min(2, int(3 * (c0.y - a["bbox"][1]) / (a["bbox"][3] - a["bbox"][1])))], ["west", "middle", "east"][min(2, int(3 * (c0.x - a["bbox"][0]) / (a["bbox"][2] - a["bbox"][0])))])
            side = "centre" if (row, col) == ("middle", "middle") else row if col == "middle" else col if row == "middle" else f"{row}-{col}"
            name = f"{side[0].upper()}{side[1:]}" + (f", near {p['name']}" if p else "")
        out.append({"name": name, "events": f["total"], "ha": round(ha, 1), "share_pct": round(100 * ha / land, 1), "ha_per_year": round(ha / years, 1), "bbox": [round(v, 5) for v in g.bounds]})
    seen: dict[str, int] = {}
    for r in out:           # two squares can lie near the same town
        seen[r["name"]] = seen.get(r["name"], 0) + 1
        if seen[r["name"]] > 1:
            r["name"] += f" ({seen[r['name']]})"
    return out


# ------------------------------------------------------------------------------------------------------------ conversations

class Say(BaseModel):
    text: str = Field(min_length=1, max_length=500)
    thread_id: str | None = Field(default=None, max_length=40)
    area: schemas.GeometryIn | None = None
    area_name: str | None = Field(default=None, max_length=100)
    event_id: str | None = Field(default=None, max_length=40)
    view: list[float] | None = Field(default=None, min_length=4, max_length=4)
    years: list[Annotated[int, Field(ge=2016, le=2100)]] | None = Field(default=None, min_length=2, max_length=2)        # the years chosen on the timeline


class Confirm(BaseModel):
    message_id: int
    step: int = Field(ge=0, le=2)
    yes: bool


def _thread(c, thread_id: str, user: dict):
    r = c.execute("SELECT * FROM gp_threads WHERE thread_id=? AND username=?", (thread_id, user["username"])).fetchone()
    if not r:
        raise ApiError(404, "not_found", thread_id, message="This conversation does not exist.")
    return r


def _save(mid: int, status: str, text: str, doc: dict) -> None:
    with event_store._connect() as c:
        if not c.execute("UPDATE gp_messages SET status=?, text=?, doc_json=? WHERE id=? AND status!='stopped'", (status, text, json.dumps(doc, default=str), mid)).rowcount:
            raise Stopped


class Stopped(Exception):
    """The person pressed Stop. The model stops writing at the next part of its answer, and no further step begins."""


def _town(view: list[float] | None) -> bool:
    """The map shows a town or less, so "here" has a meaning."""
    return bool(view) and view[2] - view[0] < 1


def _analyst(text: str, ctx: dict) -> tuple[str, list[dict]] | None:
    """Questions of a person who studies the chosen place: the sentence before the answer, and the steps. They need no model, because each has one exact meaning in the stored data."""
    low = re.sub(r"[^a-z ]+", " ", text.lower())
    has = lambda pat: re.search(rf"\b(?:{pat})\b", low) is not None
    here = bool(ctx.get("area")) or _town(ctx.get("view"))
    if not (here or ctx.get("event_id")) or len(low.split()) > 14 or re.search(r"\d|\b(?:in|near|around|of) [A-Z]", text):
        return None
    event, many = ctx.get("event_id"), has("changes|places|findings|events|ones|sites")
    if event and not many and has("what (?:has )?(?:changed|happened)(?: here| at this place)?|what is this(?: change)?") and len(low.split()) <= 6:
        return "", [{"tool": "event", "where": "world", "event_id": event, "asked": "what"}]
    if has("simple|simpler|plain|easy") and has("explain|say|tell|english|words|language|terms"):
        return "", [{"tool": "overview", "where": "selected"}]
    if not event and has("is|are|was") and has("definitely|certainly|really|surely") and has("construction|building|buildings|built|new"):
        return ("No, this cannot be called definite. Satellites show that the ground changed, and a building mark is a sign and not a proof. "
                "These are the likely building changes with the best evidence here. Open one and ask again to see what speaks for it and against it."), [{"tool": "show_changes", "where": "selected", "kinds": ["building"], "grade": "likely"}]
    if not here:
        return None
    wide = {"where": "selected", "wide": True}
    kinds = [k for k, pat in (("building", "building|buildings|construction|built"), ("vegetation", "vegetation|plants|trees|green|forest"), ("water", "water|lake|lakes|river")) if has(pat)]
    kinds = {"kinds": kinds} if kinds else {}
    if has("need|needs|require|requires|should") and has("verif[a-z]*|checking|checked|a check|human check|review|reviewed|confirmed|confirmation"):
        return "These are the largest changes with weak evidence. A wrong one among them distorts the result the most, so check them first.", [{"tool": "show_changes", "sort": "largest", "grade": "weak", **wide, **kinds}]
    if has("strongest|best|most") and has("evidence|proof|certain|reliable|sure"):
        return None if event else ("These changes have the best evidence. They were seen by two methods, or in more than one period.", [{"tool": "show_changes", "grade": "likely", **wide, **kinds}])
    if has("most (?:important|significant|relevant|serious)|(?:main|key|biggest|important) (?:change|changes)") and (many or not event or has("which")):
        return "The places to look at first are chosen by the kind of change, its evidence and its size, as on the map.", [{"tool": "overview", **wide, **kinds}]
    if has("(?:main|key|important) (?:findings|results|points)|summary|summari[sz]e"):
        return "", [{"tool": "overview", **wide}]
    return None


def _at_once(text: str, ctx: dict) -> tuple[str | None, list[dict] | None]:
    """Small talk and a yes to the question at its end need no record and no model."""
    offered = ctx.pop("offer", False)
    if offered and re.fullmatch(r"\W*(yes|yeah|yep|ya|y|sure|ok|okay|please|yes please|haan?|ji)\W*", text.lower()):
        return None, [{"tool": "overview", "where": "selected"}]
    a, v = ctx.get("area"), ctx.get("view")
    near = None if a or not _town(v) else gazetteer.reverse((v[1] + v[3]) / 2, (v[0] + v[2]) / 2, max_km=50)
    if said := smalltalk.reply(text, f"in {a['name']}" if a else f"around {near['name']}" if near else None):
        ctx["offer"] = "Do you want to know" in said
        return said, None
    if smalltalk.unclear(text):
        items, name = gazetteer.search(text, 1)["items"], text.strip(" ?!.,")
        if items and items[0]["name"].lower() == name.lower():      # only the name of a place
            return None, [{"tool": "overview", "where": "named", "place": items[0]["label"]}]
        if items:
            return None, None
        return f"I did not understand that. {smalltalk.CAN}", None
    return None, None


def _without_model(text: str, ctx: dict) -> list[dict] | None:
    """The steps of a request that the fixed rules understand completely. The AI model would need half a minute to fill in the same form."""
    here = bool(ctx.get("area")) or _town(ctx.get("view")) and not _EVERYWHERE.search(text)
    if s := smalltalk.steps(text, selected=bool(ctx.get("area") or ctx.get("event_id")), view=_town(ctx.get("view"))):
        return s
    p = None if ctx.get("event_id") else questions.parse(text)
    if p is None or p.intent == "summary":
        return None
    if p.intent in ("list", "largest", "recent") and not p.need_area and set(p.flt) <= {"families", "categories", "seen", "roi_ids", "bbox"}:      # shown on the map. This tool also knows whether anybody looked there, and offers to do it
        year = lambda d: int(d[:4]) if "1900" < d[:4] < "2900" else None
        a, b = map(year, p.period) if p.period else (None, None)
        place = p.unanalysed or p.unknown_place or p.region and p.region["name"] or p.flt.get("bbox") and p.where.removeprefix("the surroundings of ")
        where = {"where": "named", "place": place} if place else {"where": "selected" if here else "world"}
        s = where | {"from": a, "to": b or (a and date.today().year), "sort": {"largest": "largest", "recent": "newest"}.get(p.intent), "kinds": p.flt.get("families") or sorted({intelligence.FAMILY[c] for c in p.flt.get("categories") or []})}
        return [{"tool": "show_changes", **{k: v for k, v in s.items() if v}}]
    named = p.region or p.regions or p.unknown_place or p.flt.get("bbox")
    return [{"tool": "answer", "where": "selected" if here and not named else "world"}]


def _route(text: str, ctx: dict) -> dialog.Route | None:
    """Questions that the rules understand completely, with the remembered part of the conversation."""
    a, v = ctx.get("area"), ctx.get("view")
    here = a["name"] if a else None
    if not here and _town(v):
        near = gazetteer.reverse((v[1] + v[3]) / 2, (v[0] + v[2]) / 2, max_km=50)
        here = f"the map around {near['name']}" if near else "the part on the map"
    if ctx.get("event_id") and not event_store.get_change_event(ctx["event_id"], with_history=False):
        ctx["event_id"] = None
    r = dialog.route(text, ctx, here=here, event=bool(ctx.get("event_id")))
    if r is None or r.say:
        return r
    if r.kind == "event":
        if r.asked in ("decide_real", "decide_not", "aside", "note"):
            note = re.sub(r"(?i)^(please )?(add|write|save|make) (a |this )?(note|comment)( to (this|it))?( that says| saying| that)?\s*[:,]?\s*", "", text).strip(" “”\"'") if r.asked == "note" else None
            r.steps = [{"tool": "decide", "where": "world", "event_id": r.event_id, "asked": r.asked, "note": (note or "")[:500]}]
        else:
            r.steps = [{"tool": "event", "where": "world", "event_id": r.event_id, "asked": r.asked}]
    elif r.kind == "method":
        r.steps = [{"tool": "method", "where": "world", "asked": r.asked}]
    return r


def _reply(thread_id: str, mid: int, user: dict, ctx: dict, text: str, before: str | None, steps: list[dict] | None = None) -> None:
    doc: dict[str, Any] = {"steps": []}

    def end(status: str, say: str) -> None:       # what was talked about is stored first, because the next request may come at once
        with event_store._connect() as c:
            c.execute("UPDATE gp_threads SET context_json=?, updated_at=? WHERE thread_id=?", (json.dumps({k: v for k, v in ctx.items() if k != "view"}), _now(), thread_id))
        _save(mid, status, say, doc)
    try:
        w = Work(user, ctx, text)
        if steps is None and (known := _analyst(text, ctx)):
            doc["lead"], steps = known
            ctx["just"] = None
        if steps is None:
            r = _route(text, ctx)
            if not (r and r.kind in ("event", "follow_up", "outside")):       # "what is this" with an open change, and "and in Mysuru?", are no small talk
                said, steps = _at_once(text, ctx)
                if said and not (r and r.steps):
                    return end("done", said)
            r = None if steps else r
            if r:
                doc |= {"route": r.kind, "understood": r.understood, "suggest": r.suggest}
                if r.frame:
                    ctx["frame"] = r.frame
                if r.say:
                    return end("done", r.say)
                steps = r.steps
            ctx["just"] = r.kind if r else None
            steps = steps or _without_model(text, ctx)
            if steps is None and len(text.split()) > 2 and not dialog.domain(text) and not dialog._documents(text):
                doc["route"] = "outside"
                return end("done", f"I cannot answer this. It is not something GeoPulse holds data about. {dialog.CAN}")
        if steps is None:
            sel = w._selected()
            ev = intelligence.describe(ctx["event_id"]) if ctx.get("event_id") else None
            lead = ""
            try:
                p = planner.plan(text, area=(ctx.get("area") or {}).get("name") or (sel["name"] if sel and not ev else None), event=f"{ev['name']}, {ev['area_ha']} ha" if ev else None, before=before)
            except llm.ModelOffline:        # what is stored can be told without it
                if not sel:
                    raise
                p, lead = {"steps": [{"tool": "overview", "where": "selected"}], "model": None}, "The AI is not answering right now, so I could not read your request fully. This is what is stored for the place on the map."
            steps, doc["understood_by"] = p["steps"], p["model"]
            doc["lead"] = lead
        for s in steps:
            doc["steps"].append({"tool": s["tool"], "label": LABELS[s["tool"]], "status": "waiting", "args": {k: v for k, v in s.items() if k not in ("tool", "yes")}})
        for s, d in zip(steps, doc["steps"]):
            d["status"] = "working"
            _save(mid, "working", "", doc)

            def partial(got: dict, d=d) -> None:
                d |= got
                _save(mid, "working", "", doc)
            w.partial = partial
            try:
                r = w.run(s)
                if s["tool"] in LABELS_START and r.get("status") != "ask":
                    accounts.audit(user["username"], "assistant_" + s["tool"], json.dumps({"area": (ctx.get("area") or {}).get("name"), "event": s.get("event_id") or ctx.get("event_id"), "job": r.get("job_id")}))
                d |= {"status": r.pop("status", "done"), **r}
                if r.get("suggest") and not doc.get("suggest"):
                    doc["suggest"] = r["suggest"]
                if f := dialog.remember(s) if not doc.get("understood") and s["tool"] in ("show_changes", "overview") else None:
                    ctx["frame"] = f
            except Problem as exc:
                d |= {"status": "stopped", "text": str(exc)}
            except imagery.NoPicture as exc:
                d |= {"status": "stopped", "text": str(exc)}
            except ApiError as exc:
                d |= {"status": "stopped", "text": exc.detail["error"]["message"] if isinstance(exc.detail, dict) and "error" in exc.detail else str(exc.detail)}
            except llm.ModelOffline as exc:
                d |= {"status": "stopped", "text": str(exc)}
            except Stopped:
                raise
            except Exception as exc:
                log.exception("Assistant step %s failed", s["tool"])
                d |= {"status": "failed", "text": f"This step failed: {type(exc).__name__}. Nothing was changed by it."}
        end("done", doc.get("lead") or "")
    except Stopped:
        pass
    except llm.ModelOffline as exc:
        end("failed", str(exc) if isinstance(exc, llm.ModelBusy) else "The AI is not answering right now, so I could not read your request. Choose a place on the map and ask “What changed here?”. That works without the AI.")
    except Exception as exc:
        log.exception("Assistant failed")
        end("failed", f"I could not work on this request ({type(exc).__name__}). Please try again.")


def _start(*a) -> None:
    # The thread works in the same project as the request that started it.
    threading.Thread(target=contextvars.copy_context().run, args=(_reply, *a), daemon=True, name="assistant").start()


@router.post("/assistant/messages", status_code=202, tags=["assistant"])
def say(body: Say, request: Request) -> dict[str, Any]:
    """Send a request in plain language. The reply is filled in step by step; read it with GET /api/assistant/threads/{id}."""
    user, text = auth.current(request), body.text.strip()
    if not text:
        raise ApiError(400, "invalid_input", "text", message="Write what you want to know or do.")
    now, tid = _now(), body.thread_id
    with event_store._connect() as c:
        open_ = c.execute("SELECT COUNT(*) FROM gp_messages m JOIN gp_threads t USING(thread_id) WHERE t.username=? AND m.status='working' AND m.created_at>?", (user["username"], datetime.fromtimestamp(datetime.now().timestamp() - 300, timezone.utc).isoformat())).fetchone()[0]
        if open_ >= MAX_OPEN:         # the language model serves everybody, so one person cannot take all of it
            raise ApiError(429, "busy", message="Several of your requests are still being read. Wait for one of them to finish.")
        if tid:
            ctx = json.loads(_thread(c, tid, user)["context_json"])
            if c.execute("SELECT 1 FROM gp_messages WHERE thread_id=? AND status='working' AND created_at>?", (tid, datetime.fromtimestamp(datetime.now().timestamp() - 300, timezone.utc).isoformat())).fetchone():
                raise ApiError(409, "busy", message="The assistant is still working on your last request.")
        else:
            tid, ctx = "CHAT-" + uuid.uuid4().hex[:12].upper(), {}
            c.execute("INSERT INTO gp_threads(thread_id, username, title, created_at, updated_at) VALUES (?,?,?,?,?)", (tid, user["username"], text[:80], now, now))
        prev = c.execute("SELECT text FROM gp_messages WHERE thread_id=? AND role='user' ORDER BY id DESC LIMIT 1", (tid,)).fetchone()
        ctx |= {"event_id": body.event_id, "view": body.view, "years": sorted(body.years) if body.years else None}
        if body.area:
            ctx["area"] = {"name": (body.area_name or "the selected area").strip(), "geometry": platform._geometry(body.area)}
        c.execute("INSERT INTO gp_messages(thread_id, role, text, status, created_at) VALUES (?,?,?,?,?)", (tid, "user", text, "done", now))
        mid = c.execute("INSERT INTO gp_messages(thread_id, role, text, status, created_at) VALUES (?,?,?,?,?) RETURNING id", (tid, "assistant", "", "working", now)).fetchone()[0]
    _start(tid, mid, user, ctx, text, prev["text"] if prev else None)
    return {"thread_id": tid, "message_id": mid}


@router.post("/assistant/threads/{thread_id}/stop", tags=["assistant"])
def stop(thread_id: str, request: Request) -> dict[str, Any]:
    """Stop reading the last request. What was found until now stays. Work that runs in the background is stopped on its own page."""
    user = auth.current(request)
    with event_store._connect() as c:
        _thread(c, thread_id, user)
        m = c.execute("SELECT id, doc_json FROM gp_messages WHERE thread_id=? AND status='working' ORDER BY id DESC LIMIT 1", (thread_id,)).fetchone()
        if m:
            doc = json.loads(m["doc_json"])
            for d in doc.get("steps") or []:
                if d["status"] in ("waiting", "working"):
                    d["status"] = "stopped"
            c.execute("UPDATE gp_messages SET status='stopped', text=?, doc_json=? WHERE id=? AND status='working'", ("Stopped.", json.dumps(doc, default=str), m["id"]))
    return {"thread_id": thread_id, "stopped": bool(m)}


@router.post("/assistant/threads/{thread_id}/confirm", status_code=202, tags=["assistant"])
def confirm(thread_id: str, body: Confirm, request: Request) -> dict[str, Any]:
    user = auth.current(request)
    with event_store._connect() as c:
        t = _thread(c, thread_id, user)
        m = c.execute("SELECT * FROM gp_messages WHERE id=? AND thread_id=?", (body.message_id, thread_id)).fetchone()
        doc = json.loads(m["doc_json"]) if m else {}
        s = (doc.get("steps") or [None] * 3)[body.step] if m and body.step < len(doc.get("steps") or []) else None
        if not s or s["status"] != "ask":
            raise ApiError(409, "invalid_input", "confirm", message="This question was already answered.")
        go = s.pop("confirm")
        s |= {"status": "done" if body.yes else "stopped", "text": s["text"].replace(" Should I start?", " You agreed." if body.yes else " You declined, so nothing was started.")}
        c.execute("UPDATE gp_messages SET doc_json=? WHERE id=?", (json.dumps(doc, default=str), m["id"]))
        if not body.yes:
            return {"thread_id": thread_id, "message_id": m["id"]}
        asked = c.execute("SELECT text FROM gp_messages WHERE thread_id=? AND id<? AND role='user' ORDER BY id DESC LIMIT 1", (thread_id, m["id"])).fetchone()
        mid = c.execute("INSERT INTO gp_messages(thread_id, role, text, status, created_at) VALUES (?,?,?,?,?) RETURNING id", (thread_id, "assistant", "", "working", _now())).fetchone()[0]
        ctx = json.loads(t["context_json"])
        if s.get("map", {}).get("area"):         # the area the question was about, even when the map moved since
            a = s["map"]["area"]
            ctx |= {"area": {"name": a["name"], "geometry": a["geometry"]}, "event_id": None}
    _start(thread_id, mid, user, ctx, asked["text"] if asked else "", None, [go if go["tool"] == "decide" else {**go, "where": "selected"}])
    return {"thread_id": thread_id, "message_id": mid}


def _not_run(j: dict, kinds: list[str]) -> str:
    """Methods that were asked for but could not work, in words. "Nothing found" would be wrong for them."""
    ids = [k["run_id"] for k in event_store.child_jobs(j["job_id"])] if j["kind"] == "large_area" else [j["run_id"]]
    runs = [r for r in map(event_store.get_run, filter(None, ids)) if r]
    if not runs:
        return ""
    names = {"cnn": "buildings (the building detector could not work here)", "sar": "radar (no fitting radar scenes)", "index": "vegetation and water"}
    out = []
    for d in runs[0]["params"].get("detectors") or []:
        bad = sum(d not in intelligence.methods_run(r["params"], r["summary"]) for r in runs)
        if bad:
            out.append(names[d] + ("" if bad == len(runs) else f" in {bad} of {len(runs)} parts"))
    return "; ".join(out) + "." if out else ""


def _finish(s: dict, user: dict) -> bool:
    """Looks up the background work of a step. True when something changed."""
    j = event_store.get_job(s["job_id"])
    if not j or j["status"] in ("queued", "running"):
        now = {"progress": round(j["progress"], 3), "message": "Waiting for a free worker" if j["status"] == "queued" else j["message"]} if j else None
        if j is None:
            s |= {"status": "failed", "text": "The background work no longer exists."}
            return True
        s["now"] = now
        return False
    s.pop("now", None)
    if j["status"] != "succeeded":
        why = (j["error"] or {}).get("message") or j["status"]
        s |= {"status": "failed" if j["status"] != "cancelled" else "stopped", "text": f"{KIND_NAMES.get(j['kind'], 'The work')} did not finish: {why}"}
        return True
    p, w = j["params"], Work(user, {}, "")
    s["status"] = "done"
    if j["kind"] in ("investigation", "large_area"):
        a = s["args"]
        r = intelligence.find(geometry=p["geometry"], limit=12, **w.flt({"kinds": a.get("kinds"), "from": a.get("from"), "to": a.get("to")}))
        n = w.words({"kinds": a.get("kinds")})
        s["events"], s["refresh"] = r["events"], j["job_id"]
        s["text"] = f"The analysis of {p['roi_name']} is finished. " + (f"It holds {_count(r['total'], n)}, {area_report._ha(r['area_ha'])} in total. The most important is {r['events'][0]['name'][0].lower() + r['events'][0]['name'][1:]} of {area_report._ha(r['events'][0]['area_ha'])}." if r["total"] else f"No {n} was found.")
        lost = _not_run(j, a.get("kinds") or [])
        if lost:
            s["text"] += f" Not covered: {lost}"
    elif j["kind"] == "prediction":
        r = Work._prediction(j["job_id"])
        if r and r.get("status") == "ok" and r.get("horizons"):
            s |= Work._prediction_text(j["job_id"], r, r["horizons"][-1]) | {"status": "done", "map": {**(s.get("map") or {}), "prediction": {"job_id": j["job_id"], "year": r["horizons"][-1]["year"]}}}
        else:
            s["text"] = f"No prediction is possible here: {(r or {}).get('reason') or 'no result'}."
    elif j["kind"] in ("agent", "area_report"):
        with event_store._connect() as c:
            row = c.execute("SELECT doc_json FROM gp_reports WHERE report_id=?", (s["report_id"],)).fetchone()
        d = json.loads(row["doc_json"]) if row else {}
        if j["kind"] == "agent":
            s["text"] = "The investigation is finished." if d.get("enough", True) else f"The investigation stopped, because the stored evidence is not enough. {d.get('message', '')}"
            s["claims"] = {k: d.get(k) or [] for k in ("observations", "interpretations", "predictions", "rejected", "evidence")} if d.get("evidence") and d.get("enough", True) else None
        else:
            s["text"] = "The report is ready. " + " ".join((d.get("summary") or [])[:3])
            s["files"] = [{"name": f, "url": f"/api/area-reports/{s['report_id']}/{f}"} for f in d.get("files") or []]
    return True


@router.get("/assistant/threads", tags=["assistant"])
def threads(request: Request) -> list[dict[str, Any]]:
    with event_store._connect() as c:
        return [dict(r) for r in c.execute("SELECT thread_id, title, created_at, updated_at FROM gp_threads WHERE username=? ORDER BY updated_at DESC LIMIT 50", (auth.current(request)["username"],))]


@router.get("/assistant/threads/{thread_id}", tags=["assistant"])
def thread(thread_id: str, request: Request) -> dict[str, Any]:
    user = auth.current(request)
    with event_store._connect() as c:
        t = _thread(c, thread_id, user)
        rows = [dict(r) for r in c.execute("SELECT * FROM gp_messages WHERE thread_id=? ORDER BY id", (thread_id,))]
    busy = False
    for m in rows:
        doc = json.loads(m.pop("doc_json"))
        if m["status"] == "working" and (datetime.now(timezone.utc) - datetime.fromisoformat(m["created_at"])).total_seconds() > 420:
            m |= {"status": "failed", "text": "The server was restarted while I worked on this. Please ask again."}
            _save(m["id"], "failed", m["text"], doc)
        changed = [_finish(s, user) for s in doc.get("steps") or [] if s.get("status") == "running" and s.get("job_id")]
        if any(changed):
            _save(m["id"], m["status"], m["text"], doc)
        busy = busy or m["status"] == "working" or any(s.get("status") == "running" for s in doc.get("steps") or [])
        m["doc"] = doc
    return {"thread_id": thread_id, "title": t["title"], "messages": rows, "busy": busy}


@router.delete("/assistant/threads/{thread_id}", tags=["assistant"])
def forget(thread_id: str, request: Request) -> dict[str, bool]:
    with event_store._connect() as c:
        _thread(c, thread_id, auth.current(request))
        c.execute("DELETE FROM gp_messages WHERE thread_id=?", (thread_id,))
        c.execute("DELETE FROM gp_threads WHERE thread_id=?", (thread_id,))
    return {"deleted": True}


__all__ = ["router", "Work", "rank"]
