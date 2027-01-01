"""What matters in an area, in words for somebody who plans a town or buys a plot there. Everything is counted by rules from stored changes, so it is ready at once.

It answers four questions: what changed, why it matters, how sure this is, and what to do next. It also says what nobody has looked at."""
from __future__ import annotations

from collections import Counter
from datetime import date
import json
import math
import re
from typing import Any


from . import event_store, intelligence, memo, scan, sites
from .geo import roi_bounds
from .sites import BARE, BUILD, GREEN_DOWN, GREEN_UP, LESS_BARE, ROUGH, SMOOTH, WET_DOWN, WET_UP

# How much a kind of change usually matters to a planner or a buyer, from 0 to 1. Crops and seasons matter least.
MATTERS = {BUILD: 1.0, GREEN_DOWN: 0.8, WET_UP: 0.8, WET_DOWN: 0.8, BARE: 0.6, ROUGH: 0.5, SMOOTH: 0.45, GREEN_UP: 0.3, LESS_BARE: 0.3}
SURE = {"high": 1.0, "medium": 0.8, "low": 0.4}
PASSING = 0.1                   # for changes that are the season, went back to the old state, or lie on water or in a river bed
IMPORTANT = 0.3                 # below this a place is listed, but never called important
NAMES = {BUILD: ("new building work", "places with new building work"), GREEN_DOWN: ("lost plants or trees", "places that lost plants or trees"), GREEN_UP: ("more plants", "places with more plants"),
         WET_UP: ("more water", "places with more water"), WET_DOWN: ("less water", "places with less water"), BARE: ("opened ground", "places with newly opened ground"), LESS_BARE: ("less bare ground", "places with less bare ground"),
         ROUGH: ("rougher ground", "places where radar sees new structures or rougher ground"), SMOOTH: ("smoother ground", "places where radar sees levelled ground or removed structures")}
WHY = {BUILD: "New buildings change what the land is used for, and often its price and the traffic around it.",
       GREEN_DOWN: "Cleared ground is often the first step before building. It can also be a harvest, so the season matters here.",
       GREEN_UP: "More plants usually mean a crop, planting or a wetter year. It rarely matters for building.",
       WET_UP: "Ground that was dry is now under water. Check for flooding before you build or buy here.",
       WET_DOWN: "A pond or river became smaller. It can be a dry year, or water that is being filled in to gain land.",
       BARE: "The ground was opened up. This often happens before building starts.", LESS_BARE: "Open ground was covered again, for example by plants.",
       ROUGH: "Radar sees something new that sticks out, such as walls, material or machines. It cannot say what it is.",
       SMOOTH: "Radar sees flatter ground. Something may have been levelled or taken down."}
DO = {BUILD: "Compare the pictures, then check whether a building permit exists for this plot.", GREEN_DOWN: "Compare the pictures. If the ground is still bare, ask who cleared it and what is planned there.",
      WET_UP: "Compare the pictures, then ask for the flood records of this place.", WET_DOWN: "Compare the pictures, then check whether the water body is protected.",
      BARE: "Compare the pictures, then ask what is planned there.", ROUGH: "Compare the pictures to see what stands there now.", SMOOTH: "Compare the pictures to see what is gone."}
CHECK_FIRST = "Look at the pictures first. If you see nothing new, mark it as not a real change."
SURE_TEXT = {"high": "Strong evidence", "medium": "Some evidence", "low": "Weak evidence, check the picture"}
NEIGHBOURS_M, CLUSTER = 400.0, 3        # building places this close to each other, and this many of them, are told as one
SHOW = 5
MIN_SHARE = 0.8                 # below this share of scanned ground nothing is said about where most changes are


def _km(a: dict, b: dict) -> float:
    return math.hypot((a["lon"] - b["lon"]) * 111.32 * math.cos(math.radians(a["lat"])), (a["lat"] - b["lat"]) * 110.57)


def _passing(s: dict) -> bool:
    c = s["confidence"]
    return s["review"] != "confirmed" and (c["seasonal"] or c.get("stays") in ("yearly", "returned") or sites.WATERY in c["against"])


def _maybe_crop(s: dict) -> bool:
    """Plants or open soil that changed, without proof that it lasted. Most such places are fields."""
    return s["category"] in (GREEN_DOWN, GREEN_UP, BARE, LESS_BARE) and s["confidence"].get("stays") != "lasting" and s["review"] != "confirmed"


