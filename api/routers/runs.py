"""Analysis runs (background jobs around `workflow.run_investigation`) and everything read from a run:
comparison, map layers, point inspection, timelines, regions, animation and exports."""
from __future__ import annotations

import csv
import io
import json
from datetime import date

from fastapi import APIRouter, HTTPException, Query, Response

from terramind import event_store
from terramind.comparison import (animation_gif, class_rgba, count_rgba, difference_rgba, inspect_point, intensity_rgba,
                                  palette_hex, period_palette, sector_polygon, timeline_rgba)
from terramind.geo import area_km2
from terramind.legends import change_legend_html
from terramind.reporting import build_html_report, run_bundle
from terramind.sensors import get_profile
from terramind.visualization import geotiff_bytes, png_bytes, time_series_png
from terramind.workflow import InvestigationParams, run_investigation

from .. import layers as L
from .. import runview as V
from ..schemas import RunIn
from ..serialize import jsonable, observation
from ..state import get_state
from ..store import fingerprint
from .search import get_search

router = APIRouter(prefix="/runs", tags=["analysis"])

GRIDS = {"3x3": (3, 3), "5x5": (5, 5)}


def _grid(g: str) -> tuple[int, int]:
    if g not in GRIDS:
        raise HTTPException(422, "grid must be 3x3 or 5x5")
    return GRIDS[g]


@router.post("", status_code=202)
def start_run(body: RunIn) -> dict:
    rec = get_search(body.search_id)
    p0: InvestigationParams = rec["params"]
    st = get_state()
    profile = get_profile(p0.sensor)
    if body.index not in profile.supported_indices:
        raise HTTPException(422, f"{body.index.upper()} is not supported by {profile.display_name}.")
    known = {o.item_id for o in rec["found"]["observations"]}
    unknown = [i for i in body.selected_ids if i not in known]
    if unknown:
        raise HTTPException(422, f"Selected images are not part of search {body.search_id}: {unknown[:5]}")
    params = InvestigationParams(
        p0.roi_name, p0.geometry, p0.start, p0.end, sensor=p0.sensor, max_cloud=p0.max_cloud,
        strategy=body.strategy, max_observations=body.max_observations, season_months=body.season_months,
        index=body.index, extra_indices=[i for i in body.extra_indices if i in profile.supported_indices and i != body.index],
        threshold=body.threshold, resolution_m=body.resolution_m, pair_mode=body.pair_mode, min_pixels=body.min_pixels,
        min_clear_fraction=body.min_clear_fraction, max_grid_dimension=st.settings.core.max_grid_dimension,
        max_roi_km2=st.settings.core.max_roi_km2)
    key = fingerprint({"search": rec["key"], "ids": sorted(body.selected_ids), **body.model_dump(exclude={"force", "search_id", "selected_ids"})})
    found = rec["found"]
    ids = list(body.selected_ids)

    # Loaders are only injected by offline tests (local synthetic rasters); normal runs read the provider's COGs / S3.
    loaders = {k: st.extra[k] for k in ("item_loader", "same_day_loader") if k in st.extra}

    def work(progress):
        return run_investigation(params, discovered=found, selected_ids=ids, progress=progress, **loaders)

    job, created = st.jobs.submit("run", key, work, force=body.force, summarize=V.run_summary,
                                  meta={"area_name": p0.roi_name, "search_id": body.search_id})
    return {**job.public(), "run_id": job.job_id, "created": created}


@router.get("")
def list_runs() -> dict:
    st = get_state()
    mem = [{**j.public(), "run_id": j.job_id} for j in st.jobs.jobs.values() if j.kind == "run"]
    stored = event_store.list_runs()
    return {"in_memory": mem, "stored": jsonable(stored),
            "note": "Stored runs keep parameters, observations and summaries only; maps need the run in memory."}


