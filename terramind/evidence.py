"""Collects the evidence items of one Change Event or area from the database (and, on request, yearly land cover)."""
from __future__ import annotations

from functools import lru_cache
import json

import numpy as np

from . import event_store, gazetteer
from .geo import roi_centroid
from .grounding import CONTEXT, OBSERVATION, PREDICTION, Evidence
from .sensors import SIGNAL_LABELS

CLASS_NAMES = {1: "water", 2: "trees", 4: "flooded vegetation", 5: "crops", 7: "built-up", 8: "bare ground", 9: "snow or ice", 11: "rangeland"}
_WHAT = {"cnn": "neural-network score for new buildings", "sar": "radar backscatter change", "ndvi": "greenness (vegetation index NDVI)", "ndbi": "built-up and bare-soil index (NDBI)",
         "mndwi": "water index (MNDWI)", "ndwi": "water index (NDWI)", "sar_vv_db": "radar backscatter VV in dB", "sar_vh_db": "radar backscatter VH in dB"}


def label(cat: str) -> str:
    return SIGNAL_LABELS.get(cat, cat.replace("_", " "))


def place_of(geometry: dict) -> str:
    lon, lat = roi_centroid(geometry)
    p = gazetteer.reverse(round(lat, 3), round(lon, 3))
    pos = f"{abs(lat):.4f}° {'N' if lat >= 0 else 'S'}, {abs(lon):.4f}° {'E' if lon >= 0 else 'W'}"
    return pos + (f", about {p['distance_km']:.1f} km from {p['label']}" if p else "")


def detection_text(d: dict) -> str:
    """The direction is written as a word: a small language model misreads signs, above all of indices where lower means more."""
    x, fl = d["mean_delta"], d.get("uncertainty_flags") or []
    if d["index"] == "cnn":
        how = f"the neural network gave a mean score of {x:.2f} for new buildings (threshold {d['threshold']:.2f})"
    elif d["index"] == "sar":
        how = f"the radar echo became {'stronger' if x > 0 else 'weaker'} by {abs(x):.2f} dB on average (threshold {d['threshold']:g} dB)"
    else:
        how = f"{_WHAT.get(d['index'], d['index'].upper())} {'rose' if x > 0 else 'fell'} by {abs(x):.2f} on average (threshold {d['threshold']:g})"
    return (f"{label(d['change_category'])} between {d['before']['date']} and {d['after']['date']}: {how}, on {d['area_ha']:.2f} ha."
            + (f" Caution: {', '.join(f.replace('_', ' ') for f in fl)}." if fl else ""))


def series_text(name: str, rows: list[dict]) -> str:
    lo, hi, a, z = min(rows, key=lambda r: r["mean"]), max(rows, key=lambda r: r["mean"]), rows[0], rows[-1]
    d, same = z["mean"] - a["mean"], 1.0 if name.endswith("_db") else 0.05
    return (f"Level of the {_WHAT.get(name, name.upper())} inside the outline on {len(rows)} dates: {a['mean']:.2f} on {a['date']} at first and {z['mean']:.2f} on {z['date']} at last, "
            f"which is {'about the same' if abs(d) < same else 'higher' if d > 0 else 'lower'}. Lowest {lo['mean']:.2f} on {lo['date']}, highest {hi['mean']:.2f} on {hi['date']}.")


