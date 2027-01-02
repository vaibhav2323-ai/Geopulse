"""Sites: nearby changes read as one place, with a plain headline, the evidence behind it and a hint what to do next.

A town easily has hundreds of detected patches. A viewer needs the few places that matter and how sure they are.
Everything here is counted from stored detections. The level of confidence counts evidence. It is not a probability."""
from __future__ import annotations

from datetime import date
import math
from typing import Any

from . import event_store, gazetteer, intelligence
from .intelligence import FAMILY, PLAIN

REACH_M = 150.0         # a site takes in changes this close to its main change
MAX_EVENTS = 12_000      # beyond this only the highest ranked changes are grouped
SHARE = 0.2             # a signal of a second change names the site when it covers this part of the main change
WORK_SHARE = 0.3        # building work names the change when it makes up this part of its detected ground
SAME_TIME_DAYS = 45     # image pairs of two methods may differ by this much and still mean the same period

BUILD, BARE, LESS_BARE = "new_construction_signal", "builtup_or_bare_increase_signal", "builtup_or_bare_decrease_signal"
GREEN_DOWN, GREEN_UP = "vegetation_loss_signal", "vegetation_gain_signal"
WET_UP, WET_DOWN = "water_increase_signal", "water_decrease_signal"
ROUGH, SMOOTH = "radar_backscatter_increase_signal", "radar_backscatter_decrease_signal"
WORK, SEASONAL = {BUILD, BARE, ROUGH}, {GREEN_DOWN, GREEN_UP, WET_UP, WET_DOWN, BARE, LESS_BARE}
# Which signals fit together when they lie on the same ground in the same period. A pair that is not listed is no confirmation.
FITS = {BUILD: {BARE, GREEN_DOWN, ROUGH}, BARE: {BUILD, GREEN_DOWN, ROUGH, SMOOTH}, LESS_BARE: {GREEN_UP}, GREEN_DOWN: {BUILD, BARE, ROUGH, SMOOTH, WET_UP}, GREEN_UP: {LESS_BARE, ROUGH, WET_DOWN},
        WET_UP: {GREEN_DOWN, SMOOTH}, WET_DOWN: {GREEN_UP, BARE, ROUGH}, ROUGH: {BUILD, BARE, GREEN_DOWN, GREEN_UP, WET_DOWN}, SMOOTH: {GREEN_DOWN, BARE, WET_UP}}
HEADLINE = {GREEN_DOWN: "Plants disappeared", GREEN_UP: "More plants", WET_UP: "More water", WET_DOWN: "Less water", BARE: "More bare or built-up ground", LESS_BARE: "Less bare or built-up ground",
            ROUGH: "Surface became rougher", SMOOTH: "Surface became smoother"}
MEANS = {BUILD: "The building detector marks this as new. It misses most buildings under 150 m², and some marks are wrong, so look at the pictures.",
         GREEN_DOWN: "Green cover dropped between two images. Clearing, harvest or a dry year can all look like this.", GREEN_UP: "Green cover rose between two images. Planting, a crop or a wetter year can all look like this.",
         WET_UP: "More open water than in the earlier image.", WET_DOWN: "Less open water than in the earlier image.", BARE: "Soil, rock or built-up ground became more visible.", LESS_BARE: "Soil, rock or built-up ground became less visible.",
         ROUGH: "Radar sees a rougher surface, for example new structures, machines or higher plants. It cannot say which.", SMOOTH: "Radar sees a smoother surface, for example levelled ground or removed structures. It cannot say which."}
METHOD = {"cnn": "building detector", "sar": "radar", "index": "colour change in optical images"}
# How many of 10 marks touched a really new building, by the score of the network: 2,834 marks on the 15 test places (experiments/detection_1_3/reliability.json).
SCORE_HITS = ((0.60, "about 6 of 10"), (0.45, "3 to 4 of 10"), (0.0, "only about 2 of 10"))
LEVELS = intelligence.LEVELS
WATERY = "It lies on water, in a river bed or on a shore, where water and sand move every year"


