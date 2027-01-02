"""Turn an in-memory `run_investigation()` result into stored, servable outputs.

Every value written here is produced by existing GeoPulse functions:
`comparison.compare_two`, `comparison.change_boundaries`, `comparison.change_timeline`, `comparison.key_insights`,
`comparison.observation_timeline`, `visualization.*`, `reporting.*`, `event_store.events_to_geojson`.
"""
from __future__ import annotations

import csv
import hashlib
import io
import json
from pathlib import Path
from typing import Any

import numpy as np

from terramind import __version__, event_store
from terramind.comparison import (
    CHANGE_PALETTES,
    DEFAULT_PALETTE,
    animation_gif,
    change_boundaries,
    change_timeline,
    class_rgba,
    compare_two,
    count_rgba,
    difference_rgba,
    intensity_rgba,
    key_insights,
    observation_timeline,
    palette_hex,
    period_palette,
    timeline_rgba,
)
from terramind.geo import area_km2, roi_bounds, roi_centroid
from terramind.raster_analysis import Grid
from terramind.reporting import build_html_report, run_bundle
from terramind.sensors import INDEX_DEFINITIONS
from terramind.visualization import INDEX_DISPLAY, describe_grid, geotiff_bytes, index_rgba, overlay_for_folium, png_bytes, time_series_png

from . import storage

# Codes of the exported change-class GeoTIFF (documented in INPUT_OUTPUT_REFERENCE.md).
CLASS_CODES = {"outside_roi": 0, "decrease": 1, "increase": 2, "moderate": 3, "unchanged": 4, "not_comparable": 5}


def _labels(observations) -> list[str]:
    seen: dict[str, int] = {}
    out = []
    for o in observations:
        lbl = o.date
        if lbl in seen:
            seen[lbl] += 1
            lbl = f"{lbl} ({seen[lbl]})"
        else:
            seen[lbl] = 1
        out.append(lbl)
    return out


def _write_layer(rd: Path, name: str, rgba: np.ndarray, grid: Grid, valid: np.ndarray | None = None) -> dict:
    arr, bounds = overlay_for_folium(rgba, grid, valid)
    (rd / "layers" / f"{name}.png").write_bytes(png_bytes(arr))
    (s, w), (n, e) = bounds
    return {"file": f"{name}.png", "bounds": [w, s, e, n],
            # MapLibre image-source corners: top-left, top-right, bottom-right, bottom-left (lon, lat)
            "coordinates": [[w, n], [e, n], [e, s], [w, s]]}


def class_code_raster(masks: dict[str, np.ndarray]) -> np.ndarray:
    code = np.zeros(masks["inside"].shape, dtype=np.uint8)
    for key in ("not_comparable", "unchanged", "moderate", "decrease", "increase"):
        m = masks.get(key)
        if m is not None:
            code[m] = CLASS_CODES[key]
    code[~masks["inside"]] = CLASS_CODES["outside_roi"]
    return code


def comparison_layers(rd: Path, tag: str, cmp: dict, grid: Grid, palette: str, vmax: float = 0.5) -> dict:
    m = cmp["masks"]
    return {
        "classes": _write_layer(rd, f"{tag}_classes", class_rgba(m, palette=palette), grid),
        "difference": _write_layer(rd, f"{tag}_difference", difference_rgba(cmp["signed_delta"], m["valid"], vmax=vmax, inside=m["inside"]), grid),
        "intensity": _write_layer(rd, f"{tag}_intensity", intensity_rgba(cmp["signed_delta"], m["valid"], vmax=vmax), grid),
    }


def comparison_payload(cmp: dict, boundaries: list[dict]) -> dict:
    return {k: cmp[k] for k in ("summary", "classes", "histogram", "per_index", "findings")} | {
        "sectors": [{k: v for k, v in s.items() if k != "window"} | {"window": list(s["window"])} for s in cmp["sectors"]],
        "boundaries": boundaries,
    }