def importance(s: dict) -> float:
    """0 to 1 from the kind of change, the evidence and the size. Size counts least, because the largest changes of most towns are fields.

    New changes and places inside a regularly checked area come a little earlier. `insights.factors` tells the same reasons in words."""
    size = min(1.0, max(0.0, math.log10(max(s["area_ha"], 0.01) / 0.02) / 2.7))
    return MATTERS.get(s["category"], 0.3) * SURE[s["confidence"]["level"]] * (0.55 + 0.45 * size) * (PASSING if _passing(s) else 1.0 if not _maybe_crop(s) else 0.3 if s["area_ha"] > 30 else 0.7) * (1.2 if s["review"] == "confirmed" else 1.0) * (1.0 if s.get("recent", True) else 0.9) * (1.1 if s.get("watched") else 1.0)


def size_text(ha: float) -> str:
    m2 = ha * 10_000
    if m2 < 2500:
        return f"about {max(50, round(m2, -2 if m2 >= 950 else -1)):,.0f} m²"
    fields = ha / 0.714         # a football pitch of 105 by 68 m
    return f"about {ha:.1f} ha, {'the size of a football pitch' if 0.75 <= fields < 1.5 else 'half a football pitch' if fields < 0.75 else f'{fields:,.0f} football pitches'}" if ha < 30 else f"about {ha:,.0f} ha"


def _month(d: str) -> str:
    return f"{date.fromisoformat(d[:10]):%b %Y}"


def when_text(s: dict) -> str:
    a, b = s.get("began_after"), s["first"]
    return f"between {_month(a)} and {_month(b)}" if a and a[:7] != b[:7] else f"in {_month(b)}"


def _look(s: dict, n: int) -> dict[str, Any]:
    low = s["confidence"]["level"] == "low"
    return {**{k: s[k] for k in ("event_id", "headline", "category", "family", "confidence", "lon", "lat", "area_ha", "review", "began_after", "first", "last")}, "events": s.get("events", 1), "rank": n, "where": s.get("where") or s.get("place"),
            "what": f"{s['headline']}, {size_text(s['area_ha'])}. This happened {when_text(s)}.", "why": WHY.get(s["category"], "") if not (s["category"] == GREEN_DOWN and s["confidence"].get("stays") == "lasting") else "The plants have not come back in the years after. Cleared ground is often the first step before building.", "sure": SURE_TEXT[s["confidence"]["level"]],
            "next": CHECK_FIRST if low else DO.get(s["category"], "Compare the pictures, then mark it as a real change or not.")}


def _clusters(building: list[dict]) -> list[list[dict]]:
    """Building places that lie next to each other, largest group first."""
    import numpy as np

    if len(building) < CLUSTER:
        return []
    lat, lon = np.array([s["lat"] for s in building]), np.array([s["lon"] for s in building])
    group, free = [], set(range(len(building)))
    while free:
        todo, mine = [free.pop()], []
        while todo:
            i = todo.pop()
            mine.append(i)
            d = np.hypot((lon - lon[i]) * 111_320 * math.cos(math.radians(lat[i])), (lat - lat[i]) * 110_570)
            near = free & set(np.flatnonzero(d <= NEIGHBOURS_M).tolist())
            free -= near
            todo += near
        if len(mine) >= CLUSTER:
            group.append([building[i] for i in mine])
    return sorted(group, key=lambda g: -len(g))