@router.get("/{run_id}")
def run_status(run_id: str) -> dict:
    job = get_state().jobs.get(run_id)
    if job is None or job.kind != "run":
        raise HTTPException(404, f"Unknown run '{run_id}'.")
    return {**job.public(), "run_id": run_id}


@router.get("/{run_id}/result")
def run_result(run_id: str) -> dict:
    run = V.get_run(run_id)
    pairs = [{k: v for k, v in p.items() if k != "arrays"} for p in run["pairs"]]
    return {
        **V.run_summary(run), "workflow_run_id": run["run_id"], "params": jsonable({k: v for k, v in run["params"].items()}),
        "chosen": [observation(o) for o in run["chosen"]], "usable": [observation(o) for o in run["loaded"]["usable"]],
        "time_series": jsonable(run["time_series"]), "pairs": jsonable(pairs), "processing_log": jsonable(run["loaded"]["log"]),
        "observation_timeline": jsonable(V.obs_timeline(run)), "events": jsonable(run["events"]),
        "association": {"created": run["association"]["created"], "updated": run["association"]["updated"]},
        "search_summary": {"catalogue_count": run["found"]["catalogue_count"], "unique": len(run["found"]["observations"]),
                           "gaps_quarter": run["found"].get("gaps_quarter", [])},
    }


@router.get("/{run_id}/compare")
def compare(run_id: str, a: str, b: str, index: str | None = None, threshold: float | None = Query(None, gt=0, le=1),
            moderate: float | None = Query(None, gt=0, lt=1), grid: str = "3x3", palette: str | None = None,
            show_unchanged: bool = False, min_patch: int = Query(6, ge=1, le=500), insights: bool = True) -> dict:
    run = V.get_run(run_id)
    index = index or run["params"]["index"]
    thr = float(threshold if threshold is not None else run["params"]["threshold"])
    cmp = V.comparison(run, a, b, index, thr, moderate, _grid(grid))
    polys = V.boundaries(run, cmp, min_patch)
    tl = V.timeline(run, index, thr, _grid(grid)) if insights else None
    pal = palette_hex(V.palette_name(palette))
    sectors = [{**{k: v for k, v in s.items() if k != "window"}, "geometry": sector_polygon(run["grid"], s["window"])} for s in cmp["sectors"]]
    return {"summary": jsonable(cmp["summary"]), "classes": jsonable(cmp["classes"]), "histogram": jsonable(cmp["histogram"]),
            "per_index": jsonable(cmp["per_index"]), "findings": cmp["findings"], "sectors": jsonable(sectors),
            "key_insights": V.insights(cmp, polys, tl) if insights else [], "boundaries": jsonable(polys),
            "legend": {"palette": pal, "html": change_legend_html(pal, index=index, threshold=thr, moderate_threshold=moderate,
                                                                   show_unchanged=show_unchanged, summary=cmp["summary"], period=f"{a} → {b}")},
            "vmax": round(max(0.3, thr * 2.5), 2)}