def _csv(rows: list[dict]) -> str:
    if not rows:
        return ""
    cols: list[str] = []
    for r in rows:
        for k in r:
            if k not in cols:
                cols.append(k)
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=cols, extrasaction="ignore")
    w.writeheader()
    for r in rows:
        w.writerow({k: (json.dumps(v) if isinstance(v, (dict, list)) else v) for k, v in r.items()})
    return buf.getvalue()


# What `event_summary` reads. A list row needs a hundredth of the document of a large event.
SUMMARY_PARTS = ["event_id", "roi_id", "roi_name", "change_category", "category_label", "index", "first_observed_at", "last_observed_at", "onset_window", "affected_area_ha", "lifecycle_state", "review_status",
                 "confidence", "uncertainty", "centroid", "bbox", "updated_at", "forecast.status", "explanation"]


def summary_of_parts(text: str) -> dict:
    """`event_summary` of a row read with db.json_parts(..., SUMMARY_PARTS)."""
    d = dict(zip(SUMMARY_PARTS, json.loads(text)))
    return event_summary(d | {"forecast": {"status": d.pop("forecast.status")}})


def event_summary(e: dict) -> dict:
    conf = e.get("confidence") or {}
    return {
        "event_id": e["event_id"], "roi_id": e.get("roi_id"), "roi_name": e.get("roi_name"),
        "change_category": e.get("change_category"), "category_label": e.get("category_label"), "index": e.get("index"),
        "first_observed_at": e.get("first_observed_at"), "last_observed_at": e.get("last_observed_at"),
        "onset_window": e.get("onset_window"), "affected_area_ha": e.get("affected_area_ha"),
        "lifecycle_state": e.get("lifecycle_state"), "review_status": e.get("review_status"),
        "evidence_score": conf.get("evidence_score"), "supporting_detections": conf.get("supporting_detections"),
        "supporting_observation_dates": conf.get("supporting_observation_dates"),
        "uncertainty_flags": (e.get("uncertainty") or {}).get("flags", []),
        "association_ambiguity": (e.get("uncertainty") or {}).get("association_ambiguity", False),
        "detectors": conf.get("detectors") or ["index-threshold-v1"], "forecast_status": (e.get("forecast") or {}).get("status"), "explained": bool(e.get("explanation")),
        "centroid": e.get("centroid"), "bbox": e.get("bbox"), "updated_at": e.get("updated_at"),
    }