def _together(places: list[dict]) -> list[dict[str, Any]]:
    """Changes that belong together, and the reason why."""
    out = []
    for g in _clusters([s for s in places if s["category"] == BUILD])[:2]:
        mid = {"lon": sum(s["lon"] for s in g) / len(g), "lat": sum(s["lat"] for s in g) / len(g)}
        wide = 2 * max(_km(mid, s) for s in g)
        first, last = min(s["first"] for s in g), max(s["first"] for s in g)
        out.append({"text": f"{len(g)} places with new building work lie close together {sites.where(**mid) or 'here'}, within about {max(0.1, wide):.1f} km. They appeared {'in ' + first[:4] if first[:4] == last[:4] else f'from {first[:4]} to {last[:4]}'}.",
                    "why": "Several new buildings next to each other are often one development, such as a housing estate or an industrial site.", "event_ids": [s["event_id"] for s in g][:60], "lon": mid["lon"], "lat": mid["lat"], "km": round(max(0.3, wide), 2)})
    ids = [s["event_id"] for s in places if s["category"] == BUILD]
    if ids:
        with event_store._connect() as c:
            marks: dict[str, dict[str, str]] = {}
            for q in ("a", "b"):
                other = "b" if q == "a" else "a"
                for r in sites._in(c, f"SELECT r.{q} me, i.category cat, i.first first FROM gp_relations r JOIN gp_event_index i ON i.event_id=r.{other} WHERE r.kind IN ('same_place', 'followed_by') AND i.category IN ('{GREEN_DOWN}', '{BARE}') AND i.review!='rejected' AND r.{q} IN ({{}})", ids):
                    marks.setdefault(r["me"], {})[r["cat"]] = min(r["first"], marks.get(r["me"], {}).get(r["cat"], "9999"))
        start = {s["event_id"]: s["first"] for s in places}
        before = [i for i, m in marks.items() if any(f < start[i] for f in m.values())]
        same = [i for i, m in marks.items() if i not in before and any(f == start[i] for f in m.values())]
        n = len(before) + len(same)
        if n >= 2:
            out.append({"text": f"At {n} places with new building work, the plants or the soil on the same ground changed {'in the same period' if not before else 'before or in the same period'}.",
                        "why": "Ground that is cleared and then built on is the usual course of construction, so the two signs support each other.", "event_ids": (before + same)[:60]})
    return out


def _region(places: list[dict], geometry: dict) -> str | None:
    """The part of the area that holds most places. Only said when more than half of them lie there."""
    if len(places) < 8:
        return None
    w, s, e, n = roi_bounds(geometry)
    x, y = (w + e) / 2, (s + n) / 2
    count = Counter((("north" if p["lat"] >= y else "south"), ("east" if p["lon"] >= x else "west")) for p in places)
    (ns, ew), k = count.most_common(1)[0]
    if k > 0.5 * len(places):
        return f"{ns}-{ew}"
    halves = Counter()
    for (a, b), v in count.items():
        halves[a] += v
        halves[b] += v
    half, k = halves.most_common(1)[0]
    return half if k >= 0.62 * len(places) else None


def _share_text(x: float) -> str:
    return "less than 1%" if x < 0.01 else f"{min(99, round(100 * x))}%"


def _checked(name: str, geometry: dict, start: str | None, end: str | None) -> dict[str, Any]:
    """Which part was scanned, in words, and whether a scan of the rest is worth starting."""
    cov = intelligence.coverage(geometry)
    to = date.fromisoformat(end) if end else date.today()
    since = date.fromisoformat(start) if start else date(int(cov["years"][0]) if cov["years"] else to.year - 5, 1, 1)
    try:
        s = scan.status(geometry, since, to, ["cnn", "index", "sar"]) if scan.area_km2(geometry) <= 20_000 else None
    except ValueError:          # more parts than one scan may have
        s = None
    years = cov["years"]
    span = f" on images from {years[0]} to {years[-1]}" if len(years) > 1 else ""
    share, seen = (s["share"], s["seen_share"]) if s else (cov["share"], cov["share"])
    if seen <= 0:
        text = f"Nobody has scanned {name} yet, so this says nothing about change there."
    elif s and s["complete"]:
        text = f"All of {name} was scanned{span}."
    elif share > 0.005:
        text = f"Not checked: only {_share_text(share)} of {name} was scanned{span}. Nothing can be said about the rest."
        if seen - share > 0.05:
            text = f"Only {_share_text(share)} of {name} was scanned in full{span}. Another {_share_text(seen - share)} was scanned in an older or a smaller way, which finds fewer changes."
    else:
        text = f"{_share_text(seen)} of {name} was scanned{span}, but in an older or a smaller way that finds fewer changes. Scan it again to see all of them."
    return {"share": share, "seen_share": seen, "complete": bool(s and s["complete"]), "missing_km2": s and s["missing_km2"], "minutes": s and s["minutes"], "years": years, "methods": cov["detectors"], "text": text, "since": since.year}


def _places(n: int) -> str:
    return f"{n:,} place{'' if n == 1 else 's'}"


LIMITS = "The pictures have cells of 10 m. Most houses under 150 m² are missed, and causes, owners and permits cannot be seen from space."


def build(geometry: dict, name: str = "this area", start: str | None = None, end: str | None = None, families: list[str] | None = None) -> dict[str, Any]:
    """The same answer for the same stored changes. Kept until something new is stored."""
    key = (json.dumps(geometry, sort_keys=True), name, start, end, tuple(sorted(families or ())))
    return memo.remember("overview", key, lambda: _build(geometry, name, start, end, families))


