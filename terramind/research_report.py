"""Research reports: five kinds of analytical report on one area or one change, as one web page that also prints as an A4 document.

    area         what changed in a study area, where it gathers, how sure it is
    event        one change, with every picture, measurement and doubt
    temporal     which image pairs show what, and what lasted
    environment  vegetation and water, gains against losses
    urban        building signals, where they cluster, what the yearly land-cover maps say

Every number is counted from stored records, and every sentence outside the marked box "AI discussion" is made by the code below, so the
same records give the same report. Facts and their interpretation stand in separate blocks. What the data cannot say is said as well."""
from __future__ import annotations

from collections import Counter, defaultdict
from datetime import date, datetime, timezone
import html
import json
import math
import re
from typing import Any, Callable

from . import __version__, area_report, data_quality, event_store, evidence, imagery, insights, intelligence, overview, report_figures as F, sites
from .geo import area_km2, roi_bounds
from .grounding import CONTEXT, OBSERVATION, Evidence, check_claims, number

e = html.escape
_d, _n, _ha = area_report._d, area_report._n, area_report._ha
TITLES = {"area": "Study Area Intelligence Report", "event": "Change Event Investigation Report", "temporal": "Temporal Change Analysis Report", "environment": "Environmental Change Report", "urban": "Urban Development Report"}
FAMILIES = {"environment": ["vegetation", "water"], "urban": ["building", "radar"]}
NAME = {"building": "Construction", "vegetation": "Vegetation", "water": "Water", "radar": "Radar surface", "other": "Other"}
METHOD = {"index": "Spectral index", "cnn": "Building network", "sar": "Radar"}
BUCKET = {"high": "strong evidence", "medium": "some evidence", "low": "weak evidence", "passing": "season, temporary or water's edge"}
INDEX = {"ndvi": "NDVI for green plants (Tucker 1979)", "mndwi": "MNDWI for open water (Xu 2006)", "ndbi": "NDBI for built-up or bare ground (Zha and others 2003)"}
DATE = re.compile(r"\b20\d\d-\d\d-\d\d\b")
GRID = 5                    # cells along the longer side of the study area
# most patches that a scan keeps for each image pair, method and part of about 38 km² (workflow.py, sar_analysis.py)
CAPS = "40 for a spectral index, 80 for radar and 8 per km² for the building network"


# ------------------------------------------------------------------------------------------------------------ facts

def _shapes(ids: list[str]) -> dict[str, Any]:
    import shapely

    with event_store._connect() as c:
        rows = list(sites._in(c, "SELECT event_id, geometry_geojson FROM tm_events WHERE event_id IN ({})", ids))
    return {r[0]: shapely.make_valid(shapely.from_geojson(r[1])) for r in rows if r[1]}


def _ground(shapes: list[Any], lat: float) -> float:
    """Hectares that the outlines cover together. Ground under two outlines counts once."""
    import shapely

    return 0.0 if not shapes else float(shapely.union_all(shapes).area * 111_320 * math.cos(math.radians(lat)) * 110_900 / 10_000)


def bucket(s: dict) -> str:
    return "passing" if overview._passing(s) else s["confidence"]["level"]


def rank_parts(s: dict) -> dict[str, float]:
    """The factors that `overview.importance` multiplies, so that a reader can work out the order of the places again."""
    size = min(1.0, max(0.0, math.log10(max(s["area_ha"], 0.01) / 0.02) / 2.7))
    kind, sure, area = overview.MATTERS.get(s["category"], 0.3), overview.SURE[s["confidence"]["level"]], 0.55 + 0.45 * size
    total = overview.importance(s)
    return {"kind": kind, "evidence": sure, "size": round(area, 2), "other": round(total / (kind * sure * area), 2), "total": round(total, 2)}


def _season_gap(a: str, b: str) -> int:
    x, y = (date.fromisoformat(v[:10]).timetuple().tm_yday for v in (a, b))
    return min(abs(x - y), 365 - abs(x - y))


def _intervals(ids: list[str], start: str | None, end: str | None) -> list[dict[str, Any]]:
    """One row for each pair of images in which a method found something."""
    rows: dict[tuple, dict[str, Any]] = {}
    with event_store._connect() as c:
        for r in sites._in(c, "SELECT event_id, detector, category, before, after, area FROM gp_detections WHERE event_id IN ({})", ids):
            if (start and r["after"] < start) or (end and r["after"] > end):
                continue
            m = sites._method(r["detector"])
            q = rows.setdefault((r["before"][:10], r["after"][:10], m), {"before": r["before"][:10], "after": r["after"][:10], "method": m, "patches": 0, "ha": 0.0, "by": {}})
            q["patches"] += 1
            q["ha"] += r["area"]
            b = q["by"].setdefault(r["category"], [0, 0.0])
            b[0] += 1
            b[1] += r["area"]
    out = sorted(rows.values(), key=lambda q: (q["after"], q["before"], q["method"]))
    for q in out:
        q["days"] = (date.fromisoformat(q["after"]) - date.fromisoformat(q["before"])).days
        q["season_gap"] = _season_gap(q["before"], q["after"])
    return out


def _cells(geometry: dict, places: list[dict]) -> dict[str, Any]:
    """How the supported places spread over equal cells of the study area."""
    from shapely.geometry import box, shape

    w, s, ea, n = roi_bounds(geometry)
    wide, high = (ea - w) * math.cos(math.radians((s + n) / 2)), n - s
    k = max(wide, high) / GRID
    nx, ny = max(1, round(wide / k)), max(1, round(high / k))
    g, out = shape(geometry), []
    for iy in range(ny):
        for ix in range(nx):
            b = (w + (ea - w) * ix / nx, s + (n - s) * iy / ny, w + (ea - w) * (ix + 1) / nx, s + (n - s) * (iy + 1) / ny)
            if g.intersects(box(*b)):
                inside = [p for p in places if b[0] <= p["lon"] < b[2] and b[1] <= p["lat"] < b[3]]
                out.append({"bbox": b, "n": len(inside), "ha": sum(p["area_ha"] for p in inside)})
    total = sum(c["n"] for c in out)
    best = sorted(out, key=lambda c: -c["n"])
    half, got = 0, 0
    for c in best:
        if got * 2 >= total:
            break
        got, half = got + c["n"], half + 1
    top = best[0] if best and best[0]["n"] else None
    return {"cells": out, "total": total, "half": half, "top": top and top | {"where": sites.where((top["bbox"][0] + top["bbox"][2]) / 2, (top["bbox"][1] + top["bbox"][3]) / 2)},
            "cell_km": round(k * 110.9, 1)}