def build_outputs(investigation_id: str, run: dict, *, moderate_threshold: float | None = None,
                  palette: str = DEFAULT_PALETTE, progress=None, data_origin: str = "live") -> dict[str, Any]:
    """Write scenes, layers and exports for a finished run and return the manifest (also saved to disk)."""
    say = progress or (lambda m, f: None)
    if palette not in CHANGE_PALETTES:
        palette = DEFAULT_PALETTE
    rd = storage.run_dir(investigation_id, create=True)
    grid: Grid = run["grid"]
    params = run["params"]
    index = params["index"]
    threshold = float(params["threshold"])
    usable = run["loaded"]["usable"]
    scenes = run["loaded"]["scenes"]
    labels = _labels(usable)
    ordered = [(lbl, scenes[o.item_id]) for lbl, o in zip(labels, usable)]
    storage.write_json(rd / "grid.json", storage.grid_to_dict(grid))

    say("Saving processed observations", 0.93)
    scene_meta = []
    for i, ((lbl, sc), o) in enumerate(zip(ordered, usable)):
        fname = f"scene_{i:02d}.npz"
        storage.save_scene(rd / "scenes" / fname, sc)
        scene_meta.append({"n": i, "label": lbl, "date": o.date, "item_id": o.item_id, "file": fname,
                           "platform": o.platform, "cloud_cover_pct": o.cloud_cover_pct,
                           "roi_clear_pct": round(100 * sc["clear_fraction"], 2),
                           "true_color_available": bool(sc.get("true_color_available", sc.get("rgb") is not None))})
    storage.SCENES.put(investigation_id, [(lbl, sc) for lbl, sc in ordered])

    say("Rendering map layers", 0.95)
    indices = list(next(iter(scenes.values()))["indices"].keys()) if scenes else [index]
    extra = [i for i in indices if i != index]
    layers: dict[str, Any] = {"scenes": []}
    for meta, (lbl, sc) in zip(scene_meta, ordered):
        inside = sc["inside"]
        entry = {"label": lbl, "date": meta["date"]}
        if sc.get("rgb") is not None:
            entry["natural"] = _write_layer(rd, f"s{meta['n']:02d}_natural", sc["rgb"], grid, inside)
            entry["natural_is_true_colour"] = meta["true_color_available"]
        if sc.get("false_color") is not None:
            entry["false_colour"] = _write_layer(rd, f"s{meta['n']:02d}_false", sc["false_color"], grid, inside)
        entry["index"] = {}
        for name in indices:
            entry["index"][name] = _write_layer(rd, f"s{meta['n']:02d}_{name}", index_rgba(sc["indices"][name], sc["valid"], name), grid)
        layers["scenes"].append(entry)

    # First vs last observation: the headline comparison shown in Prototype Mode.
    (lb, sb), (la, sa) = ordered[0], ordered[-1]
    cmp = compare_two(sb, sa, grid, index=index, threshold=threshold, before_label=lb, after_label=la,
                      extra_indices=extra, sector_grid=(3, 3), moderate_threshold=moderate_threshold)
    boundaries = change_boundaries(cmp["masks"], grid, signed_delta=cmp["signed_delta"], sectors=cmp["sectors"],
                                   classes=("decrease", "increase") + (("moderate",) if moderate_threshold else ()))
    layers["overall"] = comparison_layers(rd, "overall", cmp, grid, palette)
    timeline = change_timeline(ordered, grid, index=index, threshold=threshold, sector_grid=(3, 3)) if len(ordered) >= 2 else None
    if timeline:
        n = timeline["n_periods"]
        layers["history"] = {
            "last_change": _write_layer(rd, "history_last", timeline_rgba(timeline["last_change"], n), grid),
            "first_change": _write_layer(rd, "history_first", timeline_rgba(timeline["first_change"], n), grid),
            "change_count": _write_layer(rd, "history_count", count_rgba(timeline["change_count"]), grid),
            "period_colours": ["#%02x%02x%02x" % c for c in period_palette(n)],
            "max_count": int(timeline["change_count"].max()),
        }
    insights = key_insights(cmp, boundaries, timeline)

    say("Writing exports", 0.97)
    ex = rd / "exports"
    stored = [ev for ev in (event_store.get_change_event(e["event_id"]) for e in run["events"]) if ev] if run.get("roi_id") else list(run["events"])
    obs_rows = [o.summary() for o in run["chosen"]]
    roi_info = {"name": params["roi_name"], "area_km2": area_km2(params["geometry"]), "start": params["start"], "end": params["end"]}
    imgs: dict[str, bytes] = {}
    idx_keys = [c[:-7] for c in (run["time_series"][0].keys() if run["time_series"] else []) if c.endswith("_median")]
    try:
        imgs["_timeseries"] = time_series_png(run["time_series"], idx_keys)
    except Exception:  # chart is optional in the report
        pass
    for p in run["pairs"][:6]:
        if "arrays" in p:
            tag = f"{p['before']['date']}→{p['after']['date']}"
            imgs[f"Before {p['before']['date']}"] = png_bytes(p["arrays"]["before_rgb"])
            imgs[f"After {p['after']['date']}"] = png_bytes(p["arrays"]["after_rgb"])
            imgs[f"Δ{p['index'].upper()} {tag}"] = png_bytes(p["arrays"]["diverging"])
    ctx = [{**r, "title": f"{e['event_id']} · {r['kind']} {r.get('year', '')}"} for e in stored for r in e.get("evidence_records", [])]
    found = run["found"]
    html = build_html_report(roi=roi_info, params={k: v for k, v in params.items() if k != "geometry"},
                             search_summary={"catalogue_count": found["catalogue_count"], "unique": len(found["observations"]),
                                             "processed": len(usable), "gaps": found.get("gaps_quarter", [])},
                             observations=obs_rows, time_series=run["time_series"], pairs=run["pairs"], events=stored,
                             images=imgs, context=ctx, run_id=run["run_id"])
    # v0.6.0: the A–K report (report.html) is written from the manifest below; this per-pair image report is kept as an extra.
    (ex / "report_pairs.html").write_text(html, encoding="utf-8")
    (ex / "report.html").write_text("<!DOCTYPE html><p>Report is being prepared.</p>", encoding="utf-8")
    (ex / "run.json").write_text(run_bundle(run_id=run["run_id"], investigation_id=investigation_id, params=params,
                                            observations=obs_rows, time_series=run["time_series"], pairs=run["pairs"],
                                            events=stored, processing_log=run["loaded"]["log"],
                                            overall_comparison=comparison_payload(cmp, boundaries)), encoding="utf-8")
    (ex / "events.geojson").write_text(json.dumps(event_store.events_to_geojson(stored), default=str), encoding="utf-8")
    (ex / "detections.geojson").write_text(json.dumps({"type": "FeatureCollection", "features": [
        {"type": "Feature", "id": d["detection_id"], "geometry": d["geometry"],
         "properties": {k: v for k, v in d.items() if k not in ("geometry",) and not isinstance(v, dict)}
         | {"before_date": d["before"]["date"], "after_date": d["after"]["date"]}} for d in run["detections"]]}, default=str), encoding="utf-8")
    (ex / "change_boundaries.geojson").write_text(json.dumps({"type": "FeatureCollection", "features": [
        {"type": "Feature", "id": b["id"], "geometry": b["geometry"], "properties": {k: v for k, v in b.items() if k != "geometry"}}
        for b in boundaries]}, default=str), encoding="utf-8")
    (ex / "change_classes.tif").write_bytes(geotiff_bytes(class_code_raster(cmp["masks"]), grid, nodata=0))
    (ex / "index_difference.tif").write_bytes(geotiff_bytes(np.where(cmp["masks"]["valid"], cmp["signed_delta"], np.nan).astype(np.float32), grid, nodata=float("nan")))
    (ex / "time_series.csv").write_text(_csv(run["time_series"]), encoding="utf-8")
    (ex / "observations.csv").write_text(_csv(obs_rows), encoding="utf-8")
    (ex / "events.csv").write_text(_csv([event_summary(e) for e in stored]), encoding="utf-8")
    (ex / "pairs.csv").write_text(_csv([{k: v for k, v in p.items() if k not in ("arrays", "detections")} | {
        "before": p["before"]["date"], "after": p["after"]["date"], "detections": len(p.get("detections", []))} for p in run["pairs"]]), encoding="utf-8")
    try:
        frames = [(lbl, sc["rgb"]) for lbl, sc in ordered if sc.get("rgb") is not None]
        if len(frames) >= 2:
            (ex / "timelapse.gif").write_bytes(animation_gif(frames, inside=ordered[0][1]["inside"]))
    except Exception:  # animation is optional
        pass
    from .handlers import detector_layers
    detectors = detector_layers(rd, run)
    exports = [{"key": p.name, "file": p.name, "bytes": p.stat().st_size} for p in sorted(ex.iterdir()) if p.is_file()]

    west, south, east, north = roi_bounds(params["geometry"])
    lon, lat = roi_centroid(params["geometry"])
    pairs_out = [{k: v for k, v in p.items() if k not in ("arrays", "detections")} | {"detections": len(p.get("detections", []))}
                 for p in run["pairs"]]
    manifest = {
        "investigation_id": investigation_id, "run_id": run["run_id"], "roi_id": run.get("roi_id"),
        "software": f"GeoPulse {__version__}", "data_origin": data_origin,
        "params": params, "moderate_threshold": moderate_threshold, "palette": palette, "palette_hex": palette_hex(palette),
        "roi": {"name": params["roi_name"], "geometry": params["geometry"], "area_km2": round(area_km2(params["geometry"]), 4),
                "bbox": [west, south, east, north], "centroid": [lon, lat]},
        "sensor": {"key": run["profile"].key, "display_name": run["profile"].display_name, "provider": run["profile"].provider,
                   "native_resolution_m": run["profile"].native_resolution_m},
        "grid": describe_grid(grid),
        "overview": {
            "catalogue_items": found["catalogue_count"], "unique_observations": len(found["observations"]),
            "duplicates_removed": len(found.get("removed", [])), "selected_observations": len(run["chosen"]),
            "processed_observations": len(usable),
            "excluded_observations": sum(1 for r in run["loaded"]["log"] if r.get("status") != "loaded"),
            "first_date": usable[0].date, "last_date": usable[-1].date,
            "latest_catalogue_date": max((o.date for o in found["observations"]), default=None),
            "pairs": len(run["pairs"]), "detections": len(run["detections"]), "detections_linked": len(run["association"].get("linked", [])),
            "events_merged": len(run["association"].get("merges", [])), "events_split": len(run["association"].get("demerges", [])),
            "events_created": len(run["association"]["created"]), "events_updated": len(run["association"]["updated"]),
            "events_total": len(stored), "analysed_area_ha": cmp["summary"]["roi_area_ha"],
            "comparable_pct_of_roi": cmp["summary"]["comparable_pct_of_roi"], "gaps_quarter": found.get("gaps_quarter", []),
            "truncated": found.get("truncated", False),
            "data_quality": _quality(cmp["summary"], usable, run["loaded"]["log"], found),
        },
        "indices": indices, "index": index, "threshold": threshold,
        "index_display": {k: list(INDEX_DISPLAY[k][:2]) + [INDEX_DISPLAY[k][2]] for k in indices if k in INDEX_DISPLAY},
        "index_labels": {k: INDEX_DEFINITIONS[k]["label"] for k in indices},
        "scenes": scene_meta, "layers": layers, "detectors": detectors,
        "overall": comparison_payload(cmp, boundaries) | {"before": lb, "after": la},
        "insights": insights,
        "history": None if not timeline else {"periods": timeline["periods"], "summary": timeline["summary"],
                                              "labels": timeline["labels"], "sector_periods": timeline["sector_periods"]},
        "time_series": run["time_series"], "pairs": pairs_out,
        "observation_timeline": observation_timeline(found, run["chosen"], usable, run["loaded"]["log"]),
        "processing_log": run["loaded"]["log"],
        "association_decisions": run["association"]["decisions"],
        "events": [event_summary(e) for e in stored],
        "detections_count_by_pair": [{"before": p["before"]["date"], "after": p["after"]["date"], "detections": len(p.get("detections", []))} for p in run["pairs"]],
        "exports": exports,
    }
    storage.write_json(rd / "manifest.json", manifest)
    from .report_v2 import build_report
    report = build_report(rd, manifest)
    (ex / "report.html").write_text(report, encoding="utf-8")
    for e in manifest["exports"]:
        if e["file"] == "report.html":
            e["bytes"] = (ex / "report.html").stat().st_size
    storage.write_json(rd / "manifest.json", manifest)
    return manifest