def _build(geometry: dict, name: str, start: str | None, end: str | None, families: list[str] | None) -> dict[str, Any]:
    flt = {k: v for k, v in {"start": start, "end": end, "families": families}.items() if v}
    found, places = sites.ranked(geometry=geometry, **flt)
    checked = _checked(name, geometry, start, end)
    for s in places:
        s["matters"] = importance(s)
    passing = [s for s in places if _passing(s)]
    real = sorted((s for s in places if not _passing(s)), key=lambda s: -s["matters"])
    levels = Counter(s["confidence"]["level"] for s in real)
    sure = levels["high"] + levels["medium"]

    # places to look at first: important, apart from each other, and not all of one kind while others matter, too
    first: list[dict] = []
    for most, least, many in ((3, IMPORTANT, SHOW), (SHOW, IMPORTANT, SHOW), (SHOW, IMPORTANT * 0.7, 3)):       # weaker places only fill a list that would be very short
        for s in real:
            if s.get("dismissed"):
                continue
            if len(first) < many and s["matters"] >= least and s not in first and all(_km(s, f) > 0.5 for f in first) and sum(f["category"] == s["category"] for f in first) < most:
                first.append(s)
    first.sort(key=lambda s: -s["matters"])
    first = sites.finish(first)
    weak_only = not first and real
    if weak_only:
        first = sites.finish(real[:3])

    years = checked["years"]
    period = f"{years[0]} to {years[-1]}" if len(years) > 1 else ""
    if start or end:
        period = f"{start[:4] if start else years[0] if years else 'the start'} to {end[:4] if end else years[-1] if years else 'today'}"
    title = name[:1].upper() + name[1:] + (f", {period}" if period else "")
    said: list[str] = []
    kinds = Counter(s["category"] for s in real)
    top = kinds.most_common(1)[0][0] if kinds else None
    if not places:
        headline = f"{title}: no change was found in the part that was scanned." if checked["seen_share"] > 0 else f"{name[:1].upper() + name[1:]} has not been scanned yet."
    elif not real:
        headline = f"{title}: nothing important. All {len(places)} changes look like the normal season, went back, or lie in a river bed or on water."
    else:
        lead = BUILD if kinds[BUILD] else top       # building work is what a planner or a buyer asks for first
        good = sum(s["category"] == lead and s["confidence"]["level"] != "low" for s in real)
        maybe, what = kinds[lead] - good, NAMES.get(lead, ("change", ""))[0]
        headline = f"{title}: " + (f"{_places(good)} with likely {what}" + (f", and {maybe:,} possible {'one' if maybe == 1 else 'ones'}" if maybe else "") if good else f"{_places(maybe)} with possible {what}") + "."
        rest = [(NAMES[c][0], n) for c, n in kinds.most_common() if c in NAMES and c not in (ROUGH, SMOOTH)]
        radar = kinds[ROUGH] + kinds[SMOOTH]
        if len(kinds) > 1:
            said.append(f"In all, {_places(len(real))} changed: " + ", ".join(f"{n:,} {t}" for t, n in rest) + (f"{' and ' if rest else ''}{radar:,} where only radar sees rougher or smoother ground" if radar else "") + ".")
        if weak_only:
            said.append("None of them stands out as important. The evidence is weak or the change is small.")
        region = _region(real, geometry) if checked["share"] >= MIN_SHARE else None
        by_year = Counter(s["first"][:4] for s in real)
        y, k = by_year.most_common(1)[0]
        bits = ([f"Most are in the {region}"] if region else []) + ([f"{'the' if region else 'The'} most showed up in the images of {y} ({k} of {len(real)})"] if len(real) >= 8 and len(by_year) > 1 and k >= 0.3 * len(real) else [])
        if bits:
            said.append(", and ".join(bits) + ".")
        said.append(f"{sure:,} of these {'has' if sure == 1 else 'have'} more than one sign. The other {len(real) - sure:,} are possible changes that need a look at the picture." if sure and sure < len(real) else
                    "All of them have more than one sign." if sure else "Each of them has only one sign so far, so treat them as possible changes until you have looked at the picture.")
    if passing and real:
        said.append(f"{len(passing):,} more look like the normal season of fields, went back to the old state, or lie in a river bed or on water. They are left out here.")
    overall = "high" if real and levels["high"] >= 0.5 * len(real) else "medium" if real and sure >= 0.5 * len(real) else "low"
    todo = []
    if first:
        todo.append({"do": "look", "text": f"Open place 1{f', {first[0]['where']}' if first[0].get('where') else ''}, and compare the pictures.", "event_id": first[0]["event_id"]})
    if not checked["complete"]:
        todo.append({"do": "scan", "text": "Scan the rest." if checked["seen_share"] > 0 else "Scan this area."})
    if real:
        todo.append({"do": "watch", "text": "Have this area checked regularly, to hear about new building work."})
    return {"name": name, "headline": headline, "said": said, "look_first": [_look(s, n) for n, s in enumerate(first, 1)], "important": bool(first) and not weak_only, "together": _together(real),
            "counts": {"changes": found["total"], "places": len(places), "real": len(real), "sure": sure, "possible": len(real) - sure, "passing": len(passing), "partial": found["total"] > len(found["events"])},
            "kinds": [{"category": c, "family": intelligence.FAMILY.get(c, "other"), "name": NAMES.get(c, (c, c))[0], "places": n} for c, n in kinds.most_common()],
            "sure": {"level": overall, "text": (f"{levels['high']:,} strong, {levels['medium']:,} with some evidence, {levels['low']:,} weak." if real else "There is nothing to judge.")}, "checked": checked, "limits": LIMITS, "next": todo}