def _method(detector: str) -> str:
    return detector if detector in ("cnn", "sar") else "index"


def _day(s: str) -> int:
    return date.fromisoformat(s[:10]).toordinal()


def _same_time(a: list[dict], b: list[dict]) -> bool:
    """True when some image pair of one change and some pair of the other share more than a moment."""
    for x in a:
        for y in b:
            shared = min(_day(x["after"]), _day(y["after"])) - max(_day(x["before"]), _day(y["before"]))
            shorter = min(_day(x["after"]) - _day(x["before"]), _day(y["after"]) - _day(y["before"]))
            if shared >= min(SAME_TIME_DAYS, shorter):
                return True
    return False


def comparisons(dets: list[dict]) -> int:
    """How many separate periods show the change. Pairs that share half of the shorter one are the same period looked at twice."""
    n, start, end = 0, 0, 0
    for b, a in sorted(((_day(d["before"]), _day(d["after"])) for d in dets), key=lambda p: p[1]):
        if not n or 2 * (min(a, end) - max(b, start)) < min(a - b, end - start):
            n, start, end = n + 1, b, a
    return n


def _recent(day: str | None, latest: str | None) -> bool:
    return bool(day and latest) and _day(latest) - _day(day) <= SAME_TIME_DAYS


def _in(conn, sql: str, ids: list[str]):
    """Runs a query with {} as the list of ids, in parts, because SQLite limits the number of values."""
    for i in range(0, len(ids), 800):
        part = ids[i:i + 800]
        yield from conn.execute(sql.format(",".join("?" * len(part))), part)


def _agreeing(conn, leads: list[dict]) -> tuple[dict[str, list[dict]], dict[str, list[dict]]]:
    """For each main change: other changes on the same ground, in the same period, with a signal that fits. And all detections."""
    ids = [e["event_id"] for e in leads]
    pairs = {(r["a"], r["b"]): r["overlap"] for q in ("a", "b") for r in _in(conn, f"SELECT a, b, overlap FROM gp_relations WHERE kind='same_place' AND {q} IN ({{}})", ids)}
    others = sorted({x for p in pairs for x in p} - set(ids))
    rows = {e["event_id"]: e for e in leads} | {r["event_id"]: intelligence.row_out(r) for r in _in(conn, "SELECT * FROM gp_event_index WHERE state!='resolved' AND review!='rejected' AND event_id IN ({})", others)}
    dets: dict[str, list[dict]] = {}
    for r in _in(conn, "SELECT event_id, detector, category, before, after, area, delta FROM gp_detections WHERE event_id IN ({})", list(rows)):
        dets.setdefault(r["event_id"], []).append(dict(r))
    out: dict[str, list[dict]] = {i: [] for i in ids}
    for (a, b), overlap in pairs.items():
        for me, other in ((a, b), (b, a)):
            if me in out and other in rows and rows[other]["category"] in FITS.get(rows[me]["category"], ()) and _same_time(dets.get(me, []), dets.get(other, [])):
                shared = overlap * min(rows[me]["area_ha"], rows[other]["area_ha"])
                out[me].append(rows[other] | {"covers": min(1.0, shared / max(rows[me]["area_ha"], 1e-6))})
    return out, dets


def _off_season(d: dict) -> bool:
    """The two images show different times of the year, so plants, soil and water differ even where nothing happened."""
    a, b = (date.fromisoformat(d[k][:10]).timetuple().tm_yday for k in ("before", "after"))
    return min(abs(a - b), 365 - abs(a - b)) > SAME_TIME_DAYS


