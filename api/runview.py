"""Read helpers over a completed run (the dict returned by `workflow.run_investigation`).

Everything here calls the existing comparison / visualization functions with the run's own rasters,
mirroring what `terramind/results_view.py` does for the Streamlit app.
"""
from __future__ import annotations

from typing import Any

import numpy as np
from fastapi import HTTPException

from terramind.comparison import (CHANGE_PALETTES, DEFAULT_PALETTE, change_boundaries, change_timeline, compare_two,
                                  key_insights, observation_timeline)
from terramind.visualization import index_rgba

from .state import get_state


def get_run(run_id: str) -> dict:
    st = get_state()
    job = st.jobs.get(run_id)
    if job is None or job.kind != "run":
        raise HTTPException(404, f"Unknown run '{run_id}'.")
    if job.status in ("queued", "running"):
        raise HTTPException(409, f"Run {run_id} is still {job.status}: {job.message}")
    if job.status == "failed":
        raise HTTPException(422, f"Run {run_id} failed: {job.error}")
    res = st.jobs.result(run_id)
    if res is None:
        raise HTTPException(410, f"Run {run_id} is no longer in memory (evicted or API restarted). Run the analysis again.")
    return res


def sequence(run: dict) -> tuple[list[str], list[tuple[str, dict]], dict[str, dict]]:
    usable = run["loaded"]["usable"]
    scenes = run["loaded"]["scenes"]
    labels = [o.date for o in usable]
    seq = [(o.date, scenes[o.item_id]) for o in usable]
    return labels, seq, {o.date: scenes[o.item_id] for o in usable}


def scene_for(run: dict, label: str) -> dict:
    _, _, by_date = sequence(run)
    if label not in by_date:
        raise HTTPException(404, f"Date {label} is not one of this run's processed dates: {sorted(by_date)}")
    return by_date[label]


def scene_image(scene: dict, layer: str, index: str) -> tuple[np.ndarray, np.ndarray | None]:
    """Same choice of image and validity mask as `results_view._scene_image` (parity-tested)."""
    if layer == "false_color":
        img = scene.get("false_color") if scene.get("false_color") is not None else scene["rgb"]
        return img, scene["inside"]
    if layer == "index":
        if index not in scene["indices"]:
            raise HTTPException(422, f"Index {index} was not calculated in this run.")
        return index_rgba(scene["indices"][index], scene["valid"], index), None
    return scene["rgb"], scene["inside"]


def palette_name(palette: str | None) -> str:
    if not palette:
        return DEFAULT_PALETTE
    if palette in CHANGE_PALETTES:
        return palette
    for name in CHANGE_PALETTES:  # allow short keys: standard / colour-blind / high-contrast
        if name.lower().startswith(palette.lower().replace("-", " ").replace("_", " ")):
            return name
    raise HTTPException(422, f"Unknown palette '{palette}'. Known: {list(CHANGE_PALETTES)}")


def comparison(run: dict, a: str, b: str, index: str, threshold: float, moderate: float | None, sector_grid: tuple[int, int]) -> dict:
    labels, _, by_date = sequence(run)
    if a not in by_date or b not in by_date:
        raise HTTPException(404, f"Both dates must be processed dates of this run: {labels}")
    if not a < b:
        raise HTTPException(422, "The earlier date (a) must be before the later date (b).")
    if moderate is not None and not (0 < moderate < threshold):
        raise HTTPException(422, "moderate must be greater than 0 and smaller than threshold.")
    sb, sa = by_date[a], by_date[b]
    if index not in sb["indices"] or index not in sa["indices"]:
        raise HTTPException(422, f"Index {index} is not available for both dates.")
    key = (run["run_id"], a, b, index, float(threshold), moderate, tuple(sector_grid))
    cache = get_state().compare_cache
    ck = repr(key)
    hit = cache.get(ck)
    if hit is not None:
        return hit
    try:
        cmp = compare_two(sb, sa, run["grid"], index=index, threshold=threshold, before_label=a, after_label=b,
                          extra_indices=[i for i in sb["indices"] if i != index], sector_grid=sector_grid,
                          moderate_threshold=moderate)
    except RuntimeError as exc:
        raise HTTPException(422, f"These two dates cannot be compared: {exc}") from exc
    cache.put(ck, cmp)
    return cmp


def timeline(run: dict, index: str, threshold: float, sector_grid: tuple[int, int]) -> dict:
    _, seq, _ = sequence(run)
    if len(seq) < 2:
        raise HTTPException(422, "At least two processed dates are needed.")
    ck = repr((run["run_id"], index, float(threshold), tuple(sector_grid)))
    cache = get_state().timeline_cache
    hit = cache.get(ck)
    if hit is None:
        try:
            hit = change_timeline(seq, run["grid"], index=index, threshold=threshold, sector_grid=sector_grid)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        cache.put(ck, hit)
    return hit


def boundaries(run: dict, cmp: dict, min_pixels: int) -> list[dict]:
    return change_boundaries(cmp["masks"], run["grid"], signed_delta=cmp["signed_delta"], min_pixels=min_pixels,
                             sectors=cmp["sectors"])


def insights(cmp: dict, polys: list[dict] | None, tl: dict | None) -> list[str]:
    return key_insights(cmp, polys, tl)


def obs_timeline(run: dict) -> list[dict]:
    return observation_timeline(run["found"], run["chosen"], run["loaded"]["usable"], run["loaded"].get("log"))


def run_summary(run: dict) -> dict[str, Any]:
    grid = run["grid"]
    a = run["association"]
    return {
        "run_id": run["run_id"], "roi_id": run["roi_id"], "sensor": run["profile"].key,
        "sensor_name": run["profile"].display_name, "provider": run["profile"].provider,
        "dates": [o.date for o in run["loaded"]["usable"]],
        "chosen": len(run["chosen"]), "processed": len(run["loaded"]["usable"]),
        "pairs": len(run["pairs"]), "detections": len(run["detections"]),
        "events_created": len(a["created"]), "events_updated": len(a["updated"]),
        "grid": {"crs": str(grid.crs), "width": grid.width, "height": grid.height, "cell_m": round(grid.resolution_m, 2),
                 "wgs84_bounds": list(grid.wgs84_bounds())},
    }