def _quality(summary: dict, usable, log: list[dict], found: dict) -> dict:
    """Plain data-quality status built from computed values only. Rule documented in INPUT_OUTPUT_REFERENCE.md."""
    notes = []
    comparable = summary.get("comparable_pct_of_roi", 0.0)
    if comparable < 50:
        notes.append(f"Only {comparable:.0f}% of the area was clear on both the first and last date.")
    failed = [r for r in log if r.get("status") == "failed"]
    excluded = [r for r in log if r.get("status") == "excluded_low_clear_fraction"]
    if failed:
        notes.append(f"{len(failed)} observation(s) could not be read.")
    if excluded:
        notes.append(f"{len(excluded)} observation(s) were too cloudy over the area and were skipped.")
    if found.get("truncated"):
        notes.append("The catalogue returned more items than the search limit; the list was truncated.")
    if found.get("gaps_quarter"):
        notes.append(f"{len(found['gaps_quarter'])} quarter(s) had no observation in the catalogue.")
    level = "good" if comparable >= 80 and not failed else ("limited" if comparable >= 50 else "poor")
    return {"level": level, "notes": notes, "rule": "good: ≥80% of the area comparable on the first and last date and no failed reads; "
            "limited: 50–80%; poor: <50%."}


def compare_any(investigation_id: str, manifest: dict, before: str, after: str, *, index: str | None = None,
                threshold: float | None = None, moderate_threshold: float | None = None, sectors: int = 3,
                palette: str | None = None) -> dict:
    """Advanced Workspace: compare any two processed dates with any threshold (same functions as the headline result)."""
    grid = storage.grid_from_dict(storage.read_json(storage.run_dir(investigation_id) / "grid.json"))
    scenes = dict(storage.SCENES.get(investigation_id, manifest))
    if before not in scenes or after not in scenes:
        raise KeyError("Unknown date label. Use labels from the run's scene list.")
    index = index or manifest["index"]
    threshold = float(threshold if threshold is not None else manifest["threshold"])
    palette = palette if palette in CHANGE_PALETTES else manifest.get("palette", DEFAULT_PALETTE)
    if index not in scenes[before]["indices"]:
        raise ValueError(f"{index.upper()} was not computed in this run.")
    extra = [k for k in scenes[before]["indices"] if k != index]
    cmp = compare_two(scenes[before], scenes[after], grid, index=index, threshold=threshold, before_label=before, after_label=after,
                      extra_indices=extra, sector_grid=(sectors, sectors), moderate_threshold=moderate_threshold)
    boundaries = change_boundaries(cmp["masks"], grid, signed_delta=cmp["signed_delta"], sectors=cmp["sectors"],
                                   classes=("decrease", "increase") + (("moderate",) if moderate_threshold else ()))
    key = hashlib.sha1(json.dumps([before, after, index, threshold, moderate_threshold, palette]).encode(), usedforsecurity=False).hexdigest()[:12]
    rd = storage.run_dir(investigation_id)
    layers = comparison_layers(rd, f"cmp_{key}", cmp, grid, palette)
    return comparison_payload(cmp, boundaries) | {"before": before, "after": after, "layers": layers,
                                                   "palette_hex": palette_hex(palette), "insights": key_insights(cmp, boundaries)}