def tell(lead: dict, partners: list[dict], dets: dict[str, list[dict]]) -> dict[str, Any]:
    """What the main change most likely is, and the detections that speak for exactly that.

    One change can hold several signals: a small new building, rougher ground around it, and a field next to it that dried out later.
    The signal on most of the ground gives the name. Building work counts as one signal, seen as new roofs or as rougher ground."""
    mine = dets.get(lead["event_id"]) or [{"detector": "ndvi", "category": lead["category"], "before": lead["first"], "after": lead["last"], "area": lead["area_ha"]}]
    total = sum(d["area"] for d in mine) or 1
    ground = lambda cats: sum(d["area"] for d in mine if d["category"] in cats)
    near = [p | {"dets": dets.get(p["event_id"], [])} for p in partners]
    builders = [d for d in mine if d["category"] == BUILD]
    if builders and ground(WORK) >= WORK_SHARE * total:
        cat, core = BUILD, [d for d in mine if d["category"] in WORK]
    else:
        cat = max({d["category"] for d in mine}, key=lambda c: (ground({c}), c))
        core = [d for d in mine if d["category"] == cat]
        found = [p for p in near if p["category"] == BUILD and _same_time(core, p["dets"]) and BUILD in FITS.get(cat, ())]
        if found and (cat in (ROUGH, BARE) or sum(p["covers"] for p in found) >= SHARE):       # rougher ground with a new roof on it is building work
            cat, core = BUILD, core + [d for p in found for d in p["dets"] if d["category"] == BUILD]
        elif cat in (ROUGH, SMOOTH):            # the optical signal says more to a viewer than the radar echo
            best = max((p for p in near if p["category"] not in (ROUGH, SMOOTH, BUILD) and p["covers"] >= SHARE and _same_time(core, p["dets"])), key=lambda p: p["covers"], default=None)
            if best:
                cat, core = best["category"], [d for d in best["dets"] if d["category"] == best["category"]] or core
    rest = [d for d in mine if d not in core] + [d for p in near for d in p["dets"]]
    agree = [d for d in rest if d["category"] in FITS.get(cat, ()) and _same_time(core, [d])]
    return {"category": cat, "core": core, "agree": agree, "area_ha": round(min(lead["area_ha"], sum(d["area"] for d in core)), 2)}


def confidence(lead: dict, story: dict[str, Any]) -> dict[str, Any]:
    """Level with its reasons. Two kinds of satellite count more than two methods on the same images."""
    core, seen = story["core"], story["core"] + story["agree"]
    methods = sorted({_method(d["detector"]) for d in seen}, key=["index", "cnn", "sar"].index)
    radar, optical = [d for d in seen if d["detector"] == "sar"], [d for d in seen if d["detector"] != "sar"]
    times, both = comparisons(core) or 1, _same_time(radar, optical)
    level = 2 if both and times > 1 else 1 if both or len(methods) > 1 or times > 1 else 0
    why, but = [], []
    if both:
        why.append("Radar and optical satellites show it on the same ground")
    elif radar and optical:
        why.append("Radar and optical satellites show it, but not in the same period")
    elif len(methods) > 1:
        why.append("Two methods show it, but both use the same optical images")
    else:
        but.append(f"Only one method shows it: {METHOD[methods[0]]}")
    if times > 1:
        why.append(f"Seen in {times} separate periods")
    else:
        but.append("Seen in one period only")
    roofs = [d for d in core if d["detector"] == "cnn" and d.get("delta") is not None]
    if roofs:
        score = sum(d["delta"] * d["area"] for d in roofs) / (sum(d["area"] for d in roofs) or 1)
        (why if score >= SCORE_HITS[0][0] else but).append(f"Building detector score {score:.2f}: in a test, {next(t for s, t in SCORE_HITS if max(score, 0) >= s)} marks with such a score were on a new building")
        if max(d["delta"] for d in roofs) < SCORE_HITS[0][0]:        # most marks with such scores were wrong, and radar alone cannot tell a house from a fence or a field
            level = min(level, 1)
    stays = lead.get("stays") if story["category"] in SEASONAL | {ROUGH, SMOOTH} else None
    season = stays == "yearly" or stays in (None, "unclear") and story["category"] in SEASONAL and all(_off_season(d) for d in core)
    if season:
        level = 0
        d = max(core, key=lambda x: x["area"])
        but.insert(0, "The same values were seen at this time of the year before, so this looks like the normal yearly cycle" if stays == "yearly" else f"The images are from different times of the year ({date.fromisoformat(d['before'][:10]):%B} and {date.fromisoformat(d['after'][:10]):%B}), so this may be the normal season")
    elif stays == "lasting":
        level = max(level, 1)
        why.append("Still there in the newest images, compared with the same season in the years before")
    elif stays == "returned":
        but.append("The newest images are back near the values of the same season before")
    if lead["open_water"]:
        level, why = 0, []
        but.insert(0, WATERY)
    if lead["review"] == "confirmed":
        level = 2
        why.insert(0, "A person checked it and confirmed it")
    elif lead["review"] == "needs_more_evidence":
        level = min(level, 1)
        but.insert(0, "A person looked at it and was not sure")
    return {"level": LEVELS[level], "for": why, "against": but, "methods": methods, "times": times, "seasonal": season and lead["review"] != "confirmed", "stays": stays}