def collect(kind: str, name: str, geometry: dict, start: str | None = None, end: str | None = None, families: list[str] | None = None, *, event_id: str | None = None, top: int = 6,
            prediction: Callable[[str], dict | None] = lambda i: None, landcover: bool = True) -> dict[str, Any]:
    if kind not in TITLES:
        raise ValueError(f"unknown kind of report: {kind}")
    families = families or FAMILIES.get(kind)
    d: dict[str, Any] = {"kind": kind, "title": TITLES[kind], "name": name, "geometry": geometry, "area_km2": round(area_km2(geometry), 2), "start": start, "end": end, "families": families,
                         "made_at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "version": __version__, "coverage": intelligence.coverage(geometry)}
    d["landcover"], d["landcover_problem"] = [], None
    if landcover and (kind in ("environment", "urban", "area") or event_id):
        try:
            d["landcover"] = evidence.landcover_years(geometry if kind != "event" else event_store.get_change_event(event_id)["geometry"])
        except Exception:  # noqa: BLE001      # an outside archive: the report goes on and says so
            d["landcover_problem"] = "The yearly land-cover maps could not be read when this report was made."
    if kind == "event":
        d |= _event_facts(event_id)
        d["quality"] = data_quality.of(event_store.get_change_event(event_id)["geometry"], [event_id], [*(d["coverage"]["detectors"] or []), *(x["method"] for x in d["detections"])])
        d["next_steps"] = data_quality.next_steps(d)
        return d
    found, places = sites.ranked(geometry=geometry, families=families, start=start, end=end)
    places.sort(key=lambda s: -overview.importance(s))
    lat = sum(roi_bounds(geometry)[1::2]) / 2
    shapes = _shapes([s["_ids"][0] for s in places])
    groups: dict[str, list[dict]] = defaultdict(list)
    for s in places:
        s["bucket"], s["family_name"] = bucket(s), NAME[s["family"]]
        groups[s["bucket"]].append(s)
    supported = groups["high"] + groups["medium"]
    d["events_found"], d["events_read"] = found["total"], len(found["events"])
    d["first"], d["last"], d["repeated"] = found["first"], found["last"], found["repeated"]
    d["places"] = len(places)
    d["buckets"] = {b: len(groups[b]) for b in BUCKET}
    d["ground_ha"] = {b: round(_ground([shapes[i] for s in groups[b] for i in s["_ids"][:1] if i in shapes], lat), 1) for b in BUCKET} | {
        "supported": round(_ground([shapes[i] for s in supported for i in s["_ids"][:1] if i in shapes], lat), 1)}
    fams = [f for f in NAME if any(s["family"] == f for s in places)]
    d["by_family"] = [{"family": f, "name": NAME[f], "places": sum(s["family"] == f for s in places), **{b: sum(s["family"] == f for s in groups[b]) for b in BUCKET},
                       "supported_ha": round(sum(s["area_ha"] for s in supported if s["family"] == f), 1)} for f in fams]
    d["by_category"] = [{"category": c, "family": intelligence.FAMILY.get(c, "other"), "name": intelligence.PLAIN.get(c, c), "places": n, "supported": sum(s["category"] == c for s in supported),
                         "supported_ha": round(sum(s["area_ha"] for s in supported if s["category"] == c), 1)} for c, n in Counter(s["category"] for s in places).most_common()]
    d["times"] = {str(k): sum(min(4, s["confidence"]["times"]) == k for s in places) for k in (1, 2, 3, 4)}
    d["stays"] = dict(Counter(s["confidence"].get("stays") or "not checked" for s in places))
    d["methods"] = {"radar_and_optical": sum(any(t.startswith("Radar and optical satellites show it on") for t in s["confidence"]["for"]) for s in places),
                    "one": sum(len(s["confidence"]["methods"]) == 1 for s in places), "several": sum(len(s["confidence"]["methods"]) > 1 for s in places)}
    d["still_changing"] = sum(bool(s["still_changing"]) for s in supported)
    d["reviewed"] = dict(Counter(s["review"] for s in places))
    # all detections of the chosen kinds, also those that belong to a change of another kind
    d["years"] = intelligence.timeline(geometry=geometry, start=start, end=end)
    for y in d["years"]:
        y["by_category"] = {c: v for c, v in y["by_category"].items() if not families or intelligence.FAMILY.get(c, "other") in families}
    d["intervals"] = _intervals([x["event_id"] for x in found["events"]], start, end)
    d["concentration"] = _cells(geometry, supported)
    d["clusters"] = [{"places": len(g), "ha": round(sum(s["area_ha"] for s in g), 1), "where": sites.where(sum(s["lon"] for s in g) / len(g), sum(s["lat"] for s in g) / len(g))}
                     for g in overview._clusters([s for s in supported if s["category"] == sites.BUILD])[:5]]
    lead = [s for s in places if s["bucket"] != "passing"][:top] or places[:top]
    shown = sites.finish([dict(s) for s in lead])
    d["important"] = [s | {"parts": rank_parts(s), "pictures": None} for s in shown]
    d["check_first"] = [{k: s[k] for k in ("event_id", "headline", "area_ha", "lon", "lat", "family")} | {"why": (s["confidence"]["against"] or ["Nobody has checked it yet"])[0], "where": sites.where(s["lon"], s["lat"])}
                        for s in sorted((s for s in places if s["bucket"] in ("low", "medium") and s["review"] != "confirmed"), key=lambda s: -s["area_ha"])[:8]]
    d["table"] = [{k: s[k] for k in ("event_id", "headline", "area_ha", "lon", "lat", "first", "last", "bucket", "review")} | {"methods": s["confidence"]["methods"], "times": s["confidence"]["times"]} for s in [*supported, *groups["low"]][:60]]
    d["_outlines"] = [(json.loads(json.dumps(shapes[i].simplify(0.0001).__geo_interface__)), s["family"]) for s in supported for i in s["_ids"][:1] if i in shapes]
    d["prediction"] = None
    if kind in ("area", "urban"):
        for j in area_report.predictions_for(geometry):
            r = prediction(j["job_id"])
            if r and r.get("status") == "ok" and r.get("horizons"):
                d["prediction"] = {"job_id": j["job_id"], "history": r["history"], "horizons": r["horizons"]}
                break
    d["confirm_first"] = [{k: s[k] for k in ("event_id", "area_ha", "lon", "lat")} for s in sorted((s for s in groups["high"] if s["review"] != "confirmed"), key=lambda s: -s["area_ha"])[:3]]
    d["quality"] = data_quality.of(geometry, [x["event_id"] for x in found["events"]], d["coverage"]["detectors"])
    d["next_steps"] = data_quality.next_steps(d)
    d["facts"] = facts(d)
    return d


def _event_facts(event_id: str | None) -> dict[str, Any]:
    ev = event_store.get_change_event(event_id) if event_id else None
    told = insights.of_event(event_id) if ev else None
    if not told:
        raise ValueError("This change does not exist.")
    dets = sorted(({"id": x["detection_id"], "before": x["before"]["date"], "after": x["after"]["date"], "images": [x["before"]["item_id"], x["after"]["item_id"]], "method": sites._method(x["index"] if x["index"] in ("cnn", "sar") else "ndvi"), "measure": x["index"],
                    "name": intelligence.PLAIN.get(x["change_category"], x["change_category"]), "area_ha": x["area_ha"], "value": x["mean_delta"], "threshold": x.get("threshold"), "flags": [t for f in x.get("uncertainty_flags") or [] if (t := insights._flag(f))]} for x in ev["detection_records"]),
                  key=lambda x: (x["after"], x["before"]))
    out = {"event_id": event_id, "told": told, "detections": dets, "series": ev.get("observation_series") or {}, "persistence": ev.get("persistence"), "growth": ev.get("growth"), "forecast": ev.get("forecast"), "onset": ev.get("onset_window"),
           "related": [x for x in intelligence.describe(event_id).get("related", [])][:10], "history": [h for h in ev.get("history") or [] if h.get("action") in ("REVIEW", "NOTE", "MERGE", "SPLIT")][-8:],
           "first": ev["first_observed_at"][:10], "last": ev["last_observed_at"][:10], "measured_ha": ev["affected_area_ha"], "centre": ev["centroid"]["coordinates"]}
    c, f = told["confidence"], []
    f.append(f"{told['headline']}: {told['where'] or 'in the analysed area'}. The stored outline of all its signals covers {_ha(ev['affected_area_ha'])}, and the leading signal {_ha(told['area_ha'])} of it.")
    if out["onset"]:
        f.append(f"It was first detected between the images of {_d(out['onset']['after'])} and {_d(out['onset']['before'])}, so it most likely began between these two dates.")
    f.append(f"{len(dets)} detections support it, by {len(c['methods'])} method{'s' if len(c['methods']) != 1 else ''} ({', '.join(METHOD[m].lower() for m in c['methods'])}), in {c['times']} separate period{'s' if c['times'] != 1 else ''}.")
    f.append(f"The evidence is graded as {overview.SURE_TEXT[c['level']].split(',')[0].lower()}. The grade counts evidence and is not a probability.")
    f.append({"confirmed": "A person has checked the change and confirmed it.", "rejected": "A person has checked the change and rejected it.", "needs_more_evidence": "A person has looked at the change and was not sure."}.get(told["review"], "Nobody has checked the change yet, so it is not verified."))
    return out | {"facts": f}


def _s(n: int, one: str, many: str | None = None) -> str:
    return f"{_n(n)} {one if n == 1 else many or one + 's'}"


def _sum_years(d: dict, category: str) -> dict[int, float]:
    return {y["year"]: y["by_category"].get(category, {}).get("area_ha", 0.0) for y in d["years"]}


def facts(d: dict[str, Any]) -> list[str]:
    """The main results as sentences. The executive summary shows them, and the AI discussion may only use them."""
    c, k, out = d["coverage"], d["kind"], []
    if not c["runs"]:
        return ["This area has not been analysed yet, so this report cannot say anything about change here."]
    if c["share"] < 0.98:
        out.append(f"Only {100 * c['share']:.0f} % of the study area has been analysed. The rest is unknown, not unchanged.")
    if not d["places"]:
        return out + ["No change of the chosen kinds was found in the analysed images of this period. Changes below about 0.06 ha are not listed."]
    b, g = d["buckets"], d["ground_ha"]
    sup = b["high"] + b["medium"]
    out.append(f"The analysis of images from {_d(c['first'])} to {_d(c['last'])} found {_s(d['events_found'], 'change')}, which form {_s(d['places'], 'place')}.")
    out.append(f"{_s(sup, 'place')} ({100 * sup / d['places']:.0f} %) have strong or some evidence: {b['high']} strong, {b['medium']} some. The outlines of their main changes cover {_ha(g['supported'])}, {100 * g['supported'] / (d['area_km2'] * 100):.1f} % of the study area.")
    out.append(f"{_s(b['low'], 'place')} have weak evidence, and {_s(b['passing'], 'place')} look like the season, went back to the old state, or lie on water or a shore.")
    main = max(d["by_family"], key=lambda r: r["high"] + r["medium"])
    if main["high"] + main["medium"]:
        out.append(f"The largest supported group is {main['name'].lower()}: {_s(main['high'] + main['medium'], 'place')} on {_ha(main['supported_ha'])}.")
    q = d["concentration"]
    if q["top"] and c["share"] >= overview.MIN_SHARE and q["total"] >= 5:
        out.append(f"Half of the supported places lie in {q['half']} of {len(q['cells'])} equal cells. The fullest cell holds {q['top']['n']} of {q['total']}" + (f", around {q['top']['where']}" if q["top"]["where"] else "") + ".")
    m = d["methods"]
    out.append(f"Radar and optical satellites agree on {_s(m['radar_and_optical'], 'place')}. Only one method shows {_s(m['one'], 'place')}.")
    lasting = sum(d["times"][x] for x in ("2", "3", "4"))
    out.append(f"{_s(lasting, 'place')} {'was' if lasting == 1 else 'were'} seen in more than one period, and {_s(d['still_changing'], 'supported place')} still changed in the newest images.")
    if d["repeated"]:
        out.append(f"{_s(d['repeated'], 'change')} came back after a quiet period on the same ground.")
    if k in ("environment", "area"):
        up, down = (next((r for r in d["by_category"] if r["category"] == x), None) for x in (sites.GREEN_UP, sites.GREEN_DOWN))
        if up or down:
            out.append(f"Supported vegetation loss covers {_ha(down['supported_ha'] if down else 0)}, supported vegetation gain {_ha(up['supported_ha'] if up else 0)}.")
    if k in ("urban", "area"):
        r = next((r for r in d["by_category"] if r["category"] == sites.BUILD), None)
        if r:
            out.append(f"{_s(r['supported'], 'place')} with supported signs of new building cover {_ha(r['supported_ha'])}; {_s(len(d['clusters']), 'group')} of three or more such places lie within {overview.NEIGHBOURS_M:.0f} m of each other.")
    if d["landcover"] and len(d["landcover"]) > 1:
        a, z = d["landcover"][0], d["landcover"][-1]
        want = {"environment": ("trees", "crops", "water", "rangeland"), "urban": ("built-up", "crops")}.get(k, ("built-up", "crops", "trees"))
        moved = [f"{cls.lower()} from {a['classes'].get(cls, 0):.1f} % to {z['classes'].get(cls, 0):.1f} %" for cls in a["classes"] | z["classes"] if cls.lower() in want]
        if moved:
            out.append(f"Yearly land-cover maps, which are themselves made by a model, went between {a['year']} and {z['year']} as follows: {', '.join(moved)} of the study area.")
    n = d["reviewed"].get("confirmed", 0)
    out.append(f"{'No place has' if not n else _s(n, 'place') + (' has' if n == 1 else ' have')} been confirmed by a person, so the results are candidates for checking and not verified facts." if n < d["places"] else "People have confirmed every place.")
    return out


# ------------------------------------------------------------------------------------------------------------ AI discussion

SYSTEM = """You write the discussion of a scientific report on land change seen by satellites. You get numbered results.
Write 3 to 6 short statements in simple, formal English. Each statement connects results or says what they may mean and what they cannot show.
Use only the numbered results. Every statement names the results it uses. Never add a number, place, date, cause, accuracy or test that is not in them.
Causes are not known. Write may, could or is consistent with. Do not repeat a result word for word. Say what a person should check first."""
SCHEMA = {"type": "object", "properties": {"claims": {"type": "array", "minItems": 1, "maxItems": 6, "items": {"type": "object", "properties": {
    "text": {"type": "string", "maxLength": 320}, "kind": {"type": "string", "enum": ["observation", "interpretation"]}, "evidence": {"type": "array", "items": {"type": "string"}, "minItems": 1, "maxItems": 5}},
    "required": ["text", "kind", "evidence"], "additionalProperties": False}}}, "required": ["claims"], "additionalProperties": False}


def discuss(d: dict[str, Any]) -> dict[str, Any] | None:
    """A few sentences by the language model about the counted results. Each one is checked against them, and what does not fit is left out. None when no model answers."""
    from . import llm

    said = list(d["facts"]) + [f"{p['headline']} at place {p['rank']}, {_ha(p['area_ha'])}, {p['where'] or ''}: {'. '.join(p['confidence']['for'] + p['confidence']['against'])}." for p in d.get("important", [])[:4]]
    if d["kind"] == "event":
        said += d["told"]["confidence"]["for"] + d["told"]["confidence"]["against"] + [f"Another explanation is {x['text'].lower()}: {x['because']}." for x in d["told"]["could_also_be"]]
    items = number([Evidence(OBSERVATION if i else CONTEXT, t, "This report") for i, t in enumerate(said, 1)])
    try:
        got, info = llm.chat_json(SYSTEM, f"{d['title']}: {d['name']}\n\n" + "\n".join(f"{i.id}: {i.text}" for i in items), SCHEMA, max_tokens=900)
    except Exception:  # noqa: BLE001      # no model, no answer or a full day limit: the report is complete without it
        return None
    ok = check_claims(got.get("claims") or [], items)
    kept = ok["observations"] + ok["interpretations"]
    return {"claims": [c["text"] for c in kept], "left_out": len(ok["rejected"]), "model": info.get("model"), "where": info.get("provider")} if kept else None


# ------------------------------------------------------------------------------------------------------------ page

CSS = """@page{size:A4;margin:22mm 18mm 20mm;@top-left{content:string(doc);font:8pt Inter,"DejaVu Sans",sans-serif;color:#5b6674}@top-right{content:string(chapter);font:8pt Inter,"DejaVu Sans",sans-serif;color:#5b6674}
@bottom-left{content:"GeoPulse. Results are candidates for checking, not verified facts.";font:8pt Inter,"DejaVu Sans",sans-serif;color:#5b6674}@bottom-right{content:counter(page) " / " counter(pages);font:8pt Inter,"DejaVu Sans",sans-serif;color:#5b6674}}
@page:first{margin:0;@top-left{content:none}@top-right{content:none}@bottom-left{content:none}@bottom-right{content:none}}
*{box-sizing:border-box}body{font:15px/1.6 Inter,"Segoe UI","DejaVu Sans",sans-serif;color:#16212e;max-width:860px;margin:0 auto;padding:0 24px 60px;background:#fff}
h1,h2,h3{line-height:1.25;letter-spacing:-.01em}h2{font-size:23px;margin:48px 0 12px;padding-bottom:7px;border-bottom:2px solid #0e6178;string-set:chapter content()}h3{font-size:17px;margin:28px 0 8px}h4{font-size:15px;margin:18px 0 4px}
h2,h3,h4{break-after:avoid}p{margin:0 0 11px}ul,ol{margin:0 0 12px;padding-left:22px}li{margin-bottom:5px}a{color:#0e6178}
.cover{padding:72px 0 30px;border-bottom:1px solid #d5dbe1}.cover .mark{font-weight:700;font-size:17px;color:#0e6178}.cover h1{font-size:38px;margin:70px 0 10px}.cover .what{font-size:21px;color:#3c4857;margin:0 0 34px}.cover h1{string-set:doc content()}
.cover dl{display:grid;grid-template-columns:150px 1fr;gap:5px 14px;margin:0;font-size:14.5px}.cover dt{color:#5b6674}.cover dd{margin:0}
.toc{list-style:none;padding:0;columns:1}.toc li{margin:0 0 4px}.toc a{text-decoration:none;color:#16212e}
.sum{background:#eef5f7;border-radius:8px;padding:16px 20px}.sum p:last-child,.sum ul:last-child{margin-bottom:0}
.read{border-left:3px solid #a35f00;padding:2px 0 2px 16px;margin:14px 0}.read>b:first-child,.ai>b:first-child{display:block;font-size:12.5px;letter-spacing:.03em;color:#7a4700;margin-bottom:3px}
.ai{border:1px solid #c6ced6;border-radius:8px;padding:12px 18px;margin:16px 0;break-inside:avoid}.ai>b:first-child{color:#0e6178}
figure{margin:18px 0 22px;break-inside:avoid}figcaption,.cap{font-size:13px;line-height:1.5;color:#3c4857;margin-top:8px}figcaption b,.cap b{color:#16212e}
svg{width:100%;height:auto;display:block}.pair{display:grid;grid-template-columns:1fr 1fr;gap:12px}.pair p{margin:0 0 4px;font-size:13px;font-weight:600}.narrow{max-width:640px;margin-inline:auto}
table{border-collapse:collapse;width:100%;font-size:13px;line-height:1.45;margin:0 0 6px}th,td{text-align:left;padding:6px 10px 6px 0;border-bottom:1px solid #e1e6eb;vertical-align:top}thead{display:table-header-group}tr{break-inside:avoid}
th{font-weight:600;border-bottom:1.5px solid #7c8794}.r{text-align:right;white-space:nowrap}.nb{white-space:nowrap}.whole,.read{break-inside:avoid}.tab{margin:16px 0 22px;overflow-x:auto}.cap{margin:0 0 7px}
.key{display:flex;flex-wrap:wrap;gap:4px 16px;font-size:13px;color:#3c4857;margin:8px 0 0}.key i{display:inline-block;width:11px;height:11px;border-radius:2px;margin-right:6px}
.ev{margin:0 0 30px;break-inside:avoid}.meta{font-size:13.5px;color:#3c4857}.none{background:#eef0f2;padding:60px 14px;text-align:center;font-size:13px;border-radius:4px}.ref li{margin-bottom:8px}.code{font-size:12px;overflow-wrap:anywhere}
@media print{body{padding:0;font-size:9.8pt;line-height:1.5;max-width:none}h2{font-size:16pt;margin:22pt 0 10pt}h3{font-size:12pt}h4{font-size:10.5pt}
.cover{height:297mm;padding:34mm 24mm 24mm;border:0;border-left:9mm solid #0e6178;break-after:page}.cover h1{font-size:27pt;margin:52mm 0 4mm}.cover .what{font-size:15pt;margin-bottom:22mm}.cover dl{font-size:10pt;grid-template-columns:38mm 1fr}
.toc a::after{content:leader(".") target-counter(attr(href),page)}table,.key,.meta{font-size:8.6pt}figcaption,.cap,.pair p{font-size:8.6pt}.narrow{max-width:128mm}.narrow.two{max-width:97mm}.two .stack p{margin:0 0 2px;font-weight:600}.two .stack>div+div{margin-top:3mm}.ev{margin-bottom:7mm}.ev figure{margin:5px 0}.ev .pair{max-width:148mm;margin-inline:auto}.code{font-size:7.6pt}a{color:inherit;text-decoration:none}}"""

REFERENCES = {
    "s2": "European Space Agency. Copernicus Sentinel-2 Level-2A surface reflectance, 10 m and 20 m bands. Read from the Registry of Open Data on AWS as cloud-optimised GeoTIFF.",
    "s1": "European Space Agency. Copernicus Sentinel-1 Ground Range Detected, VV and VH polarisation. Read from the Registry of Open Data on AWS.",
    "singh": "Singh, A. (1989). Digital change detection techniques using remotely-sensed data. International Journal of Remote Sensing, 10(6), 989–1003.",
    "tucker": "Tucker, C. J. (1979). Red and photographic infrared linear combinations for monitoring vegetation. Remote Sensing of Environment, 8(2), 127–150.",
    "xu": "Xu, H. (2006). Modification of normalised difference water index (NDWI) to enhance open water features in remotely sensed imagery. International Journal of Remote Sensing, 27(14), 3025–3033.",
    "zha": "Zha, Y., Gao, J., and Ni, S. (2003). Use of normalized difference built-up index in automatically mapping urban areas from TM imagery. International Journal of Remote Sensing, 24(3), 583–594.",
    "karra": "Karra, K., Kontgis, C., Statman-Weil, Z., Mazzariello, J. C., Mathis, M., and Brumby, S. P. (2021). Global land use/land cover with Sentinel-2 and deep learning. IEEE International Geoscience and Remote Sensing Symposium (IGARSS), 4704–4707.",
    "gp": "GeoPulse. Detection tests and their results, folders experiments/detection_1_3 and experiments/accuracy_1_4 of the source code.",
}
IMAGE_CREDIT = "Contains modified Copernicus Sentinel data, processed by ESA"


class Page:
    """Collects the chapters and numbers chapters, figures and tables in the order in which they appear."""

    def __init__(self) -> None:
        self.parts: list[str] = []
        self.chapters: list[tuple[str, str]] = []
        self.figures = self.tables = self.sub = 0

    def h2(self, text: str, run_on: bool = False) -> None:
        self.sub = 0
        n = len(self.chapters) + 1
        self.chapters.append((f"c{n}", f"{n}. {text}"))
        self.parts.append(f'<h2 id="c{n}"{" class=run" if run_on else ""}>{n}. {e(text)}</h2>')

    def h3(self, text: str) -> None:
        self.sub += 1
        self.parts.append(f"<h3>{len(self.chapters)}.{self.sub} {e(text)}</h3>")

    def p(self, *texts: str) -> None:
        self.parts += [f"<p>{e(t)}</p>" for t in texts if t]

    def ul(self, items: list[str]) -> None:
        if items:
            self.parts.append("<ul>" + "".join(f"<li>{e(i)}</li>" for i in items) + "</ul>")

    def read(self, *texts: str) -> None:
        said = [t for t in texts if t]
        if said:
            self.parts.append('<div class="read"><b>Interpretation, not a measurement</b>' + "".join(f"<p>{e(t)}</p>" for t in said) + "</div>")

    def figure(self, body: str, caption: str, css: str = "") -> int:
        self.figures += 1
        self.parts.append(f'<figure id="f{self.figures}"{f' class="{css}"' if css else ''}>{body}<figcaption><b>Figure {self.figures}.</b> {e(caption)}</figcaption></figure>')
        return self.figures

    def table(self, caption: str, head: list[str], rows: list[list[Any]], right: tuple[int, ...] = ()) -> None:
        self.tables += 1
        cls = lambda i, v="": ' class="r"' if i in right else ' class="nb"' if str(v).startswith("TM-") else ""
        self.parts.append(f'<div class="tab{" whole" if len(rows) <= 6 else ""}"><p class="cap"><b>Table {self.tables}.</b> {e(caption)}</p><table><thead><tr>' + "".join(f"<th{cls(i)}>{e(h)}</th>" for i, h in enumerate(head)) + "</tr></thead><tbody>"
                          + "".join("<tr>" + "".join(f"<td{cls(i, v)}>{e(str(v))}</td>" for i, v in enumerate(r)) + "</tr>" for r in rows) + "</tbody></table></div>")


def _key(families: list[str]) -> str:
    return '<p class="key">' + "".join(f'<span><i style="background:{F.COLOUR[f]}"></i>{NAME[f]}</span>' for f in families) + "</p>"


def _picture(frame: dict, items: list[str], sensor: str = "optical"):
    try:
        return imagery.draw(items, frame, sensor)
    except (imagery.NoPicture, OSError, RuntimeError, KeyError):
        return None


def _pair_figure(P: Page, event_id: str, title: str, colour: str, *, wide: bool = False, sensor: str = "optical") -> bool:
    """Earlier and later picture of one change on the same ground, with its outline, scale, north and coordinates."""
    try:
        im = imagery.for_event(event_id, sensor)
    except (imagery.NoPicture, OSError, RuntimeError, KeyError):
        im = {"images": []}
    two = [im["images"][0], im["images"][-1]] if len(im["images"]) > 1 else []
    got = [(o, _picture(im["frame"], o["items"], sensor)) for o in two]
    if not two or not all(p for _, p in got):
        P.p(f"No pair of {'radar' if sensor == 'radar' else 'satellite'} pictures could be read for this change when the report was made.")
        return False
    fr = im["frame"]
    maps = [f'<div><p>{w}, {_d(o["date"])}</p>' + F.map_figure(fr, p, outlines=[(im["geometry"], colour)], label=f"{title}, {_d(o['date'])}", width=900 if wide else 560, line=2.2) + "</div>" for (o, p), w in zip(got, ("Before", "After"))]
    source = "Sentinel-1 radar backscatter. Bright ground returns a strong echo" if sensor == "radar" else "Sentinel-2 true colour"
    clouds = "" if sensor == "radar" else " " + ", ".join(f"{_d(o['date'])}: {o['cloud_pct']:.0f} % cloud in the scene" for o in two if o.get("cloud_pct") is not None) + "."
    P.figure(f'<div class="{"stack" if wide else "pair"}">' + "".join(maps) + "</div>", f"{title}. {source}, pixels of {fr['native_m']:.0f} m, {fr['side_km']:g} km wide. The line is the stored outline of the change.{clouds} {im['note'] or ''} {IMAGE_CREDIT}.", "narrow two" if wide else "")
    return True


def _overview_maps(P: Page, d: dict[str, Any], say) -> None:
    """The study area with its places, and the supported places per cell."""
    bbox = roi_bounds(d["geometry"])
    try:
        fr = imagery.frame(bbox, pad=1.18)
    except imagery.NoPicture as exc:
        P.p(f"No overview map: {exc}")
        return
    say("Reading the newest picture of the whole area", 0.2)
    try:
        now = imagery.near(fr, min(d["end"] or d["coverage"]["last"] or date.today().isoformat(), date.today().isoformat()))
        pic = _picture(fr, now["items"])
    except (imagery.NoPicture, OSError, RuntimeError):
        now, pic = None, None
    back = f"Background: Sentinel-2 true colour of {_d(now['date'])}, one pixel is 10 m on the ground" if pic else "No clear satellite picture was available as background"
    if d["important"] or d["_outlines"]:
        pins = [{"lon": p["lon"], "lat": p["lat"], "text": str(p["rank"]), "colour": F.COLOUR[p["family"]]} for p in d["important"]]
        fams = [f for f in NAME if any(x[1] == f for x in d["_outlines"])]
        P.figure(F.map_figure(fr, pic, area=d["geometry"], outlines=[(g, F.COLOUR[f]) for g, f in d["_outlines"]], pins=pins, label="Map of the supported changes", fade=0.12) + _key(fams),
                 f"Places with strong or some evidence in the study area. Numbers mark the places described under “The most significant places”. The dashed line is the edge of the study area. {back}. {IMAGE_CREDIT}.")
    return fr, pic, back


def _concentration(P: Page, d: dict[str, Any], base) -> None:
    q = d["concentration"]
    P.h3("Where the changes gather")
    if q["total"] < 5:
        P.p("There are fewer than five places with strong or some evidence, which is too few to speak of a spatial pattern.")
        return
    if d["coverage"]["share"] < overview.MIN_SHARE:
        P.p("Too little of the area has been analysed to say where the changes gather.")
        return
    P.p(f"The study area was divided into {len(q['cells'])} equal cells of about {q['cell_km']} km. Half of the {q['total']} supported places lie in {q['half']} of them, and the fullest cell holds {q['top']['n']}" + (f", around {q['top']['where']}" if q["top"]["where"] else "") + ".")
    if base:
        fr, pic, back = base
        top = max(c["n"] for c in q["cells"]) or 1
        shade = ("#e3eef1", "#a3cbd8", "#3f8ba3", "#0a4c5f")
        cells = []
        for c in q["cells"]:
            i = 0 if not c["n"] else 1 + min(2, int(3 * (c["n"] - 1) / top))
            cells.append({"bbox": c["bbox"], "fill": shade[i], "text": str(c["n"]), "ink": "#ffffff" if i > 1 else F.INK})
        P.figure(F.map_figure(fr, pic, area=d["geometry"], cells=cells, label="Supported places per cell"), f"Number of places with strong or some evidence in each cell. Darker means more. {back}. {IMAGE_CREDIT}.", "narrow")
    even = q["total"] / len(q["cells"])
    P.read(f"Evenly spread places would give about {even:.1f} per cell. The fullest cell holds {q['top']['n'] / even:.1f} times as many. Cells were counted only, without a statistical test, and building land, fields and water are not spread evenly to begin with.")


def _kinds(P: Page, d: dict[str, Any]) -> None:
    P.h3("Kinds of change and strength of the evidence")
    P.figure(F.evidence_bars([(r["name"], {b: r[b] for b in BUCKET}) for r in d["by_family"]], "Places per kind and strength of evidence"), "Places per kind of change, divided by the strength of the evidence. The number at the end of a bar is the sum.")
    P.table("Kinds of change. The area is the ground of the leading signal at the places with strong or some evidence. Different kinds can share ground, so the areas must not be added up.", ["Leading signal", "Places", "With strong or some evidence", "Their area"],
            [[r["name"], _n(r["places"]), _n(r["supported"]), _ha(r["supported_ha"])] for r in d["by_category"]], (1, 2, 3))


def _years_part(P: Page, d: dict[str, Any], note: bool = True) -> None:
    ys = d["years"]
    if not ys:
        return
    fams = [f for f in NAME if any(intelligence.FAMILY.get(c) == f for y in ys for c in y["by_category"])]
    val = lambda y, f: sum(v["events"] for c, v in y["by_category"].items() if intelligence.FAMILY.get(c, "other") == f)
    P.figure(F.small_multiples([str(y["year"]) for y in ys], [(NAME[f], F.COLOUR[f], [val(y, f) for y in ys]) for f in fams], "changes", "Changes per year"),
             "Changes per year of the later image, by kind. Each row has its own scale, written beside it. One change can count in several years and in more than one kind.")
    if note:
        P.p(f"Years without a column had no image pair that ended in them. They are not years without change. For each pair, method and part of the area only the largest patches are kept ({CAPS}), so a count near this limit says at least, not exactly.")


def _interval_table(P: Page, d: dict[str, Any]) -> None:
    rows = d["intervals"]
    P.table("Image pairs in which change was found. Patches are single outlines before they are joined into places.", ["Earlier image", "Later image", "Days", "Method", "Patches", "Area", "Same season?"],
            [[_d(q["before"]), _d(q["after"]), _n(q["days"]), METHOD[q["method"]], _n(q["patches"]), _ha(q["ha"]), "yes" if q["season_gap"] <= sites.SAME_TIME_DAYS else f"no, {q['season_gap']} days apart"] for q in rows[:40]], (2, 4, 5))


def _gain_loss(P: Page, d: dict[str, Any], up: str, down: str, words: tuple[str, str], what: str, index: str = "ndvi") -> None:
    a, b = _sum_years(d, up), _sum_years(d, down)
    ys = sorted(set(a) | set(b))
    if not ys or not any([*a.values(), *b.values()]):
        ran = {str(r["index"]).lower() for r in d["coverage"]["runs"]}
        P.p(f"No {what} signal was stored for this area and period." + ("" if index in ran else f" The stored analyses did not use the {index.upper()} index, which would show it, so nothing can be said about {what.split()[0]} from them. Run an analysis for {what.split()[0]} to fill this gap."))
        return
    P.figure(F.gain_loss([str(y) for y in ys], [a.get(y, 0) for y in ys], [b.get(y, 0) for y in ys], "ha", f"{what} per year", words, (F.COLOUR["vegetation"], "#9a6400") if index == "ndvi" else (F.COLOUR["water"], "#9a6400")), f"{what.capitalize()} per year of the later image, all detected patches added up, also those with weak evidence.")
    sa, sb = sum(a.values()), sum(b.values())
    P.p(f"Added over all years, the patches of {words[0].lower()} cover {_ha(sa)} and those of {words[1].lower()} {_ha(sb)}. The same ground can count in several years.")


def _places_part(P: Page, d: dict[str, Any], say, pictures: bool) -> None:
    im = d["important"]
    if not im:
        return
    P.h3("The most significant places")
    P.table("The most significant places, best first. The order follows the published rule in the method chapter.", ["No.", "What the signals show", "Where", "Area", "Evidence", "Began", "Order value"],
            [[p["rank"], p["headline"], p["where"] or "", _ha(p["area_ha"]), BUCKET[p["bucket"]], f"{_d(p['began_after'])} to {_d(p['first'])}", f"{p['parts']['kind']:g} × {p['parts']['evidence']:g} × {p['parts']['size']:g} × {p['parts']['other']:g} = {p['parts']['total']:g}"] for p in im], (3,))
    for n, p in enumerate(im):
        say(f"Reading pictures of place {p['rank']} of {len(im)}", 0.35 + 0.4 * n / len(im))
        P.parts.append(f'<div class="ev"><h4>Place {p["rank"]}: {e(p["headline"])}, {_ha(p["area_ha"])}</h4><p class="meta">{e(p["where"] or "")}. {p["lat"]:.5f}° N, {p["lon"]:.5f}° E. Seen first in the image of {_d(p["first"])}, last in {_d(p["last"])}. {e(p["event_id"])}.</p>')
        c = p["confidence"]
        P.p((f"For it: {'. '.join(c['for'])}. " if c["for"] else "") + (f"Against it: {'. '.join(c['against'])}." if c["against"] else ""))
        if pictures:
            _pair_figure(P, p["event_id"], f"Place {p['rank']}, {p['headline'].lower()}", F.COLOUR[p["family"]])
        P.parts.append("</div>")
    P.read(*dict.fromkeys(p["meaning"] for p in im))


def _time_part(P: Page, d: dict[str, Any]) -> None:
    t, s = d["times"], d["stays"]
    P.h3("Lasting, repeated and temporary changes")
    P.table("In how many separate periods a place was seen", ["Separate periods", "Places"], [["one", _n(t["1"])], ["two", _n(t["2"])], ["three", _n(t["3"])], ["four or more", _n(t["4"])]], (1,))
    words = {"lasting": "still there, compared with the same season before", "returned": "back at the old values", "yearly": "the same values every year at this season", "new": "seen in the newest images only, too early to say", "unclear": "too few images of the same season to say", "not checked": "not checked"}
    P.table("Whether the newest images still show the change", ["Result", "Places"], [[words.get(k, k), _n(v)] for k, v in sorted(s.items(), key=lambda x: -x[1])], (1,))
    if d["repeated"]:
        P.p(f"{_s(d['repeated'], 'change')} came back on the same ground after a quiet period.")
    unclear = s.get("unclear", 0) + s.get("not checked", 0) + s.get("new", 0)
    if unclear > d["places"] / 2:
        P.read(f"For {_n(unclear)} of {_n(d['places'])} places the images are too few to say whether the change stayed. More dates of the same season would settle this. Until then, lasting and temporary change cannot be told apart for most places.")


def _quality_part(P: Page, d: dict[str, Any]) -> None:
    q = d["quality"]
    s, pct = q["searched"], lambda v: "not recorded" if v is None else f"{v:.0f} %"
    if s.get("catalogue_count") and s.get("processed"):
        P.p(f"The image catalogue listed {_n(s['catalogue_count'])} scenes for the analysed parts and period. {_n(s['processed'])} of them were read, chosen for few clouds and the same season. A scene counts once for every part of the area.")
    if q["images"]:
        P.table("Optical images behind the results. The clear part is measured on the ground that was analysed, not on the whole scene.", ["Date", "Satellite", "Clouds in the scene", "Clear part, average", "Clear part, worst tile"],
                [[_d(i["date"]), ", ".join(i["satellites"]), pct(i["scene_cloud_pct"]), pct(i["clear_pct"]), pct(i["clear_pct_worst"])] for i in q["images"][:30]], (2, 3, 4))
    if q["left_out"]:
        P.p("Images that were opened but not used: " + "; ".join(f"{_d(x['date'])}, {x['why']}" for x in q["left_out"][:8]) + ".")
    if q["cautions"]:
        P.table(f"Cautions that the software noted on {'this change' if d['kind'] == 'event' else f'the {_n(q["changes"])} changes'}. One change can carry several.", ["Caution", *([] if d["kind"] == "event" else ["Changes", "Share"]), "What it means"],
                [[c["name"], *([] if d["kind"] == "event" else [_n(c["changes"]), f"{100 * c['changes'] / max(q['changes'], 1):.0f} %"]), c["means"]] for c in q["cautions"]], () if d["kind"] == "event" else (1, 2))
    P.read(*[DATE.sub(lambda m: _d(m[0]), t) for t in q["reading"]])


def _check_part(P: Page, d: dict[str, Any]) -> None:
    if d["check_first"]:
        P.h3("Places that need a human check")
        P.p("These are the largest places whose evidence is not strong. A wrong one among them would distort the result the most, so they should be checked first.")
        P.table("Largest places without strong evidence", ["Code", "What the signals show", "Where", "Area", "Main doubt"], [[x["event_id"], x["headline"], x["where"] or f"{x['lat']:.4f}, {x['lon']:.4f}", _ha(x["area_ha"]), x["why"]] for x in d["check_first"]], (3,))


def _landcover_part(P: Page, d: dict[str, Any], only: tuple[str, ...] | None = None) -> None:
    P.h3("Yearly land-cover maps as context")
    ys = d["landcover"]
    if len(ys) < 2:
        P.p(d["landcover_problem"] or "No yearly land-cover maps were available for this ground, so this report cannot compare the signals with mapped land cover.")
        return
    tint = {"trees": "#0b7a55", "crops": "#b07d00", "built-up": "#d9480f", "water": "#2f6fed", "rangeland": "#7a8b3c", "bare": "#8a6d5b", "bare ground": "#8a6d5b"}
    names = sorted({c for y in ys for c in y["classes"] if y["classes"][c] >= 0.5}, key=lambda c: -max(y["classes"].get(c, 0) for y in ys))
    names = ([c for c in names if c.lower() in only] if only else names)[:5] or names[:3]
    P.figure(F.line_chart([(c, tint.get(c.lower(), F.MUTED), [(f"{y['year']}-07-01", y["classes"].get(c, 0.0)) for y in ys]) for c in names], "Share of land-cover classes per year", y_name="Share of the ground, %", y_range=(0, F._top(max(y["classes"].get(c, 0) for y in ys for c in names))), digits=0),
             "Share of the main land-cover classes per year. Source: Impact Observatory annual maps from Sentinel-2. They are the output of a model and change a little from year to year by themselves.")
    a, z = ys[0], ys[-1]
    P.table(f"Land-cover share in the first and last mapped year", ["Class", str(a["year"]), str(z["year"]), "Difference"], [[c, f"{a['classes'].get(c, 0):.1f} %", f"{z['classes'].get(c, 0):.1f} %", f"{z['classes'].get(c, 0) - a['classes'].get(c, 0):+.1f} points"] for c in names], (1, 2, 3))


def _prediction_part(P: Page, d: dict[str, Any]) -> None:
    p = d.get("prediction")
    if p:
        P.h3("Forecast of built-up land")
        P.p("This is a prediction from yearly land-cover maps and not an observation.")
        h = p["history"][-1]
        P.table("Built-up land, mapped and predicted", ["Year", "Built-up land", "80 % range", "Tested so far ahead?"], [[f"{h['year']} (mapped)", _ha(h["built_ha"]), "", ""], *([x["year"], _ha(x["built_ha"]), f"{_ha(x['low_ha'])} to {_ha(x['high_ha'])}", "yes" if x["tested_horizon"] else "no"] for x in p["horizons"])], (1, 2))


OBJECTIVES = {
    "area": ["Find where land cover or built structures changed in the study area.", "Say which changes matter most, and by what rule.", "Separate well supported changes from those that need a human check."],
    "event": ["Document one detected change with its pictures and measurements.", "Weigh what speaks for it and against it.", "Name other explanations and the next step to settle them."],
    "temporal": ["Show what each pair of images found.", "Separate lasting, repeated and temporary changes.", "Say how far the years can be compared with each other."],
    "environment": ["Measure gains and losses of vegetation and water signals.", "Separate seasonal effects from lasting change.", "Compare the signals with yearly land-cover maps."],
    "urban": ["Find signs of new building and where they gather.", "Say how strong the evidence of each place is.", "Compare the signals with mapped built-up land."],
}


def _conclusions(d: dict[str, Any]) -> list[str]:
    if d["kind"] == "event":
        c = d["told"]["confidence"]
        return [{"high": "Independent observations support a real change on this ground. The stored data do not show its cause or purpose.", "medium": "The data support a change on this ground, with open doubts that are listed above.", "low": "The data are not enough to conclude that the ground really changed."}[c["level"]],
                "The change should be described as verified only after a person has checked it against pictures of higher resolution or on the ground." if d["told"]["review"] != "confirmed" else "A person has confirmed the change.", d["told"]["action"]["text"]]
    if not d.get("places"):
        return ["No conclusion about change can be drawn from the stored analyses."]
    b, main = d["buckets"], max(d["by_family"], key=lambda r: r["high"] + r["medium"])
    out = [f"The stored images support change at {_n(b['high'] + b['medium'])} of {_n(d['places'])} detected places. {_n(b['high'])} of them have strong evidence."]
    if main["high"] + main["medium"]:
        out.append(f"Among the supported places, signals of the group {main['name'].lower()} are the most frequent.")
    if b["low"] + b["passing"] > d["places"] / 2:
        out.append("More than half of the detected places have weak evidence or look temporary. Totals over all detections would therefore overstate real change.")
    return out + ["The data show that ground changed and when. They do not show why, by whom, or whether a permit exists.", "The places in the check list should be looked at before any figure of this report is used for a decision."]


def _methods(P: Page, d: dict[str, Any]) -> None:
    used = sorted({str(r["index"]).lower() for r in d["coverage"]["runs"] if r.get("index")}) or ["ndvi"]
    det = set(d["coverage"]["detectors"] or []) | ({x["method"] for x in d.get("detections", [])})
    P.p("Each part of the area was compared between pairs of images on a common 10 m grid (image differencing, Singh 1989). The following methods ran on the stored images:")
    P.ul([*([f"Spectral index: the difference of an index between two dates passes a fixed limit. Used here: {', '.join(INDEX.get(i, i.upper()) for i in used)}."] if "index" in det else []),
          *(["Building network: a neural network compares two optical images and marks new buildings with a score from 0 to 1."] if "cnn" in det else []),
          *(["Radar: the change of Sentinel-1 backscatter, in decibels, after speckle reduction. Radar works through clouds."] if "sar" in det else [])])
    P.p("Patches that overlap in later pairs are joined into one change. Changes close to each other form one place, led by its most important change. A report on other kinds of change can therefore group the same ground a little differently.")
    P.h3("Strength of the evidence")
    P.table("How the evidence is graded. The grade counts evidence. It is not a probability, and it was not fitted to ground truth.", ["Grade", "Rule"], [
        ["Strong", "Radar and optical images show it on the same ground in the same period, and it was seen in more than one period. Or a person confirmed it."],
        ["Some", "Two methods show it, or it was seen in more than one period, or it is still there in the same season of the newest year. Building marks with a score below 0.60 stay here at most."],
        ["Weak", "One method in one period."],
        ["Season, temporary or water's edge", "The values repeat every year at this season, the images are from different seasons, the ground went back to its old values, or it lies on water or a shore."]])
    if d["kind"] != "event":
        P.h3("Order of the places")
        P.p("The order value multiplies four factors, each shown in the table of places, so that every rank can be worked out again. It sorts the list and has no other meaning.")
        P.table("Factors of the order value", ["Factor", "Values"], [["Kind of change", ", ".join(f"{intelligence.PLAIN[c].lower()} {v:g}" for c, v in overview.MATTERS.items())], ["Evidence", ", ".join(f"{BUCKET[k].split()[0]} {v:g}" for k, v in overview.SURE.items())],
                ["Size", "0.55 for 0.02 ha and less, up to 1 for about 10 ha and more, on a logarithmic scale"], ["Other", f"{overview.PASSING:g} for season, temporary or shore; 0.7 or 0.3 for plants and soil not proven to last; 1.2 when confirmed; 0.9 when not in the newest images; 1.1 in a watched area"]])


def _limits(d: dict[str, Any]) -> list[str]:
    out = ["One Sentinel-2 pixel covers 10 m by 10 m. Changes below about 0.06 ha are not listed, and single houses are often missed. In a test the building network missed most buildings under 150 m².",
           "A change is dated only by the two images around it. The real start lies between them.",
           "Images show that the ground changed. They do not show the cause, the owner, the purpose or whether it was allowed.",
           "No ground truth was collected for this area, so this report gives no accuracy figure for it."]
    if d["kind"] != "event":
        out.insert(1, f"For each image pair, method and part of the area, only the largest patches are stored ({CAPS}). Where this limit is reached, the real number of small changes is higher, and counts of different years or pairs are not fully comparable.")
        odd = {(q["before"], q["after"]) for q in d.get("intervals", []) if q["season_gap"] > sites.SAME_TIME_DAYS}
        days = [q["days"] for q in d.get("intervals", [])]
        if days and max(days) > 1.5 * min(days):
            out.append(f"The image pairs span from {min(days)} to {max(days)} days. A longer pair has more time to collect change, so the pairs are not rates per year.")
        if odd:
            out.append(f"{_s(len(odd), 'image pair')} {'compares' if len(odd) == 1 else 'compare'} different seasons, where plants and soil differ without any real change.")
        if d["coverage"]["share"] < 0.98:
            out.append(f"{100 - 100 * d['coverage']['share']:.0f} % of the study area has not been analysed.")
        if d.get("events_found", 0) > d.get("events_read", 0):
            out.append(f"Only the {_n(d['events_read'])} changes with the highest priority of {_n(d['events_found'])} were grouped into places.")
    return out


def _event_part(P: Page, d: dict[str, Any], say, pictures: bool) -> None:
    t, colour = d["told"], F.COLOUR[d["told"]["family"]]
    P.h3("Location")
    if pictures:
        say("Reading the surroundings", 0.25)
        try:
            b = t["bbox"]
            m = 0.02
            fr = imagery.frame([b[0] - m, b[1] - m, b[2] + m, b[3] + m])
            near = imagery.near(fr, d["last"])
            pic = _picture(fr, near["items"])
            P.figure(F.map_figure(fr, pic, box=b, outlines=[(t["geometry"], colour)], label="Location of the change"), f"Location of the change in its surroundings. The frame marks the ground of the next figures. Background: Sentinel-2 true colour of {_d(near['date'])}, {fr['side_km']:g} km wide. {IMAGE_CREDIT}.", "narrow")
        except (imagery.NoPicture, OSError, RuntimeError):
            P.p("No clear picture of the surroundings could be read.")
        P.h3("Before and after")
        say("Reading the pictures before and after", 0.4)
        _pair_figure(P, d["event_id"], "The change before and after, optical", colour, wide=True)
        say("Reading the radar pictures", 0.55)
        _pair_figure(P, d["event_id"], "The same ground in radar images", colour, sensor="radar")
    P.h3("Measurements")
    unit = lambda x: "dB" if x["measure"] == "sar" else "score" if x["measure"] == "cnn" else x["measure"].upper()
    P.table("All stored detections of this change", ["Earlier image", "Later image", "Method", "Signal", "Area", "Mean value", "Limit"],
            [[_d(x["before"]), _d(x["after"]), METHOD[x["method"]], x["name"], _ha(x["area_ha"]) if x["area_ha"] >= 0.1 else f"{x['area_ha']:.2f} ha", f"{x['value']:+.2f} {unit(x)}" if x["measure"] != "cnn" else f"{abs(x['value']):.2f} score", f"{x['threshold']:g}" if x["threshold"] else ""] for x in d["detections"]], (4, 5, 6))
    series = [(k.upper(), {"ndvi": "#0b7a55", "mndwi": "#2f6fed", "ndbi": "#d9480f"}.get(k, F.MUTED), [(r["date"], r["mean"]) for r in v if r.get("mean") is not None]) for k, v in d["series"].items() if v and k in ("ndvi", "mndwi", "ndbi", "ndwi")]
    series = [s for s in series if len(s[2]) > 1]
    if series:
        P.h3("History of the ground")
        marks = [(d["onset"]["before"], "first seen")] if d["onset"] else []
        P.figure(F.line_chart(series, "Mean index inside the outline", marks=marks, y_name="Mean index value inside the outline"), "Mean index values inside the outline on each stored image. NDVI rises with green plants, MNDWI with open water, NDBI with built-up or bare ground. Lines only connect the dots.")
    if (d["persistence"] or {}).get("text"):
        P.p(d["persistence"]["text"])
    g = (d["growth"] or {}).get("steps") or []
    if len(g) > 1:
        P.p(f"The detected outline covered {g[0]['total_ha']:.2f} ha on {_d(g[0]['date'])} and {g[-1]['total_ha']:.2f} ha on {_d(g[-1]['date'])}, all patches so far taken together. Different methods contribute to these steps, so this is growth of the detected ground and not of one structure.")
    P.h3("Evidence")
    P.table("What speaks for and against the change", ["Side", "Evidence"], [["For", x] for x in t["confidence"]["for"]] + [["Against", x] for x in t["confidence"]["against"]])
    P.table("How reliable each step is", ["Step", "Grade", "Reason"], [[r["name"], r["word"], r["text"]] for r in t["reliability"]])
    flags = sorted({f for x in d["detections"] for f in x["flags"]})
    if flags:
        P.p("Notes on the image pairs:")
        P.ul([f + "." for f in flags])
    P.h3("Other explanations")
    if t["could_also_be"]:
        P.read(*(f"{x['text']}. {x['because']}." for x in t["could_also_be"]))
    else:
        P.p("The stored records give no specific sign of another explanation. This does not rule one out.")
    if d["related"]:
        P.h3("Changes close by")
        P.p("Being close does not prove a common cause.")
        P.table("Other changes within 500 m", ["Code", "Kind", "First seen", "Last seen", "Area"], [[x["event_id"], x["name"], _d(x["first"]), _d(x["last"]), _ha(x["area_ha"])] for x in d["related"]], (4,))
    _landcover_part(P, d)
    P.h3("Human review")
    P.p(t["status"] + ".")
    if d["history"]:
        P.table("Review history", ["Date", "Action", "By"], [[_d(h["at"]), h["action"].capitalize(), h.get("actor") or ""] for h in d["history"]])


def render(d: dict[str, Any], say: Callable[[str, float], None] = lambda m, f: None, *, pictures: bool = True, discussion: dict[str, Any] | None = None) -> str:
    P, k, c, ev = Page(), d["kind"], d["coverage"], d["kind"] == "event"
    empty = not ev and not d.get("places")
    P.h2("Executive summary")
    P.parts.append('<div class="sum">')
    P.ul(d["facts"])
    P.parts.append("</div>")
    P.h2("Objectives", run_on=True)
    P.ul(OBJECTIVES[k])
    P.h2("Study area", run_on=True)
    w, s, ea, n = d["told"]["bbox"] if ev else roi_bounds(d["geometry"])
    P.p(f"{d['name']}" + (f" covers {_n(d['area_km2'], 1 if d['area_km2'] < 100 else 0)} km²." if not ev else f" lies {d['told']['where']}." if d["told"]["where"] else ".") + f" It reaches from {w:.4f}° to {ea:.4f}° east and from {s:.4f}° to {n:.4f}° north (WGS 84)."
        + ("" if ev else f" {100 * c['share']:.0f} % of it has been analysed."))
    if not ev:
        P.p("This report describes the area only as far as the stored data allow. Population, land ownership, planning status and other local facts are not stored in GeoPulse.")
    P.h2("Data")
    dates = sorted({x for r in c["runs"] for x in r["dates"]})
    P.table("Data sources", ["Source", "Used for", "Resolution", "Dates"], [
        ["Copernicus Sentinel-2 Level-2A", "Spectral indices, building network, pictures", "10 m, some bands 20 m", f"{len(dates)} analysed dates, {_d(dates[0])} to {_d(dates[-1])}" if dates else "none"],
        *([["Copernicus Sentinel-1 GRD", "Radar change", "10 m pixels, about 20 m detail", "nearest passes of the same orbit"]] if "sar" in (c["detectors"] or []) or ev and any(x["method"] == "sar" for x in d["detections"]) else []),
        *([["Impact Observatory annual land cover", "Context and river beds", "10 m", f"{d['landcover'][0]['year']} to {d['landcover'][-1]['year']}"]] if d["landcover"] else [])])
    P.p("No data were simulated or filled in. " + (d["landcover_problem"] or ""))
    P.h2("Data quality", run_on=True)
    _quality_part(P, d)
    P.h2("Methodology", run_on=True)
    _methods(P, d)
    P.h2("Results")
    if ev:
        _event_part(P, d, say, pictures)
    elif empty:
        P.p(*d["facts"])
    else:
        P.h3("Overview")
        P.p(f"{_s(d['events_found'], 'change')} in {_s(d['places'], 'place')}: {', '.join(f'{d['buckets'][b]} {BUCKET[b]}' for b in BUCKET)}.")
        base = _overview_maps(P, d, say) if pictures else None
        if k == "temporal":
            P.h3("Changes per year")
            _years_part(P, d)
            P.h3("What each image pair found")
            _interval_table(P, d)
            _time_part(P, d)
            P.h3("Gains against losses")
            _gain_loss(P, d, sites.GREEN_UP, sites.GREEN_DOWN, ("Vegetation gain", "Vegetation loss"), "vegetation change")
            _places_part(P, d, say, pictures)
        elif k == "environment":
            P.h3("Vegetation")
            _gain_loss(P, d, sites.GREEN_UP, sites.GREEN_DOWN, ("Vegetation gain", "Vegetation loss"), "vegetation change")
            P.h3("Water")
            _gain_loss(P, d, sites.WET_UP, sites.WET_DOWN, ("More water", "Less water"), "water change", "mndwi")
            _kinds(P, d)
            _concentration(P, d, base)
            _time_part(P, d)
            _landcover_part(P, d, ("trees", "crops", "water", "rangeland", "flooded vegetation", "grass"))
            _places_part(P, d, say, pictures)
        else:
            _kinds(P, d)
            _concentration(P, d, base)
            if k == "urban":
                P.h3("Groups of building places")
                if d["clusters"]:
                    P.table(f"Groups of at least {overview.CLUSTER} places with supported building signs, each within {overview.NEIGHBOURS_M:.0f} m of the next", ["Centre", "Places", "Area"], [[x["where"] or "in the study area", x["places"], _ha(x["ha"])] for x in d["clusters"]], (1, 2))
                    P.read("Neighbouring places that change in the same years may belong to one project. The data do not prove it.")
                else:
                    P.p("No group of three or more supported building places was found.")
            P.h3("Changes per year")
            _years_part(P, d)
            _time_part(P, d)
            _places_part(P, d, say, pictures)
            _landcover_part(P, d, ("built-up", "trees", "crops", "rangeland", "bare ground", "water") if k == "area" else ("built-up", "crops", "rangeland", "trees", "bare ground"))
            _prediction_part(P, d)
        _check_part(P, d)
    P.h2("Discussion")
    _discussion(P, d, discussion, empty)
    P.h2("Limitations and uncertainty", run_on=True)
    P.ul(_limits(d))
    P.h2("Conclusions", run_on=True)
    P.ul(_conclusions(d))
    if d.get("next_steps"):
        P.h2("Recommendations for further investigation", run_on=True)
        P.table("What would make these results surer, most useful first", ["Step", "Reason in the data"], [[DATE.sub(lambda m: _d(m[0]), f"{n}. {x['what']}"), DATE.sub(lambda m: _d(m[0]), x["why"])] for n, x in enumerate(d["next_steps"], 1)])
    P.h2("References")
    P.parts.append('<ol class="ref">' + "".join(f"<li>{e(x)}</li>" for x in REFERENCES.values()) + "</ol>")
    P.h2("Appendix: records behind this report", run_on=True)
    if not ev and d.get("table"):
        P.table("Places with evidence, strongest first" + (f", the first {len(d['table'])}" if len(d["table"]) == 60 else ""), ["Code", "What the signals show", "Area", "Latitude, longitude", "First seen", "Last seen", "Evidence", "Methods"],
                [[x["event_id"], x["headline"], _ha(x["area_ha"]), f"{x['lat']:.5f}, {x['lon']:.5f}", _d(x["first"]), _d(x["last"]), BUCKET[x["bucket"]], ", ".join(METHOD[m].lower() for m in x["methods"])] for x in d["table"]], (2,))
    if ev:
        P.parts.append(f'<p class="code">Images: {e(", ".join(dict.fromkeys(i for x in d["detections"] for i in x["images"])))}</p>')
    if c["runs"]:
        P.parts.append(f'<p class="code">Analyses: {e(", ".join(r["run_id"] for r in c["runs"][:40]))}</p>')
    P.parts.append(f'<p class="code">Made by GeoPulse {e(d["version"])} at {e(d["made_at"])}. The data file of this report holds every number used here.</p>')
    period = f"{_d(d['start'])} to {_d(d['end'])}" if d["start"] or d["end"] else f"{_d(c['first'])} to {_d(c['last'])}, all stored images" if c["first"] else "no images"
    place = d["told"]["where"] if ev else None
    cover = (f'<section class="cover"><div class="mark">GeoPulse</div><h1>{e(d["title"])}</h1><p class="what">{e(d["name"])}</p><dl><dt>Study area</dt><dd>{e(place or d["name"])}{"" if ev else f", {_n(d["area_km2"], 1 if d["area_km2"] < 100 else 0)} km²"}</dd><dt>Period</dt><dd>{period}</dd>'
             f'<dt>Made on</dt><dd>{_d(d["made_at"])}</dd><dt>Data</dt><dd>Copernicus Sentinel-2{" and Sentinel-1" if "sar" in (c["detectors"] or []) else ""}</dd><dt>Status</dt><dd>Made by software from stored detections. Not peer reviewed. {"Includes a marked discussion by an AI model." if discussion else "No AI model wrote any part of it."}</dd></dl>'
             '</section>')
    toc = '<section><h3>Contents</h3><ul class="toc">' + "".join(f'<li><a href="#{i}">{e(t)}</a></li>' for i, t in P.chapters) + "</ul></section>"
    return (f"<!doctype html><html lang='en'><head><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'><title>{e(d['title'])}, {e(d['name'])}</title><style>{CSS}</style></head><body>{cover}{toc}{''.join(P.parts)}</body></html>")


def _discussion(P: Page, d: dict[str, Any], ai: dict[str, Any] | None, empty: bool) -> None:
    if d["kind"] == "event":
        c = d["told"]["confidence"]
        P.p(f"{len(c['for'])} point{'s' if len(c['for']) != 1 else ''} speak{'s' if len(c['for']) == 1 else ''} for the change and {len(c['against'])} against it.")
        P.read(d["told"]["why"], f"The name “{d['told']['headline']}” describes the signal. It is not proof of what stands on the ground.", *(f"It could also be {x['text'][0].lower()}{x['text'][1:]}." for x in d["told"]["could_also_be"]))
    elif empty:
        P.p("There is nothing to discuss without stored changes.")
    else:
        b, m, n = d["buckets"], d["methods"], d["places"]
        P.read(f"{100 * (b['low'] + b['passing']) / n:.0f} % of the places have weak evidence or look temporary. This is normal for automatic detection between few dates: fields, soil moisture and plants change all the time. The supported places are the better base for any statement about the area.",
               f"Radar and optical images are independent of each other, so the {_n(m['radar_and_optical'])} places on which they agree deserve the most trust." if m["radar_and_optical"] else "",
               "A radar signal alone says that the surface became rougher or smoother. Building, demolition, ploughing and growing plants can all do this." if any(r["family"] == "radar" and r["high"] + r["medium"] for r in d["by_family"]) else "",
               "Most supported places group in a few cells, which would fit local causes better than a change of the whole area." if d["concentration"]["total"] >= 5 and d["concentration"]["half"] <= len(d["concentration"]["cells"]) / 4 else "")
    if ai:
        P.parts.append('<div class="ai"><b>AI discussion, written by a language model from the results above</b>')
        P.ul(ai["claims"])
        P.parts.append(f'<p class="meta">Model: {e(str(ai["model"] or "local model"))}. Every sentence was checked by software for numbers, places and dates that the results do not hold{f"; {ai["left_out"]} did not pass and {"was" if ai["left_out"] == 1 else "were"} left out" if ai["left_out"] else ""}. The check cannot judge the reasoning.</p></div>')


def to_json(d: dict[str, Any]) -> str:
    return json.dumps({k: v for k, v in d.items() if not k.startswith("_")}, default=str, indent=1)