def history_any(investigation_id: str, manifest: dict, *, index: str | None = None, threshold: float | None = None,
                sectors: int = 3) -> dict:
    grid = storage.grid_from_dict(storage.read_json(storage.run_dir(investigation_id) / "grid.json"))
    scenes = storage.SCENES.get(investigation_id, manifest)
    index = index or manifest["index"]
    threshold = float(threshold if threshold is not None else manifest["threshold"])
    tl = change_timeline(scenes, grid, index=index, threshold=threshold, sector_grid=(sectors, sectors))
    key = hashlib.sha1(json.dumps([index, threshold, sectors]).encode(), usedforsecurity=False).hexdigest()[:12]
    rd = storage.run_dir(investigation_id)
    n = tl["n_periods"]
    return {"periods": tl["periods"], "summary": tl["summary"], "labels": tl["labels"], "sector_periods": tl["sector_periods"],
            "layers": {"last_change": _write_layer(rd, f"hist_{key}_last", timeline_rgba(tl["last_change"], n), grid),
                       "first_change": _write_layer(rd, f"hist_{key}_first", timeline_rgba(tl["first_change"], n), grid),
                       "change_count": _write_layer(rd, f"hist_{key}_count", count_rgba(tl["change_count"]), grid)},
            "period_colours": ["#%02x%02x%02x" % c for c in period_palette(n)], "max_count": int(tl["change_count"].max())}