def settle(limit: int = 5000) -> int:
    """Stores the level of evidence of every change that has none yet. Returns how many were judged."""
    done = 0
    with event_store._connect() as c:
        if not c.execute("SELECT EXISTS(SELECT 1 FROM gp_event_index WHERE level IS NULL)").fetchone()[0]:
            return 0
        while done < limit:
            c.begin_write()
            rows = [intelligence.row_out(r) for r in c.execute("SELECT * FROM gp_event_index WHERE level IS NULL ORDER BY id LIMIT 500")]
            partners, dets = _agreeing(c, rows) if rows else ({}, {})
            c.executemany("UPDATE gp_event_index SET level=? WHERE event_id=?", [(LEVELS.index(confidence(e, tell(e, partners[e["event_id"]], dets))["level"]), e["event_id"]) for e in rows])
            if rows:
                c.execute("UPDATE tm_meta SET value=CAST(value AS INTEGER)+1 WHERE key='events_version'")
            c.commit()
            done += len(rows)
            if len(rows) < 500:
                break
    return done


def _headline(cat: str, conf: dict) -> str:
    if cat == BUILD and WATERY in conf["against"]:
        return "Changed ground in a river bed or on a shore"
    if cat == BUILD:
        return "Likely new construction" if conf["level"] != "low" and "sar" in conf["methods"] else "Possible new construction"
    return HEADLINE.get(cat, PLAIN.get(cat, cat)) + ((", the normal yearly cycle" if conf.get("stays") == "yearly" else ", maybe the season") if conf["seasonal"] else ", and came back to the old state" if conf.get("stays") == "returned" else "")


def _next(lead: dict, conf: dict, recent: bool) -> str:
    if lead["review"] == "confirmed":
        return "Already confirmed. Watch the place to hear about further change."
    if conf["level"] == "low":
        return "Compare the pictures before you rely on this."
    if recent:
        return "It shows in the newest images. Check the pictures, then watch the place."
    return "Check the pictures, then mark it as a real change or not."


def where(lon: float, lat: float) -> str | None:
    """Direction and distance from the nearest named place, from the offline list of places."""
    p = gazetteer.reverse(lat, lon, 30)
    if not p:
        return None
    dx, dy = (lon - p["lon"]) * 111.32 * math.cos(math.radians(lat)), (lat - p["lat"]) * 110.57
    km = math.hypot(dx, dy)
    if km < 0.4:
        return p["name"]
    way = ("north", "north-east", "east", "south-east", "south", "south-west", "west", "north-west")[round(math.degrees(math.atan2(dx, dy)) / 45) % 8]
    return f"{km:.1f} km {way} of {p['name']}" if km < 10 else f"{km:.0f} km {way} of {p['name']}"


