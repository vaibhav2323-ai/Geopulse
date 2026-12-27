"""Multi-temporal change analysis: load an observation sequence, compute index time series,
compare consecutive (or baseline) pairs and convert change masks into vector detections.

A *detection* is a single-pair candidate change polygon. Detections are linked into
persistent Change Events by `terramind.event_engine`. Nothing here is a semantic
land-use classification: categories are spectral-index *signals*.
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date
from typing import Any, Callable
import uuid

import numpy as np
from rasterio.features import shapes, sieve
from shapely.geometry import shape as shp_shape

from .config import MAX_PATCHES
from .geo import make_valid_geom, to_wgs84_geojson
from .models import Observation
from .raster_analysis import Grid, compare_scenes, load_scene
from .sensors import INDEX_DEFINITIONS, SIGNAL_LABELS, SensorProfile

SCORE_METHOD = "heuristic_uncalibrated_v1"


def _merge_same_day(primary: dict, other: dict) -> dict:
    """Fill invalid pixels of `primary` with valid pixels of `other` (same grid, same day)."""
    fill = (~primary["valid"]) & other["valid"]
    if not np.any(fill):
        return primary
    for name, arr in primary["indices"].items():
        arr[fill] = other["indices"][name][fill]
    for key in ("rgb", "false_color"):
        if primary.get(key) is not None and other.get(key) is not None:
            primary[key][fill] = other[key][fill]
    primary["valid"] = primary["valid"] | fill
    inside = primary["inside"].sum()
    primary["clear_fraction"] = float(primary["valid"].sum() / inside) if inside else 0.0
    if "ndvi" in primary["indices"]:
        primary["ndvi"] = primary["indices"]["ndvi"]
    return primary


def _recompute_stats(scene: dict) -> None:
    for name, arr in scene["indices"].items():
        vals = arr[scene["valid"] & np.isfinite(arr)]
        scene["index_stats"][name] = {
            "median": float(np.median(vals)) if vals.size else None,
            "p10": float(np.percentile(vals, 10)) if vals.size else None,
            "p90": float(np.percentile(vals, 90)) if vals.size else None,
            "valid_pixels": int(vals.size),
        }


def load_observation(
    obs: Observation,
    grid: Grid,
    profile: SensorProfile,
    indices: tuple[str, ...],
    roi_geometry: dict,
    item_loader: Callable[[Observation], Any] | None = None,
    same_day_loader: Callable[[Observation], list] | None = None,
    keep_bands: bool = False,
) -> dict:
    """Load one observation (mosaicking same-day tiles when present) onto the analysis grid."""
    if item_loader is None:
        from .stac_service import observation_to_item as item_loader  # noqa: N813
    if same_day_loader is None:
        from .stac_service import same_day_items as same_day_loader  # noqa: N813
    scene = load_scene(item_loader(obs), grid, profile, indices, roi_geometry, keep_bands)
    extra = same_day_loader(obs) if obs.raw.get("_terramind_same_day") else []
    for item in extra:
        scene = _merge_same_day(scene, load_scene(item, grid, profile, indices, roi_geometry))
    if extra:
        _recompute_stats(scene)
    scene["observation"] = obs.summary()
    return scene


def _load_with_retry(*args, attempts: int = 2, delay_s: float = 3.0) -> dict:
    """v0.6.0: retry one failed read. During the four-region validation a few Planetary Computer range reads returned
    HTTP 403 mid-run; the item is rebuilt and re-signed on every attempt (`observation_to_item`)."""
    import time
    for i in range(attempts):
        try:
            return load_observation(*args)
        except Exception:
            if i == attempts - 1:
                raise
            time.sleep(delay_s)
    raise RuntimeError("unreachable")


def load_sequence(
    observations: list[Observation],
    grid: Grid,
    profile: SensorProfile,
    indices: tuple[str, ...],
    roi_geometry: dict,
    *,
    max_workers: int = 3,
    min_clear_fraction: float = 0.3,
    item_loader: Callable[[Observation], Any] | None = None,
    same_day_loader: Callable[[Observation], list] | None = None,
    progress: Callable[[int, int, str], None] | None = None,
    keep_bands: bool = False,
) -> dict[str, Any]:
    """Load observations concurrently. Observations whose ROI clear fraction is below
    `min_clear_fraction` are kept in the log but excluded from comparisons."""
    scenes: dict[str, dict] = {}
    log: list[dict] = []
    done = 0
    with ThreadPoolExecutor(max_workers=max_workers) as pool:
        futures = {
            pool.submit(_load_with_retry, o, grid, profile, indices, roi_geometry, item_loader, same_day_loader, keep_bands): o
            for o in observations
        }
        for fut in as_completed(futures):
            obs = futures[fut]
            done += 1
            try:
                scene = fut.result()
                usable = scene["clear_fraction"] >= min_clear_fraction
                obs.processing_status = "loaded" if usable else "excluded_low_clear_fraction"
                scenes[obs.item_id] = scene
                log.append({"item_id": obs.item_id, "date": obs.date, "status": obs.processing_status,
                            "clear_fraction": round(scene["clear_fraction"], 4)})
            except Exception as exc:  # network / asset errors are reported per observation
                obs.processing_status = "failed"
                log.append({"item_id": obs.item_id, "date": obs.date, "status": "failed", "error": str(exc)[:300]})
            if progress:
                progress(done, len(observations), obs.date)
    ordered = [o for o in sorted(observations, key=lambda o: o.acquired_at) if o.item_id in scenes]
    usable = [o for o in ordered if o.processing_status == "loaded"]
    log.sort(key=lambda r: r["date"])
    return {"scenes": scenes, "ordered": ordered, "usable": usable, "log": log}


def time_series_table(observations: list[Observation], scenes: dict[str, dict]) -> list[dict]:
    rows = []
    for obs in observations:
        scene = scenes.get(obs.item_id)
        if not scene:
            continue
        row = {"date": obs.date, "item_id": obs.item_id, "cloud_cover_pct": obs.cloud_cover_pct,
               "roi_clear_pct": round(100 * scene["clear_fraction"], 2), "status": obs.processing_status}
        for name, st in scene["index_stats"].items():
            row[f"{name}_median"] = None if st["median"] is None else round(st["median"], 4)
        rows.append(row)
    return rows


def day_of_year_gap(a: str, b: str) -> int:
    da, db = date.fromisoformat(a[:10]).timetuple().tm_yday, date.fromisoformat(b[:10]).timetuple().tm_yday
    diff = abs(da - db)
    return min(diff, 365 - diff)


def build_pairs(observations: list[Observation], mode: str = "consecutive") -> list[tuple[Observation, Observation]]:
    if len(observations) < 2:
        return []
    if mode == "baseline":
        return [(observations[0], o) for o in observations[1:]]
    if mode == "first_last":
        return [(observations[0], observations[-1])]
    return list(zip(observations[:-1], observations[1:]))


def evidence_score(mean_abs_delta: float, threshold: float, n_pixels: int, min_pixels: int,
                   clear_before: float, clear_after: float, season_mismatch: bool) -> float:
    """Transparent, *uncalibrated* 0-1 heuristic. Not a probability and not an accuracy."""
    magnitude = min(1.0, mean_abs_delta / max(2 * threshold, 1e-6))
    size = min(1.0, n_pixels / max(4 * min_pixels, 1))
    clear = min(clear_before, clear_after)
    score = 0.4 * magnitude + 0.3 * size + 0.3 * clear
    if season_mismatch:
        score *= 0.8
    return round(float(score), 3)


def extract_detections(
    comparison: dict,
    grid: Grid,
    before: Observation,
    after: Observation,
    *,
    clear_before: float,
    clear_after: float,
    min_pixels: int = 6,
    max_detections: int = MAX_PATCHES,
    season_gap_days: int = 60,
) -> list[dict]:
    """Vectorise loss/gain masks into candidate change polygons (WGS84 GeoJSON)."""
    index = comparison["index"]
    threshold = comparison["threshold"]
    signed = comparison["signed_delta"]
    defn = INDEX_DEFINITIONS[index]
    gap = day_of_year_gap(before.date, after.date)
    season_mismatch = gap > season_gap_days
    detections: list[dict] = []
    epsg = grid.crs.to_epsg() or grid.crs.to_wkt()
    for direction, mask_key in (("decrease", "loss_mask"), ("increase", "gain_mask")):
        mask = comparison[mask_key].astype(np.uint8)
        if not mask.any():
            continue
        cleaned = sieve(mask, size=max(1, min_pixels), connectivity=8) if min_pixels > 1 else mask
        labels_iter = shapes(cleaned, mask=cleaned.astype(bool), transform=grid.transform, connectivity=8)
        for geom, value in labels_iter:
            if value != 1:
                continue
            poly = make_valid_geom(shp_shape(geom))
            if poly.is_empty:
                continue
            n_pixels = int(round(poly.area / grid.pixel_area_m2))
            if n_pixels < min_pixels:
                continue
            detections.append({"_poly": poly, "n_pixels": n_pixels, "direction": direction})
    # Pixel statistics per polygon via rasterised labels would be exact; for the MVP we sample
    # the signed delta inside each polygon's pixel footprint using a burn-in mask.
    from rasterio.features import geometry_mask

    detections.sort(key=lambda d: d["n_pixels"], reverse=True)
    detections = detections[:max_detections]
    out = []
    flags_common = []
    if season_mismatch:
        flags_common.append(f"season_mismatch_{gap}d")
    if min(clear_before, clear_after) < 0.7:
        flags_common.append("low_clear_fraction")
    if before.platform != after.platform:
        flags_common.append("cross_platform_pair")
    for det in detections:
        poly = det.pop("_poly")
        inside = geometry_mask([poly.__geo_interface__], out_shape=signed.shape, transform=grid.transform, invert=True)
        vals = signed[inside & np.isfinite(signed)]
        mean_delta = float(np.mean(vals)) if vals.size else 0.0
        max_abs = float(np.max(np.abs(vals))) if vals.size else 0.0
        category = defn[det["direction"]]
        flags = list(flags_common)
        if det["n_pixels"] < 3 * min_pixels:
            flags.append("small_relative_to_pixel_size")
        out.append({
            "detection_id": "DET-" + uuid.uuid4().hex[:10].upper(),
            "index": index,
            "direction": det["direction"],
            "change_category": category,
            "category_label": SIGNAL_LABELS.get(category, category),
            "geometry": to_wgs84_geojson(poly, epsg),
            "area_ha": round(poly.area / 10000.0, 4),
            "n_pixels": det["n_pixels"],
            "analysis_resolution_m": round(grid.resolution_m, 2),
            "mean_delta": round(mean_delta, 4),
            "max_abs_delta": round(max_abs, 4),
            "threshold": threshold,
            "before": {"item_id": before.item_id, "date": before.date, "cloud_cover_pct": before.cloud_cover_pct, "collection": before.collection, "platform": before.platform},
            "after": {"item_id": after.item_id, "date": after.date, "cloud_cover_pct": after.cloud_cover_pct, "collection": after.collection, "platform": after.platform},
            "clear_fraction_before": round(clear_before, 4),
            "clear_fraction_after": round(clear_after, 4),
            "uncertainty_flags": flags,
            "evidence_score": evidence_score(abs(mean_delta), threshold, det["n_pixels"], min_pixels, clear_before, clear_after, season_mismatch),
            "score_method": SCORE_METHOD,
        })
    return out


def analyze_pairs(
    pairs: list[tuple[Observation, Observation]],
    scenes: dict[str, dict],
    grid: Grid,
    *,
    index: str = "ndvi",
    threshold: float = 0.2,
    min_pixels: int = 6,
    max_detections_per_pair: int = 40,
    keep_arrays: bool = True,
) -> list[dict]:
    """Compare each pair and extract detections. Arrays are kept for display if requested."""
    results = []
    for before, after in pairs:
        sb, sa = scenes[before.item_id], scenes[after.item_id]
        try:
            comp = compare_scenes(sb, sa, grid, threshold=threshold, index=index)
        except RuntimeError as exc:
            results.append({"before": before.summary(), "after": after.summary(), "error": str(exc), "detections": []})
            continue
        dets = extract_detections(comp, grid, before, after, clear_before=sb["clear_fraction"], clear_after=sa["clear_fraction"],
                                  min_pixels=min_pixels, max_detections=max_detections_per_pair)
        record = {
            "before": before.summary(),
            "after": after.summary(),
            "index": index,
            "threshold": threshold,
            "valid_pixels": comp["valid_pixels"],
            "changed_pixels": comp["changed_pixels"],
            "changed_pct": round(comp["changed_pct"], 3),
            "loss_area_ha": round(comp["loss_area_ha"], 3),
            "gain_area_ha": round(comp["gain_area_ha"], 3),
            "estimated_area_ha": round(comp["estimated_area_ha"], 3),
            "mean_abs_change": round(comp["mean_abs_change"], 4),
            "mean_signed_change": round(comp["mean_signed_change"], 4),
            "season_gap_days": day_of_year_gap(before.date, after.date),
            "detections": dets,
        }
        if keep_arrays:
            record["arrays"] = {"diverging": comp["diverging"], "heatmap": comp["heatmap"], "changed_mask": comp["changed_mask"],
                                "before_rgb": sb["rgb"], "after_rgb": sa["rgb"],
                                "before_false": sb.get("false_color"), "after_false": sa.get("false_color")}
        results.append(record)
    return results