def _build_layer(run: dict, kind: str, q: dict) -> tuple:
    grid = run["grid"]
    index = q.get("index") or run["params"]["index"]
    thr = float(q.get("threshold") or run["params"]["threshold"])
    moderate = q.get("moderate")
    pal_name = V.palette_name(q.get("palette"))
    if kind in ("true_color", "false_color", "index"):
        if not q.get("date"):
            raise HTTPException(422, "date is required")
        img, valid = V.scene_image(V.scene_for(run, q["date"]), kind, index)
        return img, valid
    if kind == "change_since_previous":
        labels, _, by_date = V.sequence(run)
        d = q.get("date")
        ref = q.get("ref")
        if d not in labels:
            raise HTTPException(404, "date must be a processed date of this run")
        if ref is None:
            i = labels.index(d)
            if i == 0:
                raise HTTPException(422, "The first date has no previous date to compare with.")
            ref = labels[i - 1]
        cmp = V.comparison(run, ref, d, index, thr, moderate, (3, 3))
        return class_rgba(cmp["masks"], palette=pal_name, show_unchanged=bool(q.get("show_unchanged"))), None
    if kind in ("classes", "difference", "intensity"):
        if not (q.get("a") and q.get("b")):
            raise HTTPException(422, "a and b are required")
        cmp = V.comparison(run, q["a"], q["b"], index, thr, moderate, _grid(q.get("grid") or "3x3"))
        vmax = round(max(0.3, thr * 2.5), 2)
        if kind == "classes":
            return class_rgba(cmp["masks"], palette=pal_name, show_unchanged=bool(q.get("show_unchanged"))), None
        if kind == "difference":
            return difference_rgba(cmp["signed_delta"], cmp["masks"]["valid"], vmax=vmax, inside=cmp["masks"]["inside"]), None
        return intensity_rgba(cmp["signed_delta"], cmp["masks"]["valid"], vmax=vmax, min_abs=moderate or 0.0), None
    if kind in ("when_last", "when_first", "change_count"):
        tl = V.timeline(run, index, thr, (3, 3))
        if kind == "change_count":
            return count_rgba(tl["change_count"]), None
        return timeline_rgba(tl["last_change" if kind == "when_last" else "first_change"], tl["n_periods"]), None
    raise HTTPException(404, f"Unknown layer kind '{kind}'.")


LAYER_KINDS = ["true_color", "false_color", "index", "change_since_previous", "classes", "difference", "intensity",
               "when_last", "when_first", "change_count"]


def _layer(run_id: str, kind: str, q: dict) -> dict:
    st = get_state()
    ck = repr((run_id, kind, sorted((k, v) for k, v in q.items() if v is not None)))
    hit = st.layer_cache.get(ck)
    if hit is None:
        run = V.get_run(run_id)
        arr, valid = _build_layer(run, kind, q)
        hit = L.overlay(arr, run["grid"], valid)
        st.layer_cache.put(ck, hit)
    return hit


def _q(date_: str | None, ref: str | None, a: str | None, b: str | None, index: str | None, threshold: float | None,
       moderate: float | None, palette: str | None, show_unchanged: bool, grid: str | None) -> dict:
    return {"date": date_, "ref": ref, "a": a, "b": b, "index": index, "threshold": threshold, "moderate": moderate,
            "palette": palette, "show_unchanged": show_unchanged or None, "grid": grid}


@router.get("/{run_id}/layers/{kind}.png", responses={200: {"content": {"image/png": {}}}})
def layer_png(run_id: str, kind: str, date: str | None = None, ref: str | None = None, a: str | None = None, b: str | None = None,
              index: str | None = None, threshold: float | None = None, moderate: float | None = None, palette: str | None = None,
              show_unchanged: bool = False, grid: str | None = None) -> Response:
    lay = _layer(run_id, kind, _q(date, ref, a, b, index, threshold, moderate, palette, show_unchanged, grid))
    return Response(lay["png"], media_type="image/png", headers={
        "X-TerraMind-Bounds": ",".join(f"{v:.8f}" for v in lay["bounds"]), "Cache-Control": "private, max-age=3600"})


@router.get("/{run_id}/layers/{kind}")
def layer_meta(run_id: str, kind: str, date: str | None = None, ref: str | None = None, a: str | None = None, b: str | None = None,
               index: str | None = None, threshold: float | None = None, moderate: float | None = None, palette: str | None = None,
               show_unchanged: bool = False, grid: str | None = None) -> dict:
    lay = _layer(run_id, kind, _q(date, ref, a, b, index, threshold, moderate, palette, show_unchanged, grid))
    return {k: v for k, v in lay.items() if k != "png"}