def _shown(conn, ids: list[str]) -> tuple[dict, float]:
    """Outline of all changes of a site and the ground they cover together, so that overlapping signals are not counted twice."""
    import shapely
    from shapely.geometry import mapping

    g = shapely.make_valid(shapely.from_geojson([r[0] for r in _in(conn, "SELECT geometry_geojson FROM tm_events WHERE event_id IN ({})", ids)]))
    u = shapely.union_all(g)
    lat = u.centroid.y
    ha = u.area * 111_320 * math.cos(math.radians(lat)) * 110_900 / 10_000
    return dict(mapping(shapely.simplify(u, 0.00011))), ha


def _card(lead: dict, partners: list[dict], dets: dict, latest: str | None) -> dict[str, Any]:
    story = tell(lead, partners, dets)
    conf, cat, core = confidence(lead, story), story["category"], story["core"]
    first, last = min(core, key=lambda d: d["after"]), max(d["after"] for d in core)
    recent = _recent(last, latest)
    also = sorted({PLAIN.get(c, c) for c in {d["category"] for d in dets.get(lead["event_id"], [])} | {p["category"] for p in partners} if c != cat and not (cat == BUILD and c in WORK)})
    return {"event_id": lead["event_id"], "headline": _headline(cat, conf), "category": cat, "family": FAMILY.get(cat, "other"), "meaning": MEANS.get(cat, ""), "confidence": conf, "also": also, "began_after": first["before"], "first": first["after"], "last": last,
            "still_changing": conf["times"] > 1 and recent, "recent": recent, "next": _next(lead, conf, recent), "lon": lead["lon"], "lat": lead["lat"], "area_ha": story["area_ha"], "place": lead.get("place"), "review": lead["review"]}


def _newest(conn, roi_ids: set) -> dict[str, str]:
    """Date of the newest image in which any change was found, for each analysed area."""
    return {r[0]: r[1] for r in _in(conn, "SELECT roi_id, MAX(last) FROM gp_event_index WHERE roi_id IN ({}) GROUP BY 1", [r for r in roi_ids if r])}


def _roi(conn, ids: list[str]) -> dict[str, str]:
    return {r[0]: r[1] for r in _in(conn, "SELECT event_id, roi_id FROM gp_event_index WHERE event_id IN ({})", ids)}


def group(events: list[dict]) -> list[list[dict]]:
    """The highest ranked change takes in what lies close to it, then the next one that is left. Sites cannot grow into chains."""
    import numpy as np

    if not events:
        return []
    lat = np.array([e["lat"] for e in events])
    y, r = lat * 110_900, np.sqrt(np.array([e["area_ha"] for e in events]) * 10_000 / np.pi)
    lon = np.array([e["lon"] for e in events])
    free, out = np.ones(len(events), bool), []
    # The tree gives the few changes that can be close enough, with a little room, and the exact rule below then decides. Testing all pairs took most of the time.
    from scipy.spatial import cKDTree

    k = 111_320 * math.cos(math.radians(float(np.abs(lat).max())))       # the smallest metres per degree of longitude in the set, so that no neighbour is missed
    tree = cKDTree(np.column_stack([lon * k, y]))
    near = tree.query_ball_point(np.column_stack([lon * k, y]), (REACH_M + np.minimum(r, 500.0)) * 1.001 + 1, return_sorted=True)
    for i, e in enumerate(events):
        if not free[i]:
            continue
        at = np.asarray(near[i])
        d = np.hypot((lon[at] - lon[i]) * 111_320 * math.cos(math.radians(e["lat"])), y[at] - y[i])
        take = at[free[at] & (d <= REACH_M + min(r[i], 500.0))]
        free[take] = False
        free[i] = False
        out.append([e, *(events[j] for j in take if j != i)])
    return out


def flags_of(conn, event_id: str | None = None) -> dict[str, dict]:
    """What people decided about changes beside the review: put aside, and who should look."""
    return {r["event_id"]: dict(r) for r in conn.execute("SELECT * FROM gp_event_flags" + (" WHERE event_id=?" if event_id else ""), (event_id,) if event_id else ())}


def _watched(conn) -> list[tuple]:
    import json

    from .geo import roi_bounds

    return [roi_bounds(json.loads(r[0])) for r in conn.execute("SELECT geometry_geojson FROM gp_monitors WHERE enabled=1")]