def of_event(event_id: str) -> dict[str, Any] | None:
    """The same card for one change."""
    s = sites.of_event(event_id)
    return _look(s, 1) if s else None


_CODE = re.compile(r"\b(?:EVT|TM|DET|RUN|INV)-[0-9A-Z]+\b")
_POSITION = re.compile(r"\s*[,(]?\s*(?:\b(?:at|near|located at|position)\s+)?\d{1,3}(?:\.\d+)?\s*°\s*[NS]?\s*,?\s*(?:and\s+)?\d{1,3}(?:\.\d+)?\s*°\s*[EW]?\)?")


# Levels of an index or of the radar echo: "from 0.48 to 0.04", "by 0.32", "from -11.35 to -8.20 dB". Sizes and distances have a unit behind them and stay.
_NUM = r"[-−+]?\d+\.\d+"
_LEVEL = re.compile(rf"\s*\(?\b(?:from|by|of|at|to|about|around)\s+(?:about\s+)?(?:{_NUM}(?:\s*dB)?\s+to\s+{_NUM}\s*dB|{_NUM}\s*dB|[-−+]?[01]\.\d+(?:\s+to\s+[-−+]?[01]\.\d+)?)(?!\.?\d|\s*(?:to\b|ha\b|hectare|km|m²|m\b|%|percent|square|football))\)?")


def plain(text: str, names: dict[str, str]) -> str:
    """A sentence of the language model without codes and positions. A place is called by its name; `names` holds one for each code."""
    text = re.sub(rf"\s*\((?:[Ee]vents? )?{_CODE.pattern}(?:(?:, | and ){_CODE.pattern})*\)", "", text)
    text = re.sub(rf"(?:\b(?:[Tt]he )?(?:[Cc]hange )?[Ee]vent\s+)?{_CODE.pattern}", lambda m: names.get(_CODE.search(m[0])[0], "this place"), text)
    text = re.sub(r"\b[Rr]adar backscatter\b", "radar echo", re.sub(r"\b(?:vegetation index |greenness index )?\(?NDVI\)?", "greenness", _LEVEL.sub("", text)))
    text = re.sub(r"\s+([,.;])", r"\1", _POSITION.sub("", text)).strip()
    return text[:1].upper() + text[1:]


def name_of(p: dict[str, Any]) -> str:
    return f"the place {p['where']}" if re.match(r"[\d.]+ km ", p["where"] or "") else f"the place in {p['where']}" if p["where"] else "this place"


def as_sentences(o: dict) -> list[str]:
    """The overview for the language model: names and plain words, without codes and positions, so that the model cannot repeat them."""
    out = [" ".join([o["headline"], *o["said"]])]
    out += [f"Place {p['rank']}, {p['where'] or 'in this area'}: {p['what']} {p['sure']}. {'. '.join([*p['confidence']['for'], *p['confidence']['against']][:3])}." for p in o["look_first"]]
    out += [f"{t['text']} {t['why']}" for t in o["together"]]
    return [*out, o["checked"]["text"]]
