"""Questions with a number for an answer: how many, how much, which area most, per year, per kind, largest, latest, trend.

The sentence is read with fixed rules, the database counts, and the reply is put together from the result. No language model takes part, so the
numbers are right by construction, the answer comes in milliseconds and it works while the AI models are switched off. A sentence these rules do
not understand completely returns None and goes to the evidence search instead."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
import json
import re
from typing import Any

from . import analytics, event_store, gazetteer, intelligence, rag, sites
from .intelligence import where_sql

_KIND_WORDS = [  # the more exact wording first
    (r"vegetation (loss(es)?|lost|decreas\w*|decline)|(loss of|lost) (vegetation|forest|trees|green\w*)|deforest\w*|forest loss|tree (loss|cover loss)|(vegetation|forest|trees?|green\w*) (was |were |is |has been |have been )?(lost|disappear\w*|vanish\w*|cleared|cut)|(vegetation|forest|trees?) (did )?(disappear|vanish)", {"categories": ["vegetation_loss_signal"]}, "vegetation loss"),
    (r"vegetation (gain|increas\w*|growth)|regrow\w*|greening|(plants?|trees?|forests?|vegetation|green\w*) (that |which )?(grew|grow\w*|came|come|return\w*)( back| again)?|more (plants?|trees?|green\w*|vegetation)", {"categories": ["vegetation_gain_signal"]}, "vegetation gain"),
    (r"(less|loss of|decreas\w* (in|of)|shrinking) water|water (loss|decreas\w*)", {"categories": ["water_decrease_signal"]}, "less water"),
    (r"(more|new|increas\w* (in|of)) water|water (gain|increas\w*)|flood\w*", {"categories": ["water_increase_signal"]}, "more water"),
    (r"new constructions?", {"categories": ["new_construction_signal"]}, "new construction"),
    (r"construction|buil[dt]\w*|urban\w*|hous(e|es|ing)|development", {"families": ["building"]}, "building changes"),
    (r"vegetation|forest\w*|trees?|crops?|green", {"families": ["vegetation"]}, "vegetation changes"),
    (r"water([ -]bod(y|ies))?|lakes?|rivers?|reservoirs?", {"families": ["water"]}, "water changes"),
    (r"radar", {"families": ["radar"]}, "radar changes"),
]
# Does a change last? Judged from the image series of the place (persistence.py), so it is a filter like any other.
_STAYS = [(r"(?:not|no longer) (?:permanent|lasting|persistent)\w*|(?:only |just |merely )?(?:seasonal|yearly cycle|temporary)\w*", "yearly", "seasonal"),
          (r"persist\w*|permanent\w*|lasting|long-lasting|for good|irreversibl\w*|still (?:there|gone|visible)", "lasting", "lasting"),
          (r"(?:have |has )?(?:recover\w*|returned|come back|came back|regrown|grown back)", "returned", "returned")]
_SUREST = r"(?:(?:most|best|highest|greatest|strongest) (?:confiden\w+|certain\w*|reliab\w+|sure|trust\w*|supported|confirmed|evidence|convincing)|surest|(?:are |am )?(?:we|you) (?:most )?(?:certain|sure|confident)(?: about| of)?)"
_HERE = r"\b(?:(?:in|inside|within|for|of) )?(?:an?|the|this|that|my) (?:selected|chosen|current|drawn|marked) (?:region|area|place|site|zone|polygon|map|view)|\b(?:in|inside|within|for|of) (?:this|that|my) (?:region|area|place|zone|polygon|map|view)\b"
NEAR_KM = 2.0       # around a position without a distance
_ABOUT = r"\b(changes?|events?|detections?|constructions?|buil[dt]\w*|urban\w*|vegetation|forest\w*|trees?|crops?|water|flood\w*|radar|sites?|hectares?|ha|changed|developments?|trends?|lost|gained|happen\w*)\b"
_NOT_OURS = r"\b(people|persons?|population|inhabitants|residents|jobs?|price|prices|cost|money|rupees|dollars|families|cars|schools?|hospitals?|floors?|stor(e|ey)s|owners?|compan(y|ies)|temperature|rain\w*|satellites?|bands?|images?)\b"
_EXPLAIN = r"\b(who|whom|whose|why|mean|means|meaning|explain|how (do|does|did|is|are|can|sure|accurate|reliable)|(be)?cause[sd]?|reasons?|should|could|will|would|predict\w*|forecast\w*|future|next year)\b"


@dataclass
class Query:
    intent: str
    flt: dict[str, Any] = field(default_factory=dict)
    what: str = "changes"
    where: str = "all analysed areas"
    when: str = ""
    region: dict | None = None
    unknown_place: str | None = None
    unanalysed: str | None = None
    period: tuple[str, str] | None = None
    other: tuple[str, str] | None = None
    limit: int = 5
    need_area: bool = False             # "in this area", but none is selected
    regions: list[dict] = field(default_factory=list)       # the two or more places of a comparison


def parse(q: str, *, bbox: list[float] | None = None, start: str | None = None, end: str | None = None, today: date | None = None) -> Query | None:
    low = " " + re.sub(r"\s+", " ", q.lower().replace("-wise", " wise")) + " "
    surest = re.search(rf"\b{_SUREST}\b", low)
    if re.search(r"\b(EVT|TM)-[A-Z0-9]", q.upper()) or re.search(_NOT_OURS, low) or re.search(_EXPLAIN, low):
        return None
    places = _places_named(low) if re.search(r"\b(compare|compared|comparison|than|versus|vs|or|difference)\b", low) else []
    if len(places) < 2 and not re.search(_ABOUT, low):
        return None
    years = [int(y) for y in re.findall(r"\b(20[0-4]\d)\b", q)]
    intent = None
    place_word = r"(regions?|areas?|places?|cit(?:y|ies)|districts?|locations?|towns?)"
    if len(places) >= 2:
        intent = "compare_places"
    elif surest and re.search(r"\b(which|what|show|list|find|give)\b", low):
        intent = "surest"
    elif len(set(years)) >= 2 and re.search(r"\b(compare|compared|than|versus|vs|or)\b", low):
        intent = "compare"
    elif re.search(rf"\b(which|what|rank|top|list) (\w+ ){{0,3}}?{place_word}\b.*\b(most|largest|biggest|highest|least|fewest|lowest|more|active|fastest)\b|\b(per|by|each|every|for each) {place_word}\b|\b{place_word} wise\b", low):
        intent = "by_region"
    elif re.search(r"\b(per|by|each|every) year\b|\byear wise\b|\byearly\b|\bannual\w*|\btrends?\b|\bover the years\b|\b(which|what) year\b|\b(increasing|decreasing|rising|falling|accelerating|slowing)\b", low):
        intent = "by_year"
    elif re.search(r"\b(per|by|each|which|what|every) (kinds?|types?|categor(y|ies))\b|\bbreakdown\b|\b(kind|type|category) wise\b|\bkinds? of change", low):
        intent = "by_category"
    elif re.search(r"\b(largest|biggest|major)\b", low):
        intent = "largest"
    elif re.search(r"\b(latest|newest|most recent|recent(ly)?)\b", low):
        intent = "recent"
    elif re.search(r"\bhow (much|large|big)\b|\btotal (\w+ )?(area|land|hectares)\b|\bhow many hectares\b|\bhectares\b", low):
        intent = "area"
    elif re.search(r"\bhow many\b|\bnumber of\b|\bcount\b|\btotal\b", low):
        intent = "count"
    elif re.search(r"\b(summar\w+|overview|statistics|stats)\b|\bwhat (has )?(changed|happened)\b", low):
        intent = "summary"
    elif re.search(r"\bwhen (did|was|were|has|have)\b.*\b(beg[aiu]n|start(ed)?|first|appear(ed)?)\b", low):
        intent = "began"
    elif re.search(r"\b(which|what|where|list|show|find|are there|is there)\b", low):
        intent = "list"
    if intent is None:
        return None
    near, km, point = bool(re.search(r"\b(near|around|close to|within|surroundings of)\b", low)), rag.parse_radius(re.sub(r"(?i)km²|km2|square kilomet\w+", "", q)), rag.parse_point(q)
    if intent == "list" and point and not re.search(r"\bwhich\b|\blist\b|\bshow\b", low):
        intent = "summary"
    out = Query(intent)
    rest = re.sub(rf"\b{_SUREST}\b", " ", low) if surest else low
    for pat, stays, word in _STAYS:
        if re.search(rf"\b(?:{pat})\b", low):
            rest, out.flt["stays"] = re.sub(rf"\b(?:{pat})\b", " ", rest), stays
            break
    else:
        word = ""
    for pat, flt, name in _KIND_WORDS:
        if re.search(rf"\b(?:{pat})\b", low):
            rest = re.sub(rf"\b(?:{pat})\b", " ", rest)
            out.flt |= flt
            out.what = name
            break
    if word:
        out.what = f"{word} {out.what}"
    if re.search(r"\bconfirmed\b", low):
        out.flt["review"] = "confirmed"
        out.what = f"confirmed {out.what}"
    if m := re.search(r"\b(?:larger|bigger|more|greater|over|above|at least)\s+(?:than\s+)?(\d+(?:\.\d+)?)\s*(ha|hectares?|km²|km2|square kilomet\w+)\b", low):
        ha = float(m[1]) * (1 if m[2].startswith("h") else 100)
        out.flt["min_area"] = ha
        out.what += f" of at least {ha:g} ha"
    if m := re.search(r"\b(?:top|largest|latest|newest|biggest|first) (\d{1,2})\b|\b(\d{1,2}) (?:largest|biggest|latest|newest|most recent)\b", low):
        out.limit = max(1, min(20, int(m[1] or m[2])))

    # ---- time
    a, b = rag.parse_time(q, today)
    if re.search(r"\b(after|since|from)\b", low) is None and a and not b and len(years) == 1:
        b = f"{years[0]}-12-31"
    a, b = start or a, end or b
    if intent == "compare":
        out.period, out.other = (f"{min(years)}-01-01", f"{min(years)}-12-31"), (f"{max(years)}-01-01", f"{max(years)}-12-31")
    elif a or b:
        out.period = (a or "1900-01-01", b or "2999-12-31")
        full = bool(a and b and a[5:] == "01-01" and b[5:] == "12-31")
        out.when = (f" in {a[:4]}" if full and a[:4] == b[:4] else f" from {a[:4]} to {b[:4]}" if full else f" between {_day(a)} and {_day(b)}" if a and b else f" since {_day(a)}" if a else f" until {_day(b)}")
        new = bool(re.search(r"\b(new|appeared|started|began|first seen)\b", low)) and "new construction" not in low
        out.flt["first_seen" if new else "seen"] = out.period
        if new:
            out.what = f"new {out.what}"

    # ---- place
    if intent == "compare_places":
        out.regions, out.where = places, " and ".join(r["name"] for r in places)
        return out
    if point:
        km = km or NEAR_KM
        out.flt["event_ids"], out.where = _inside(intelligence.circle(*point, km), out.flt), f"{km:g} km around {point[1]:.4f}, {point[0]:.4f}"
        out.flt["bbox"] = _box_of(point, km)
        if not any(_touch(r["bbox"], out.flt["bbox"]) for r in analytics.regions()):
            out.unanalysed = out.where
        return out
    if not bbox and re.search(_HERE, low) and not any(re.search(rf"(?<!\w){re.escape(r['name'].lower())}(?!\w)", low) for r in analytics.regions()):
        out.need_area = True
        return out
    rest = re.sub(_HERE, " ", rest)
    if bbox:
        out.flt["bbox"], out.where = tuple(bbox), "the selected area"
        return None if intent in ("list", "began") and set(re.findall(r"[^\W\d_]+", rest)) - _LIST_WORDS else out
    def clear(place: str) -> Query | None:
        """A list is given only when every word of the question was used. "Which changes are harvest?" asks for something the filters do not know."""
        left = set(re.findall(r"[^\W\d_]+", rest)) - set(re.findall(r"[^\W\d_]+", place.lower())) - _LIST_WORDS
        left = {w for w in left if not w.isdigit()}
        return None if intent in ("list", "began", "surest") and left else out

    known = sorted(analytics.regions(), key=lambda r: -len(r["name"]))
    hit = next((r for r in known if len(r["name"]) > 2 and re.search(rf"(?<!\w){re.escape(r['name'].lower())}(?!\w)", low)), None)
    if hit is None:     # "Hinjawadi" finds the area "Hinjawadi, Maharashtra"
        words = set(re.findall(r"[^\W\d_]{4,}", low)) - _COMMON
        part = [r for r in known if (lead := re.split(r"[,(:]", r["name"])[0].strip().lower()) and len(lead) > 3 and (lead in low or lead.split()[0] in words)]
        hit = part[0] if len(part) == 1 else None
    if hit and (km or near and intent not in ("list", "began")):       # "within 5 km of Hinjawadi": a circle around the middle of the area, tested on the real outlines
        w, south, e, n = hit["bbox"]
        km = km or 3.0
        out.flt["event_ids"], out.where = _inside(intelligence.circle((w + e) / 2, (south + n) / 2, km), out.flt), f"{km:g} km around the middle of {hit['name']}"
        out.flt["bbox"] = _box_of(((w + e) / 2, (south + n) / 2), km)
        return clear(hit["name"])
    if hit:
        out.region, out.where = hit, hit["name"]
        out.flt["roi_ids"] = hit["roi_ids"]
        return clear(hit["name"])
    p = gazetteer.find_in_text(re.sub(r"\b(Change|Events?|Show|List|Give|Total|Number|Count|Summar\w+|Compare|Top|Rank|Overview|Recent|Latest|Largest|Biggest)\b", lambda m: m[0].lower(), q))
    if p and p["kind"] != "coordinates":
        out.where = ("the surroundings of " if near else "") + p["label"]
        w, south, e, n = p["bbox"]
        if km:
            out.where = f"{km:g} km around the middle of {p['label']}"
            middle = ((w + e) / 2, (south + n) / 2)
            out.flt["event_ids"], out.flt["bbox"] = _inside(intelligence.circle(*middle, km), out.flt), _box_of(middle, km)
            return clear(p["label"])
        pad = 0.03 if near else 0.0             # about 3 km
        out.flt["bbox"] = (w - pad, south - pad, e + pad, n + pad)
        if not any(_touch(r["bbox"], p["bbox"]) for r in known):
            out.unanalysed = p["label"]
    elif m := re.search(r"\b(?:in|for|of|at|inside)\s+(?:the\s+)?((?:[A-Z][\w’'-]+\s?)+)", q):
        out.unknown_place = m[1].strip()
        return None if intent in ("list", "began") else out
    return clear(p["label"] if p else "")


def _places_named(low: str) -> list[dict]:
    """Analysed areas that the sentence names, in its order. "Hinjawadi" means the area "Hinjawadi, Pune" when no other begins like this."""
    known = analytics.regions()
    lead = lambda r: re.split(r"[,(:/]", r["name"])[0].strip().lower()
    at: dict[int, dict] = {}
    for r in sorted(known, key=lambda r: -len(r["name"])):
        for name in {r["name"].lower(), lead(r)}:
            if len(name) < 3 or name != r["name"].lower() and sum(lead(o) == name for o in known) > 1:
                continue
            if m := re.search(rf"(?<!\w){re.escape(name)}(?!\w)", low):
                if not any(a <= m.start() < a + len(lead(o)) for a, o in at.items()):
                    at[m.start()] = r
                break
    return [at[a] for a in sorted(at)][:4]


def _inside(geometry: dict, flt: dict) -> list[str]:
    return [e["event_id"] for e in intelligence.find(geometry=geometry, limit=1_000_000, **{k: v for k, v in flt.items() if k not in ("bbox", "event_ids")})["events"]]


def _box_of(point, km: float) -> tuple[float, ...]:
    from .geo import roi_bounds

    return tuple(roi_bounds(intelligence.circle(*point, km)))


_LIST_WORDS = set("""which what when where list show shows showing me find are is there any all the a an of in near around close to at from since until before after between and during within do does did was were has have had been
we you begin began begun start started first appear appeared seen visible detected found stored known new confirmed change changes event events detection detections site sites signal signals place places area areas region please
locations location spots experienced happened occurred past last previous recent two three four five six seven eight nine ten days last km kilometres kilometers only not that there your our
events' body bodies give tell it its they their have across among as by
january february march april may june july august september october november december year years month months""".split())

_COMMON = set("area areas changes change events event total number many which have been most more year years each with from since until large largest recent latest construction building buildings vegetation water forest radar hectares "
              "analysed analyzed region regions place places show list what happened changed new city north south east west central lake river park village".split())


def _touch(a, b) -> bool:
    return a[2] >= b[0] and b[2] >= a[0] and a[3] >= b[1] and b[3] >= a[1]


def _day(s: str) -> str:
    d = date.fromisoformat(s)
    return f"{d.day} {d:%B %Y}"        # "%-d" does not exist on Windows


def _spot(e: dict) -> str:
    """Where a change lies, in words. The rows below carry the code for whoever needs it."""
    from . import sites

    at = sites.where(e["lon"], e["lat"])
    return f", {at}" if at else ""


def _n(n: int, one: str = "stored change") -> str:
    return f"{n:,} {one}{'' if n == 1 else 's'}"


def _ha(v: float) -> str:
    return f"{v:,.2f} ha" if 0 < v < 10 else f"{v:,.1f} ha"


def _span(t: dict) -> str:
    return f"{t['first'][:10]} to {t['last'][:10]}" if t.get("first") else ""


def _event_rows(ids: list[dict]) -> dict:
    return {"columns": ["Event", "Kind", "Area", "First seen", "Last seen", "Size (ha)"], "rows": [[e["event_id"], e["name"], e["place"], e["first"], e["last"], e["area_ha"]] for e in ids], "link": 0}


def answer(q: str, *, bbox: list[float] | None = None, start: str | None = None, end: str | None = None) -> dict[str, Any] | None:
    """{intent, answered, text, facts, table, events, filters, coverage, method} or None when this is not a question about numbers."""
    p = parse(q, bbox=bbox, start=start, end=end)
    if p is None:
        return None
    base = {"intent": p.intent, "filters": {"what": p.what, "where": p.where, "when": p.when.strip() or "all dates"}, "table": None, "events": [], "facts": []}
    if p.need_area:
        return base | {"answered": False, "text": "No area is selected. Choose one on the map or name a place in the question, and I will count the changes there.", "coverage": _coverage(p), "method": METHOD}
    if p.unknown_place:
        return base | {"answered": False, "text": f"I do not know a place called “{p.unknown_place}”, and none of the analysed areas has this name.", "coverage": _coverage(p), "method": METHOD}
    if p.unanalysed:
        return base | {"answered": False, "text": f"No analysis has covered {p.unanalysed} yet, so there is nothing to count. This does not mean that nothing changed there.", "coverage": _coverage(p), "method": METHOD}
    got = _ANSWERS[p.intent](p)
    if p.flt.get("stays"):
        got["text"] += _judged(p)
    return base | {"answered": True, **got, "coverage": _coverage(p), "method": METHOD}


def _judged(p: Query) -> str:
    """How many changes could not be judged. Without this a low number would look like good news."""
    rest = {k: v for k, v in p.flt.items() if k != "stays"}
    if "event_ids" in rest:          # these were picked with the filter on
        return ""
    sql, a = where_sql(**rest)
    with event_store._connect() as c:
        n, known = c.execute(f"SELECT COUNT(*), COUNT(*) FILTER (WHERE i.stays IN ('lasting', 'yearly', 'returned')) FROM gp_event_index i WHERE {sql}", a).fetchone()
    if known == n:
        return " Judged by the image series of each place, not by a person."
    return f" This could be judged for {known:,} of {n:,} changes, from the image series of each place. The other {n - known:,} have too few images and are not counted here."


METHOD = "Counted from the stored change events by the database, without a language model. Merged and rejected events are left out. " + analytics.OVERLAP_NOTE


def _coverage(p: Query) -> str:
    known = analytics.regions()
    if p.region or p.regions:
        ids = [i for r in p.regions or [p.region] for i in r["roi_ids"]]
    else:
        box = p.flt.get("bbox")
        ids = [i for r in known if box is None or _touch(r["bbox"], box) for i in r["roi_ids"]]
    with event_store._connect() as c:
        rows = c.execute(f"SELECT observations_json o FROM tm_runs WHERE roi_id IN ({','.join('?' * len(ids[:900]))})", ids[:900]).fetchall()
    days = sorted({str(o.get("acquired_at") or o.get("date"))[:10] for r in rows for o in json.loads(r["o"] or "[]")} - {"None"})
    n = len([r for r in known if set(r["roi_ids"]) & set(ids)])
    if not n:
        return "No area has been analysed yet."
    return f"Covers {n} analysed area{'s' if n != 1 else ''}" + (f" with satellite images from {days[0]} to {days[-1]}." if days else ".") + " Places that were not analysed are not counted."


def _count(p: Query) -> dict:
    t = analytics.totals(**p.flt)
    text = f"{_n(t['events'])} ({p.what}) in {p.where}{p.when}." if p.what != "changes" else f"{_n(t['events'])} in {p.where}{p.when}."
    if t["events"]:
        text += f" Their outlines cover {_ha(t['area_ha'])}. {t['confirmed']:,} {'is' if t['confirmed'] == 1 else 'are'} confirmed by a person, {t['waiting_for_review']:,} wait for review."
    return {"text": text, "facts": [{"label": "Change events", "value": t["events"]}, {"label": "Area (ha)", "value": t["area_ha"]}, {"label": "Confirmed", "value": t["confirmed"]}, {"label": "Waiting for review", "value": t["waiting_for_review"]}]}


def _area(p: Query) -> dict:
    t, cats = analytics.totals(**p.flt), analytics.categories(**p.flt)
    text = f"{_ha(t['area_ha'])} in {p.where}{p.when}" + (f" ({p.what})" if p.what != "changes" else "") + f", from {_n(t['events'])}."
    return {"text": text, "facts": [{"label": "Area (ha)", "value": t["area_ha"]}, {"label": "Change events", "value": t["events"]}], "table": _cat_table(cats) if len(cats) > 1 else None}


def _cat_table(cats: list[dict]) -> dict:
    return {"columns": ["Kind of change", "Events", "Area (ha)"], "rows": [[c["name"], c["events"], c["area_ha"]] for c in cats]}


def _by_category(p: Query) -> dict:
    cats = analytics.categories(**p.flt)
    if not cats:
        return {"text": f"No changes are stored in {p.where}{p.when}."}
    big = max(cats, key=lambda c: c["area_ha"])
    text = f"{cats[0]['name']} is the most frequent kind in {p.where}{p.when}, with {_n(cats[0]['events'], 'event')}." + (f" {big['name']} covers the most ground, {_ha(big['area_ha'])}." if len(cats) > 1 else "")
    return {"text": text, "table": _cat_table(cats)}


def _by_region(p: Query) -> dict:
    flt = {k: v for k, v in p.flt.items() if k != "roi_ids"}
    rows = analytics.regions(**flt)
    if not rows:
        return {"text": "No area has been analysed yet."}
    by_n, by_ha = rows[0], max(rows, key=lambda r: r["area_ha"])
    what = f" ({p.what})" if p.what != "changes" else ""
    text = f"{by_n['name']} has the most changes{what}{p.when}: {by_n['events']:,}."
    if len(rows) > 1:
        text += f" The largest changed area is in {by_ha['name']}: {_ha(by_ha['area_ha'])}." if by_ha is not by_n else f" It also has the largest changed area: {_ha(by_ha['area_ha'])}."
        text += " The areas differ in size and in the images used, so a higher number does not prove faster development."
    return {"text": text, "table": {"columns": ["Area", "Events", "Area (ha)", "Last change seen"], "rows": [[r["name"], r["events"], r["area_ha"], r["last_observed"]] for r in rows[:20]]}}


def _years(p: Query) -> list[tuple[int, int, float]]:
    """Events and detected area per year of the later image."""
    flt = {k: v for k, v in p.flt.items() if k not in ("seen", "first_seen")}
    sql, a = where_sql(**flt)
    t, extra = "", []
    if p.period and p.intent != "compare":
        t, extra = " AND d.after BETWEEN ? AND ?", list(p.period)
    if flt.get("categories"):
        t, extra = t + f" AND d.category IN ({','.join('?' * len(flt['categories']))})", extra + list(flt["categories"])
    with event_store._connect() as c:
        return [(int(r[0]), r[1], r[2]) for r in c.execute(f"SELECT substr(d.after, 1, 4) y, COUNT(DISTINCT d.event_id), SUM(d.area) FROM gp_detections d JOIN gp_event_index i ON i.event_id=d.event_id WHERE {sql}{t} GROUP BY 1 ORDER BY 1", (*a, *extra))]


def _by_year(p: Query) -> dict:
    ys = _years(p)
    if not ys:
        return {"text": f"No {p.what} in {p.where}{p.when}."}
    top = max(ys, key=lambda y: y[1])
    text = f"{p.what[:1].upper() + p.what[1:]} in {p.where}: most were seen in {top[0]} ({_n(top[1])})."
    if len(ys) >= 3:
        text += f" The first year with changes is {ys[0][0]} ({ys[0][1]:,}), the last is {ys[-1][0]} ({ys[-1][1]:,})."
    text += " The number of satellite images differs between years, so this is not a pure growth rate."
    return {"text": text, "table": {"columns": ["Year", "Events with a change", "Detected area (ha)"], "rows": [[y, n, round(ha, 1)] for y, n, ha in ys], "chart": "bar"}}


def _compare(p: Query) -> dict:
    ys = {y: (n, ha) for y, n, ha in _years(p)}
    a, b = int(p.period[0][:4]), int(p.other[0][:4])
    (na, ha), (nb, hb) = ys.get(a, (0, 0.0)), ys.get(b, (0, 0.0))
    more = f"{abs(nb - na):,} {'more' if nb > na else 'fewer'} than in {a}" if na != nb else f"the same number as in {a}"
    text = f"In {p.where}, {_n(nb)}{'' if p.what == 'changes' else f' ({p.what})'} had a change in {b}, {more}. In {a} there were {na:,}. The detected area was {_ha(ha)} in {a} and {_ha(hb)} in {b}."
    return {"text": text + " The number of satellite images can differ between the two years.", "table": {"columns": ["Year", "Events with a change", "Detected area (ha)"], "rows": [[a, na, round(ha, 1)], [b, nb, round(hb, 1)]]}}


def _list(p: Query, sort: str, word: str) -> dict:
    ev = intelligence.find(sort=sort, limit=p.limit, **p.flt)["events"]
    if not ev:
        return {"text": f"No {p.what} in {p.where}{p.when}."}
    e = ev[0]
    text = f"The {word} {'of the ' + p.what + ' ' if p.what != 'changes' else 'change '}in {p.where}{p.when} is {e['name'].lower()}{_spot(e)}, {_ha(e['area_ha'])}, seen from {e['first']} to {e['last']}." if e["first"] != e["last"] else \
        f"The {word} {'of the ' + p.what + ' ' if p.what != 'changes' else 'change '}in {p.where}{p.when} is {e['name'].lower()}{_spot(e)}, {_ha(e['area_ha'])}, seen on {e['first']}."
    return {"text": text, "table": _event_rows(ev), "events": [x["event_id"] for x in ev]}


def _matches(p: Query, began: bool) -> dict:
    got = intelligence.find(sort="first" if began else "largest", limit=10, **p.flt)
    ev, t = got["events"], analytics.totals(**p.flt)
    if not ev:
        return {"text": f"No {p.what} {'is' if p.what == 'new construction' else 'are'} stored in {p.where}{p.when}."}
    what = f" ({p.what})" if p.what != "changes" else ""
    if began:
        text = f"{_n(t['events'])}{what} in {p.where}{p.when}. The earliest was first seen on {_day(ev[0]['first'])}, the newest on {_day(intelligence.find(sort='latest_start', limit=1, **p.flt)['events'][0]['first'])}. A change began some time between the image before that day and that day; the page of each event gives the range."
    else:
        text = f"{_n(t['events'])}{what} in {p.where}{p.when}, together {_ha(t['area_ha'])}. The largest is {ev[0]['name'].lower()}{_spot(ev[0])}, {_ha(ev[0]['area_ha'])}, first seen on {_day(ev[0]['first'])}."
    if not began and not p.region and "event_ids" not in p.flt:
        by = [r for r in analytics.regions(**p.flt) if r["events"]]
        if len(by) > 1:
            text += " By area: " + ", ".join(f"{r['name']} {r['events']:,}" for r in by[:5]) + (f" and {len(by) - 5} more" if len(by) > 5 else "") + "."
    if t["events"] > len(ev):
        text += f" The table shows the {len(ev)} {'earliest' if began else 'largest'}."
    return {"text": text, "table": _event_rows(ev), "events": [x["event_id"] for x in ev]}


def _summary(p: Query) -> dict:
    t, cats, big = analytics.totals(**p.flt), analytics.categories(**p.flt), intelligence.find(sort="largest", limit=3, **p.flt)["events"]
    if not t["events"]:
        return {"text": f"No changes are stored in {p.where}{p.when}."}
    text = f"{p.where[:1].upper() + p.where[1:]}{p.when}: {_n(t['events'])} with {_ha(t['area_ha'])} in total, seen from {_span(t)}. The most frequent kind is {cats[0]['name'].lower()} ({cats[0]['events']:,}). The largest one is {big[0]['name'].lower()}{_spot(big[0])}, {_ha(big[0]['area_ha'])}. " \
           f"{t['seen_more_than_once']:,} of them were seen on more than one date and {t['confirmed']:,} are confirmed by a person."
    return {"text": text, "table": _cat_table(cats), "events": [e["event_id"] for e in big], "facts": [{"label": "Change events", "value": t["events"]}, {"label": "Area (ha)", "value": t["area_ha"]}]}


def _surest(p: Query) -> dict:
    """The sites with the best evidence. The level counts evidence (two kinds of satellite, several periods, checked by a person) and is not a probability."""
    got = sites.top(limit=p.limit, surest=True, **p.flt)
    top = got["sites"]
    if not top:
        return {"text": f"No {p.what} in {p.where}{p.when}."}
    lv, s = got["levels"], top[0]
    text = f"{lv['high']:,} of {got['total_sites']:,} sites in {p.where}{p.when} have high confidence, {lv['medium']:,} medium and {lv['low']:,} low. At the top is {s['headline'].lower()}, {_ha(s['area_ha'])}, {s['where'] or s['place'] or ''}. " \
           + ("Reasons: " + "; ".join(x[:1].lower() + x[1:] for x in s["confidence"]["for"]) + ". " if s["confidence"]["for"] else "") + "The level counts the evidence. It is not a probability."
    return {"text": text, "events": [s["event_id"] for s in top], "table": {"columns": ["Event", "What", "Where", "Confidence", "Why", "Size (ha)"], "link": 0,
            "rows": [[s["event_id"], s["headline"], s["where"] or s["place"], s["confidence"]["level"], "; ".join(s["confidence"]["for"]) or "-", s["area_ha"]] for s in top]}}


def _compare_places(p: Query) -> dict:
    """Two to four analysed areas side by side. Areas differ in size, so the share of the ground is given next to the sum."""
    from .geo import area_km2

    kinds: dict[str, dict[str, tuple[int, float]]] = {}
    rows, odd = [], []
    with event_store._connect() as c:
        for r in p.regions:
            t = analytics.totals(**p.flt, roi_ids=r["roi_ids"])
            shapes = c.execute("SELECT geometry_geojson FROM tm_rois WHERE roi_id IN (SELECT value FROM json_each(?))", (json.dumps(r["roi_ids"]),)).fetchall()
            km2 = sum(area_km2(json.loads(g[0])) for g in shapes)
            runs = c.execute("SELECT params_json, summary_json, observations_json FROM tm_runs WHERE roi_id IN (SELECT value FROM json_each(?))", (json.dumps(r["roi_ids"]),)).fetchall()
            methods = sorted({m for q in runs for m in intelligence.methods_run(json.loads(q[0] or "{}") or {}, json.loads(q[1] or "{}")) }) if all(json.loads(q[0] or "{}").get("geometry") for q in runs) else []
            days = {str(o.get("acquired_at") or o.get("date"))[:10] for q in runs for o in json.loads(q[2] or "[]")}
            if p.period:
                days = {d for d in days if p.period[0] <= d <= p.period[1]}
            rows.append({"name": r["name"], "n": t["events"], "ha": t["area_ha"], "km2": km2, "per": t["area_ha"] / km2 if km2 else 0.0, "days": len(days), "methods": methods})
            for k in analytics.categories(**p.flt, roi_ids=r["roi_ids"]):
                kinds.setdefault(k["name"], {})[r["name"]] = (k["events"], k["area_ha"])
    most, dense = max(rows, key=lambda r: r["n"]), max(rows, key=lambda r: r["per"])
    what = f" ({p.what})" if p.what != "changes" else ""
    text = "; ".join(f"{r['name']}: {_n(r['n'])}{what}, {_ha(r['ha'])}, which is {r['per']:.2f} ha per km²" for r in rows) + f"{p.when and ','}{p.when}. "
    if not any(r["n"] for r in rows):
        text += "No such change is stored in any of them."
    else:
        text += f"{most['name']} has the most events" + (", and also the largest share of changed ground." if dense is most else f", but {dense['name']} has the larger share of changed ground.")
    if len({tuple(r["methods"]) for r in rows}) > 1:
        odd.append("they were analysed with different methods")
    if max(r["days"] for r in rows) > 1.25 * max(1, min(r["days"] for r in rows)):
        odd.append("the number of image dates differs (" + ", ".join(f"{r['days']} for {r['name']}" for r in rows) + ")")
    if odd:
        text += " Compare with care: " + " and ".join(odd) + "."
    table = {"columns": ["Kind of change", *(f"{r['name']}: {x}" for r in rows for x in ("events", "ha"))], "rows": [[k, *(v for r in rows for v in by.get(r["name"], (0, 0.0)))] for k, by in sorted(kinds.items(), key=lambda kv: -sum(v[0] for v in kv[1].values()))]}
    table["rows"].append(["All together", *(v for r in rows for v in (r["n"], r["ha"]))])
    table["rows"].append(["Size of the area (km²)", *(v for r in rows for v in (round(r["km2"], 1), ""))])
    return {"text": text, "table": table, "regions": [{"name": r["name"], "bbox": r["bbox"]} for r in p.regions]}


_ANSWERS = {"surest": _surest, "compare_places": _compare_places, "count": _count, "area": _area, "by_category": _by_category, "by_region": _by_region, "by_year": _by_year, "compare": _compare, "summary": _summary,
            "largest": lambda p: _list(p, "largest", "largest"), "recent": lambda p: _list(p, "newest", "latest"),
            "list": lambda p: _matches(p, False), "began": lambda p: _matches(p, True)}