@router.get("/{run_id}/inspect")
def inspect(run_id: str, lat: float = Query(..., ge=-90, le=90), lon: float = Query(..., ge=-180, le=180),
            a: str | None = None, b: str | None = None, index: str | None = None, threshold: float | None = None,
            moderate: float | None = None, place_name: bool = True) -> dict:
    run = V.get_run(run_id)
    labels, seq, _ = V.sequence(run)
    index = index or run["params"]["index"]
    thr = float(threshold if threshold is not None else run["params"]["threshold"])
    a = a or labels[0]
    b = b or labels[-1]
    cmp = V.comparison(run, a, b, index, thr, moderate, (3, 3))
    info = inspect_point(lat, lon, seq, run["grid"], index=index, threshold=thr, moderate_threshold=moderate,
                         before_label=a, after_label=b, sectors=cmp["sectors"])
    place = None
    if place_name and info.get("status") != "outside_grid":
        from terramind.place_names import reverse_geocode

        place = reverse_geocode(lat, lon)
    return {"inspection": jsonable(info), "place": place}


@router.get("/{run_id}/timeline")
def timeline(run_id: str, index: str | None = None, threshold: float | None = None, grid: str = "3x3") -> dict:
    run = V.get_run(run_id)
    index = index or run["params"]["index"]
    thr = float(threshold if threshold is not None else run["params"]["threshold"])
    tl = V.timeline(run, index, thr, _grid(grid))
    to_hex = lambda c: "#{:02x}{:02x}{:02x}".format(*c)  # noqa: E731
    return {"labels": tl["labels"], "periods": jsonable(tl["periods"]), "n_periods": tl["n_periods"], "summary": tl["summary"],
            "sector_periods": jsonable(tl["sector_periods"]), "period_colours": [to_hex(c) for c in period_palette(tl["n_periods"])],
            "max_change_count": int(tl["change_count"].max()) if tl["n_periods"] else 0,
            "observation_timeline": jsonable(V.obs_timeline(run))}


@router.get("/{run_id}/regions")
def regions(run_id: str, a: str, b: str, index: str | None = None, threshold: float | None = None, moderate: float | None = None,
            grid: str = "3x3") -> dict:
    run = V.get_run(run_id)
    index = index or run["params"]["index"]
    thr = float(threshold if threshold is not None else run["params"]["threshold"])
    cmp = V.comparison(run, a, b, index, thr, moderate, _grid(grid))
    tl = V.timeline(run, index, thr, _grid(grid))
    regs = [{**{k: v for k, v in s.items() if k != "window"}, "geometry": sector_polygon(run["grid"], s["window"])} for s in cmp["sectors"]]
    return {"grid": grid, "regions": jsonable(regs), "sector_periods": jsonable(tl["sector_periods"])}


@router.get("/{run_id}/animation.gif", responses={200: {"content": {"image/gif": {}}}})
def animation(run_id: str, layer: str = Query("true_color", pattern="^(true_color|false_color)$"), seconds: float = Query(1.0, ge=0.2, le=5),
              overlay_change: bool = True, index: str | None = None, threshold: float | None = None, moderate: float | None = None,
              palette: str | None = None) -> Response:
    run = V.get_run(run_id)
    labels, seq, _ = V.sequence(run)
    index = index or run["params"]["index"]
    thr = float(threshold if threshold is not None else run["params"]["threshold"])
    pal = V.palette_name(palette)
    frames, overlays = [], []
    for i, (lbl, sc) in enumerate(seq):
        img = sc["rgb"] if layer == "true_color" else (sc.get("false_color") if sc.get("false_color") is not None else sc["rgb"])
        frames.append((lbl, img))
        ov = None
        if overlay_change and i > 0:
            try:
                ov = class_rgba(V.comparison(run, labels[i - 1], lbl, index, thr, moderate, (3, 3))["masks"], palette=pal)
            except HTTPException:
                ov = None
        overlays.append(ov)
    gif = animation_gif(frames, inside=seq[0][1]["inside"], duration_ms=int(seconds * 1000), overlays=overlays)
    return Response(gif, media_type="image/gif", headers={"Content-Disposition": f'inline; filename="terramind_timeline_{run_id}.gif"'})