def event_items(ev: dict, *, max_detections: int = 8, with_forecast: bool = True) -> list[Evidence]:
    eid = ev["event_id"]
    ow, conf = ev.get("onset_window") or {}, ev.get("confidence") or {}
    dets = sorted(ev.get("detection_records", []), key=lambda d: d["after"]["date"])
    src = f"GeoPulse event {eid}"
    items = [Evidence(OBSERVATION, f"Change event of type '{label(ev['change_category'])}' at {place_of(ev['geometry'])}" + (f", in the area '{ev['roi_name']}'" if ev.get("roi_name") else "")
                      + f". Affected area {ev.get('affected_area_ha') or 0:.2f} ha. First seen on {ev['first_observed_at']}, last supported on {ev['last_observed_at']}. "
                      f"The change began after {ow.get('after')} and by {ow.get('before')}. Supported by {len(dets)} detections on {conf.get('supporting_observation_dates')} dates.",
                      src, ev["last_observed_at"], {"event_id": eid})]
    if len(dets) > max_detections:  # keep the first, the last and the largest
        keep = {id(dets[0]), id(dets[-1])} | {id(d) for d in sorted(dets, key=lambda d: -d["area_ha"])[:max_detections - 2]}
        dets = [d for d in dets if id(d) in keep]
    for d in dets:
        items.append(Evidence(OBSERVATION, detection_text(d), f"{d['before']['item_id']} and {d['after']['item_id']}", d["after"]["date"],
                              {"event_id": eid, "detection_id": d["detection_id"], "item_ids": [d["before"]["item_id"], d["after"]["item_id"]]}))
    for name, rows in (ev.get("observation_series") or {}).items():
        if len(rows) >= 2 and name in (ev.get("index"), "ndvi", "sar_vv_db"):
            items.append(Evidence(OBSERVATION, series_text(name, rows), "Satellite series of this event", rows[-1]["date"], {"event_id": eid, "series": name}))
    p = ev.get("persistence") or {}
    if p.get("kind") in ("lasting", "yearly", "returned"):
        items.append(Evidence(OBSERVATION, f"Does the change last? Judged as '{p['kind']}' from the images of several years. {p['text']}", "Satellite series of this event", None, {"event_id": eid}))
    for r in ev.get("evidence_records", []):
        if r.get("kind") == "landcover_history":
            items.append(landcover_item(r["years"], eid))
    for r in ev.get("related", []):
        if r.get("relation") == "opposite_signal_overlap":
            items.append(Evidence(CONTEXT, f"Event {r['event_id']} overlaps this one with the opposite signal direction.", src, None, {"event_id": r["event_id"]}))
            break
    for h in ev.get("history") or []:
        if h["action"] in ("MERGE", "SPLIT", "DEMERGE", "REVIEW"):
            t = h.get("details") or {}
            items.append(Evidence(CONTEXT, f"{h['action'].title()} recorded on {h['at'][:10]} by {h['actor']}: " + "; ".join(f"{k} {v}" for k, v in t.items() if v and k in ("note", "review_status", "to", "merged_event_id", "status", "from")), "Event history", h["at"][:10], {"event_id": eid}))
    if ev.get("notes"):
        for n in ev["notes"][-3:]:
            items.append(Evidence(CONTEXT, f"Analyst note: {n.get('text') if isinstance(n, dict) else n}", "Event notes", None, {"event_id": eid}))
    f = ev.get("forecast") or {}
    if with_forecast and f.get("status") == "ok":
        p = [x for x in f["points"] if not x.get("beyond_tested_horizon")] or f["points"]
        p = p[-1]
        items.append(Evidence(PREDICTION, f"Forecast for {p['date']}: {f['quantity']} {p['value']:.2f}, 80 % range {p['low']:.2f} to {p['high']:.2f}, if the past pattern continues ({f['model'].replace('_', ' ')} model).",
                              "GeoPulse event forecast", p["date"], {"event_id": eid}))
    flags = [x.replace("_", " ") for x in (ev.get("uncertainty") or {}).get("flags", [])]
    if flags:
        items.append(Evidence(CONTEXT, "Caution flags of this event: " + ", ".join(flags) + ".", src, None, {"event_id": eid}))
    return items


@lru_cache(maxsize=256)
def _landcover(geom_json: str) -> tuple:
    from .growth_prediction import FIRST_YEAR, LAST_YEAR, read_years
    from .raster_analysis import make_grid, roi_mask

    g = json.loads(geom_json)
    grid = make_grid(g, 10.0, 800)
    maps, inside = read_years(grid, g, list(range(FIRST_YEAR, LAST_YEAR + 1))), roi_mask(g, grid)
    out = []
    for y in sorted(maps):
        v, n = np.unique(maps[y][inside], return_counts=True)
        tot = n[(v > 0) & (v != 10)].sum()
        if tot:
            out.append({"year": y, "classes": {CLASS_NAMES[int(k)]: round(100 * c / tot, 1) for k, c in zip(v, n) if int(k) in CLASS_NAMES}})
    return tuple(json.dumps(o) for o in out)


def landcover_years(geometry: dict) -> list[dict]:
    """Share of each mapped land-cover class per year (Impact Observatory, 2017 onwards)."""
    return [json.loads(s) for s in _landcover(json.dumps(geometry))]


def landcover_item(years: list[dict], event_id: str | None = None, where: str = "inside the event outline") -> Evidence:
    def t(y):
        return f"{y['year']}: " + ", ".join(f"{k} {v:g} %" for k, v in sorted(y["classes"].items(), key=lambda kv: -kv[1])[:3])
    show = years if len(years) <= 3 else [years[0], years[len(years) // 2], years[-1]]
    dom = [max(y["classes"], key=y["classes"].get) for y in years]
    sw = [f"{years[i]['year']} ({dom[i - 1]} to {dom[i]})" for i in range(1, len(years)) if dom[i] != dom[i - 1]]
    return Evidence(CONTEXT, f"Annual land-cover maps {where}. " + "; ".join(t(y) for y in show) + "." + (f" The main class changed in {', '.join(sw)}." if sw else " The main class did not change."),
                    "Impact Observatory annual land cover (CC BY 4.0), itself a model output", str(years[-1]["year"]), {"event_id": event_id} if event_id else {})


def related_events(ev: dict, distance_m: float = 500.0, limit: int = 8) -> list[dict]:
    """Events near this one, with distance and time offset. Being near is reported; a common cause is not assumed."""
    from .event_engine import _gap_days
    from .geo import geometry_distance_m

    w, s, e, n = ev["bbox"]
    m = distance_m / 100_000
    mx = m / max(0.05, float(np.cos(np.radians((s + n) / 2))))
    out = []
    for o in event_store.list_change_events(bbox=(w - mx, s - m, e + mx, n + m), limit=200):
        if o["event_id"] == ev["event_id"]:
            continue
        d = geometry_distance_m(ev["geometry"], o["geometry"])
        if d <= distance_m:
            out.append({"event_id": o["event_id"], "change_category": o["change_category"], "distance_m": round(d), "days_apart": _gap_days(ev["first_observed_at"], o["first_observed_at"]),
                        "first_observed_at": o["first_observed_at"], "affected_area_ha": o["affected_area_ha"]})
    return sorted(out, key=lambda r: (r["distance_m"], r["days_apart"]))[:limit]