def ranked(**where_) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """The stored changes of a view or an area, and the sites that they form, most important first."""
    found = intelligence.find(sort="priority", limit=MAX_EVENTS, **where_)
    groups = group(found["events"])
    with event_store._connect() as c:
        w = intelligence.weights(c)
        leads = [g[0] for g in groups]
        partners, dets = _agreeing(c, leads)
        roi = _roi(c, [e["event_id"] for e in leads])
        newest = _newest(c, set(roi.values()))
        flags = flags_of(c)
        watched = _watched(c)
    sites = []
    for g in groups:
        e = g[0]
        s = _card(e, partners[e["event_id"]], dets, newest.get(roi.get(e["event_id"])))
        evidence = {"low": 0.0, "medium": 0.5, "high": 1.0}[s["confidence"]["level"]]
        p = intelligence.parts(s["area_ha"], s["confidence"]["times"], len(s["confidence"]["methods"]), evidence)
        s["score"] = intelligence.priority(p, w, review=e["review"], water=e["open_water"] or s["confidence"]["seasonal"])     # both look like change and often are none
        s["events"], s["_ids"] = len(g), [m["event_id"] for m in g]
        f = flags.get(e["event_id"], {})
        s["watched"], s["dismissed"], s["assigned_to"] = any(w <= s["lon"] <= ea and so <= s["lat"] <= n for w, so, ea, n in watched), bool(f.get("dismissed_at")), f.get("assigned_to")
        sites.append(s)
    return found, sorted(sites, key=lambda s: -s["score"])


def finish(best: list[dict]) -> list[dict]:
    """Adds what only the shown sites need: rank, outline, ground and the nearest named place."""
    out = []
    with event_store._connect() as c:
        for n, s in enumerate(best, 1):
            outline, ha = _shown(c, s["_ids"])
            out.append({k: v for k, v in s.items() if k != "_ids"} | {"outline": outline, "rank": n, "together_ha": round(ha, 2), "where": where(s["lon"], s["lat"])})
    return out


def top(*, limit: int = 10, surest: bool = False, **where_) -> dict[str, Any]:
    """The most important sites of a view or an area, best first, and what kinds of site there are in all. `surest`: the level of confidence counts before the importance."""
    from .overview import importance        # the map, the short answer and the report put the same places first

    found, sites = ranked(**where_)
    sites.sort(key=lambda s: -importance(s))
    if surest:
        sites.sort(key=lambda s: -LEVELS.index(s["confidence"]["level"]))
    kinds: dict[str, dict] = {}
    for s in sites:
        k = kinds.setdefault(s["category"], {"category": s["category"], "family": s["family"], "name": PLAIN.get(s["category"], s["category"]), "sites": 0})
        k["sites"] += 1
    levels = {lv: sum(s["confidence"]["level"] == lv for s in sites) for lv in LEVELS}
    return {"sites": finish(sites[:limit]), "total_sites": len(sites), "total_events": found["total"], "partial": found["total"] > len(found["events"]), "kinds": sorted(kinds.values(), key=lambda k: -k["sites"]), "levels": levels}


def of_event(event_id: str) -> dict[str, Any] | None:
    """The same card for one change, whichever way it was opened."""
    with event_store._connect() as c:
        r = c.execute("SELECT * FROM gp_event_index WHERE event_id=?", (event_id,)).fetchone()
        if not r:
            return None
        e = intelligence.row_out(r)
        partners, dets = _agreeing(c, [e])
        s = _card(e, partners[event_id], dets, _newest(c, {r["roi_id"]}).get(r["roi_id"]))
        f = flags_of(c, event_id).get(event_id, {})
        s |= {"watched": any(w <= e["lon"] <= ea and so <= e["lat"] <= n for w, so, ea, n in _watched(c)), "dismissed": bool(f.get("dismissed_at")), "assigned_to": f.get("assigned_to"), "flags": f or None}
    return s | {"where": where(e["lon"], e["lat"])}