# ------------------------------------------------------------------------------------------------ exports
def _stored_events(run: dict) -> list[dict]:
    return [ev for ev in (event_store.get_change_event(e["event_id"]) for e in run["events"]) if ev]


@router.get("/{run_id}/export/report.html", responses={200: {"content": {"text/html": {}}}})
def export_report(run_id: str) -> Response:
    """Same report as the Streamlit Reports tab (`reporting.build_html_report`)."""
    run = V.get_run(run_id)
    roi_info = {"name": run["params"]["roi_name"], "area_km2": area_km2(run["params"]["geometry"]),
                "start": run["params"]["start"], "end": run["params"]["end"]}
    imgs = {}
    try:
        idx_keys = [c.replace("_median", "") for c in (run["time_series"][0].keys() if run["time_series"] else []) if c.endswith("_median")]
        imgs["_timeseries"] = time_series_png(run["time_series"], idx_keys)
    except Exception:
        pass
    for p in run["pairs"][:6]:
        if "arrays" in p:
            tag = f"{p['before']['date']}→{p['after']['date']}"
            imgs[f"Before {p['before']['date']}"] = png_bytes(p["arrays"]["before_rgb"])
            imgs[f"After {p['after']['date']}"] = png_bytes(p["arrays"]["after_rgb"])
            imgs[f"Δ{p['index'].upper()} {tag}"] = png_bytes(p["arrays"]["diverging"])
    stored = _stored_events(run)
    ctx = [{**r, "title": f"{e['event_id']} · {r['kind']} {r.get('year', '')}"} for e in stored for r in e.get("evidence_records", [])]
    html_doc = build_html_report(
        roi=roi_info, params={k: v for k, v in run["params"].items() if k != "geometry"},
        search_summary={"catalogue_count": run["found"]["catalogue_count"], "unique": len(run["found"]["observations"]),
                        "processed": len(run["loaded"]["usable"]), "gaps": run["found"].get("gaps_quarter", [])},
        observations=[o.summary() for o in run["chosen"]], time_series=run["time_series"], pairs=run["pairs"], events=stored,
        images=imgs, context=ctx, run_id=run["run_id"])
    return Response(html_doc, media_type="text/html",
                    headers={"Content-Disposition": f'attachment; filename="terramind_report_{run["run_id"]}.html"'})


@router.get("/{run_id}/export/run.json")
def export_run_json(run_id: str) -> Response:
    run = V.get_run(run_id)
    body = run_bundle(run_id=run["run_id"], params=run["params"], observations=[o.summary() for o in run["chosen"]],
                      time_series=run["time_series"], pairs=run["pairs"], events=_stored_events(run), processing_log=run["loaded"]["log"])
    return Response(body, media_type="application/json",
                    headers={"Content-Disposition": f'attachment; filename="terramind_run_{run["run_id"]}.json"'})


@router.get("/{run_id}/export/events.geojson")
def export_events(run_id: str) -> Response:
    run = V.get_run(run_id)
    body = json.dumps(event_store.events_to_geojson(_stored_events(run)), default=str)
    return Response(body, media_type="application/geo+json",
                    headers={"Content-Disposition": f'attachment; filename="terramind_events_{run["run_id"]}.geojson"'})


@router.get("/{run_id}/export/classes.tif")
def export_classes(run_id: str, a: str, b: str, index: str | None = None, threshold: float | None = None,
                   moderate: float | None = None) -> Response:
    """Class GeoTIFF on the analysis grid, same coding as the Streamlit statistics download
    (0 no data / outside area, 1 stable, 2 decreased, 3 increased, 4 moderate)."""
    run = V.get_run(run_id)
    index = index or run["params"]["index"]
    thr = float(threshold if threshold is not None else run["params"]["threshold"])
    cmp = V.comparison(run, a, b, index, thr, moderate, (3, 3))
    from ..exports import class_codes

    codes = class_codes(cmp["masks"])
    return Response(geotiff_bytes(codes, run["grid"], nodata=None), media_type="image/tiff",
                    headers={"Content-Disposition": f'attachment; filename="terramind_classes_{index}_{a}_{b}.tif"'})


@router.get("/{run_id}/export/regions.csv")
def export_regions(run_id: str, a: str, b: str, index: str | None = None, threshold: float | None = None,
                   moderate: float | None = None, grid: str = "3x3") -> Response:
    run = V.get_run(run_id)
    index = index or run["params"]["index"]
    thr = float(threshold if threshold is not None else run["params"]["threshold"])
    cmp = V.comparison(run, a, b, index, thr, moderate, _grid(grid))
    rows = [{k: v for k, v in s.items() if k != "window"} for s in cmp["sectors"]]
    buf = io.StringIO()
    if rows:
        w = csv.DictWriter(buf, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    return Response(buf.getvalue(), media_type="text/csv",
                    headers={"Content-Disposition": f'attachment; filename="terramind_regions_{index}_{a}_{b}.csv"'})


@router.get("/{run_id}/export/boundaries.geojson")
def export_boundaries(run_id: str, a: str, b: str, index: str | None = None, threshold: float | None = None,
                      moderate: float | None = None, min_patch: int = 6) -> Response:
    run = V.get_run(run_id)
    index = index or run["params"]["index"]
    thr = float(threshold if threshold is not None else run["params"]["threshold"])
    cmp = V.comparison(run, a, b, index, thr, moderate, (3, 3))
    polys = V.boundaries(run, cmp, min_patch)
    fc = {"type": "FeatureCollection", "features": [{"type": "Feature", "geometry": p["geometry"],
                                                       "properties": {k: v for k, v in p.items() if k != "geometry"}} for p in polys]}
    return Response(json.dumps(jsonable(fc)), media_type="application/geo+json",
                    headers={"Content-Disposition": f'attachment; filename="terramind_boundaries_{index}_{a}_{b}.geojson"'})


@router.get("/{run_id}/export/compare.json")
def export_compare_json(run_id: str, a: str, b: str, index: str | None = None, threshold: float | None = None,
                        moderate: float | None = None, grid: str = "3x3") -> Response:
    """Same content as the Streamlit 'Statistics (JSON)' download."""
    run = V.get_run(run_id)
    index = index or run["params"]["index"]
    thr = float(threshold if threshold is not None else run["params"]["threshold"])
    cmp = V.comparison(run, a, b, index, thr, moderate, _grid(grid))
    export = {k: v for k, v in cmp.items() if k not in ("masks", "signed_delta", "diverging")}
    return Response(json.dumps(export, indent=2, default=str), media_type="application/json",
                    headers={"Content-Disposition": f'attachment; filename="terramind_compare_{a}_{b}_{index}.json"'})


# ---------------------------------------------------------------- per-pair inspection (Streamlit "Inspect comparison")
PAIR_LAYERS = ("before_rgb", "after_rgb", "before_false", "after_false", "diverging", "changed_mask")


def _pair(run: dict, i: int) -> dict:
    if not 0 <= i < len(run["pairs"]):
        raise HTTPException(404, "Unknown pair index for this run.")
    p = run["pairs"][i]
    if "arrays" not in p:
        raise HTTPException(422, f"This comparison has no images: {p.get('error', 'not computed')}")
    return p


def _pair_layer(run_id: str, i: int, kind: str) -> dict:
    if kind not in PAIR_LAYERS:
        raise HTTPException(404, f"Unknown pair layer '{kind}'. Known: {list(PAIR_LAYERS)}")
    st = get_state()
    ck = repr((run_id, "pair", i, kind))
    hit = st.layer_cache.get(ck)
    if hit is None:
        from terramind.visualization import mask_to_rgba

        run = V.get_run(run_id)
        arr = _pair(run, i)["arrays"]
        img = mask_to_rgba(arr["changed_mask"], (230, 30, 30), 160) if kind == "changed_mask" else arr[kind]
        hit = L.overlay(img, run["grid"], None)
        st.layer_cache.put(ck, hit)
    return hit


@router.get("/{run_id}/pairs/{i}/layers/{kind}.png", responses={200: {"content": {"image/png": {}}}})
def pair_layer_png(run_id: str, i: int, kind: str) -> Response:
    lay = _pair_layer(run_id, i, kind)
    return Response(lay["png"], media_type="image/png", headers={"Cache-Control": "private, max-age=3600"})


@router.get("/{run_id}/pairs/{i}/layers/{kind}")
def pair_layer_meta(run_id: str, i: int, kind: str) -> dict:
    return {k: v for k, v in _pair_layer(run_id, i, kind).items() if k != "png"}


@router.get("/{run_id}/pairs/{i}/mask.tif", responses={200: {"content": {"image/tiff": {}}}})
def pair_mask(run_id: str, i: int) -> Response:
    run = V.get_run(run_id)
    p = _pair(run, i)
    data = geotiff_bytes(p["arrays"]["changed_mask"].astype("uint8"), run["grid"], nodata=None)
    return Response(data, media_type="image/tiff", headers={
        "Content-Disposition": f'attachment; filename="terramind_change_{p["before"]["date"]}_{p["after"]["date"]}.tif"'})


@router.get("/{run_id}/pairs/{i}/detections.geojson")
def pair_detections(run_id: str, i: int) -> Response:
    run = V.get_run(run_id)
    if not 0 <= i < len(run["pairs"]):
        raise HTTPException(404, "Unknown pair index for this run.")
    p = run["pairs"][i]
    fc = {"type": "FeatureCollection", "features": [
        {"type": "Feature", "geometry": d["geometry"], "properties": {k: v for k, v in d.items() if k != "geometry"}} for d in p.get("detections", [])]}
    return Response(json.dumps(fc, default=str), media_type="application/geo+json",
                    headers={"Content-Disposition": 'attachment; filename="terramind_detections.geojson"'})


# ---------------------------------------------------------------- data sources & methods (Streamlit results section 6)
@router.get("/{run_id}/methods")
def methods(run_id: str, a: str | None = None, b: str | None = None, index: str | None = None, threshold: float | None = None,
            moderate: float | None = None, grid: str = "3x3", min_patch: int = Query(6, ge=1, le=500)) -> dict:
    """Same content as the Streamlit "Data Sources & Methods" section (results_view.py), as structured data."""
    from terramind.legends import index_help
    from terramind.sensors import INDEX_DEFINITIONS
    from terramind.stac_service import STAC_URL

    run = V.get_run(run_id)
    labels, _, _ = V.sequence(run)
    index = index or run["params"]["index"]
    thr = float(threshold if threshold is not None else run["params"]["threshold"])
    a, b = a or labels[0], b or labels[-1]
    g = run["grid"]
    sg = _grid(grid)
    profile = get_profile(run["params"]["sensor"])
    stac_url = STAC_URL
    if profile.provider == "copernicus-dataspace":
        from terramind.copernicus_service import STAC_URL as stac_url  # noqa: N811
    cmp = V.comparison(run, a, b, index, thr, moderate, sg)
    usable = run["loaded"]["usable"]
    idx_opts = [run["params"]["index"], *run["params"].get("extra_indices", [])]
    cl = INDEX_DEFINITIONS[index]["label"]
    mod = f"; moderate: {moderate:g} ≤ |Δ| < {thr:g}" if moderate is not None else ""
    return {
        "data_sources": [
            {"item": "Satellite images", "value": f"{profile.display_name} ({profile.collection})"},
            {"item": "Provider / catalogue", "value": f"{profile.provider} · {stac_url}"},
            {"item": "Access / licence", "value": f"{profile.access} · {profile.license or 'see provider terms'}"},
            {"item": "Image resolution", "value": f"{profile.native_resolution_m:g} m per pixel"},
            {"item": "Cloud / quality mask", "value": profile.mask_method},
            {"item": "Basemaps", "value": "OpenStreetMap tiles (or Cesium ion imagery if a token is set); Esri World Imagery (display only, not analysed)"},
            {"item": "Place names", "value": "OpenStreetMap Nominatim (search on Enter, reverse lookup on click; cached, ≤ 1 request/s)"},
        ],
        "images_used": [{"date": o.date, "platform": o.platform, "cloud_cover_pct": o.cloud_cover_pct, "tile_id": o.tile_id,
                         "processing_baseline": o.processing_baseline, "item_id": o.item_id,
                         "status": "used" if o in usable else o.processing_status} for o in run["chosen"]],
        "settings": [{"parameter": k, "value": str(v)} for k, v in run["params"].items() if k != "geometry"] + [
            {"parameter": "analysis grid", "value": f"{g.width} × {g.height} cells, {g.resolution_m:.2f} m, {g.crs}"},
            {"parameter": "comparison shown", "value": f"{a} → {b}, {cl}, significant |Δ| ≥ {thr:g}" + (f", moderate |Δ| ≥ {moderate:g}" if moderate is not None else "")}],
        "method": [
            "Search. STAC catalogue search for the selected area and dates with a cloud-coverage limit; duplicates removed; images picked with the chosen strategy.",
            f"Load. For each date the needed bands are read from cloud-optimised files and warped to one common grid ({g.crs}, {g.resolution_m:.1f} m), so every date is "
            "pixel-aligned. Reflectance uses the provider's scale and offset (Sentinel-2 baseline ≥ 04.00: −1000 DN offset).",
            f"Mask. Cloud, cloud shadow, snow and nodata pixels are removed with the {profile.mask_method} quality layer. Images with too few cloud-free pixels in the area are skipped.",
            "Indices. " + " ".join(f"{d['label']} ({d['description']}): {index_help(k)}" for k, d in INDEX_DEFINITIONS.items() if k in idx_opts),
            f"Change. Δ = index(later) − index(earlier) per pixel, only where both dates are cloud-free. Decreased: Δ ≤ −{thr:g}; increased: Δ ≥ +{thr:g}{mod}; "
            "otherwise stable. Pixels hidden by cloud on either date are no data, never counted as stable.",
            f"Areas and percentages. Area = pixel count × {g.pixel_area_m2:.1f} m² on the UTM grid. \"% of area compared\" divides by the area cloud-free on both dates; "
            "\"% of total area\" divides by the whole selected area. Percent change of an index value is not reported when the earlier value is near zero.",
            f"Area parts and outlines. The area's bounding box is split into {sg[0]} × {sg[1]} parts. Change outlines are the edges of connected changed pixels "
            f"(8-connected, patches under {min_patch} pixels removed for drawing; they still count in the statistics).",
        ],
        "limitations": [
            "Index change is evidence of a surface change, not proof of a land-use transition or its cause. Season (phenology), irrigation, residual cloud or haze, "
            "illumination and small mis-registration can produce change. Prefer same-season dates.",
            "Thresholds are user settings, not calibrated against field data; there is no accuracy figure for these maps.",
            f"{cmp['summary']['not_comparable_pct_of_roi']:.1f}% of the area had no data for the selected pair; results describe only the compared part.",
            f"Analysis cell: {g.resolution_m:.1f} m. Objects smaller than a few cells cannot be resolved.",
            f"Missing periods: {', '.join(run['found'].get('gaps_quarter') or []) or 'none at quarter level'}.",
        ],
    }
