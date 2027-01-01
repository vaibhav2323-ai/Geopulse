"""Radar change detection between two Sentinel-1 composites of the same orbit track (log-ratio in dB).

Radar works through cloud, so it can fill monsoon gaps. An increase in backscatter often means new structures or rougher
ground; a strong decrease often means water or smooth cleared ground. Neither proves the cause."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from typing import Any

import numpy as np
from scipy.ndimage import uniform_filter

from .config import MAX_PATCHES
from .mask_detections import detections_from_mask
from .raster_analysis import Grid, roi_mask
from .sar_service import SarCatalog, SarScene, composite

DETECTOR = "sar-logratio-v1"
DEFAULT_THRESHOLD_DB = 3.0
SEASON_DAYS = 45            # images of more different times of the year are also compared with the same month of an earlier year


MAX_REFERENCES = 2
SEASON_FLAG = "same_in_an_earlier_year"


def same_month_before(before: date, after: date) -> date | None:
    """The day of `after` in the latest year that ends before the change. None for two images of one season that are less than a year apart, which need no such check, and when there were no
    radar images yet."""
    apart = abs(before.timetuple().tm_yday - after.timetuple().tm_yday)
    if min(apart, 365 - apart) <= SEASON_DAYS and (after - before).days < 320:
        return None
    year = after.year
    while True:
        day = date(year, after.month, min(after.day, 28))
        if day <= last_reference(before, after):
            return day if day >= date(2015, 1, 1) else None         # Sentinel-1 covers the land regularly since then
        year -= 1


def combined_change(before: dict[str, np.ndarray], after: dict[str, np.ndarray], smooth: int = 3) -> np.ndarray:
    """Mean of the VV and VH changes in dB, smoothed over a small window (after - before)."""
    d = np.mean([after[p] - before[p] for p in before], axis=0)
    ok = np.isfinite(d)
    if smooth > 1:
        w = np.maximum(uniform_filter(ok.astype(np.float32), smooth), 1e-6)
        d = np.where(ok, uniform_filter(np.where(ok, d, 0).astype(np.float32), smooth) / w, np.nan)
    return d.astype(np.float32)


def pick_scenes(scenes: list[SarScene], around: date, looks: int = 4, window_days: int = 36) -> list[SarScene]:
    near = [s for s in scenes if abs((date.fromisoformat(s.date) - around).days) <= window_days]
    return sorted(sorted(near, key=lambda s: abs((date.fromisoformat(s.date) - around).days))[:looks], key=lambda s: s.date)


def _ref(scenes: list[SarScene]) -> dict[str, Any]:
    mid = scenes[len(scenes) // 2]
    return {"item_id": mid.product_id, "date": mid.date, "cloud_cover_pct": None, "collection": "sentinel-1-grd", "platform": mid.platform,
            "composite_of": [s.product_id for s in scenes], "track": mid.track}


def detect(before: list[SarScene], after: list[SarScene], grid: Grid, roi_geometry: dict, *, threshold_db: float = DEFAULT_THRESHOLD_DB,
           min_pixels: int = 8, max_detections: int = MAX_PATCHES, composites: dict | None = None, references: list[list[SarScene]] = ()) -> dict:
    """`references`: images of the same month as `after` from one or two years before the change. A patch that already looked like this in one of them is the season, the crop of that
    year or wet soil rather than a change, and gets the flag SEASON_FLAG. It is kept and only ranks lower, because the same check also misses a part of the real buildings:
    see experiments/accuracy_1_4/RESULTS.md."""
    if not before or not after:
        raise RuntimeError("Radar comparison needs at least one scene on both sides.")
    if before[0].track != after[0].track:
        raise ValueError("Radar scenes of different orbit tracks must not be compared: the viewing geometry differs.")
    cache = composites if composites is not None else {}
    references = [r for r in references if r][:MAX_REFERENCES]
    for sc in (before, after, *references):
        k = tuple(s.product_id for s in sc)
        if k not in cache:
            cache[k] = composite(sc, grid)
    cb, ca = (cache[tuple(s.product_id for s in sc)] for sc in (before, after))
    d = combined_change(cb, ca)
    valid = np.isfinite(d) & roi_mask(roi_geometry, grid)
    past = [combined_change(cache[tuple(s.product_id for s in r)], ca) for r in references]
    dets, seasonal = [], 0
    for sign, direction, cat in ((1, "increase", "radar_backscatter_increase_signal"), (-1, "decrease", "radar_backscatter_decrease_signal")):
        mask = valid & (sign * np.nan_to_num(d) >= threshold_db)
        same = mask & np.any([np.isfinite(p) & (sign * np.nan_to_num(p) < threshold_db / 2) for p in past], axis=0) if past else None
        seasonal += int(same.sum()) if same is not None else 0
        dets += detections_from_mask(mask, d, grid, category=cat, direction=direction, detector=DETECTOR,
                                     index="sar", threshold=threshold_db, before=_ref(before), after=_ref(after), min_pixels=min_pixels,
                                     max_detections=max_detections,
                                     score_fn=lambda m, n: 0.5 * min(1, abs(m) / (2 * threshold_db)) + 0.25 * min(1, n / (4 * min_pixels)) + 0.25 * min(1, min(len(before), len(after)) / 4),
                                     score_method="sar_heuristic_v1 (uncalibrated)",
                                     flags=["few_radar_looks"] if min(len(before), len(after)) < 3 else [], marks={SEASON_FLAG: same} if same is not None else None)
    return {"change_db": d, "valid": valid, "detections": dets, "threshold_db": threshold_db, "before": cb, "after": ca,
            "season_check": {"date": _ref(references[0])["date"], "dates": [_ref(r)["date"] for r in references], "seasonal_ha": round(seasonal * grid.pixel_area_m2 / 1e4, 2)} if references else None}


def last_reference(before: date, after: date) -> date:
    """An image that speaks for an earlier year is most of a year older than `after` and not nearly the same image as `before`."""
    return min(before - timedelta(days=60), after - timedelta(days=320))


def earlier_years(before: str, after: str, groups: list[dict]) -> list[list[SarScene]]:
    """The groups of a series that show the season of `after` in the years before the change, the latest first. They are read anyway, so this check costs nothing."""
    day = lambda d: date.fromisoformat(d)
    out = []
    for g in sorted(groups, key=lambda g: g["date"], reverse=True):
        apart = abs(day(g["date"]).timetuple().tm_yday - day(after).timetuple().tm_yday)
        if day(g["date"]) <= last_reference(day(before), day(after)) and min(apart, 365 - apart) <= SEASON_DAYS:
            out.append(g["scenes"])
    return out


def series(geometry: dict, dates: list[date], *, catalog: SarCatalog | None = None, direction: str | None = None, looks: int = 4, extra: list[date] = ()) -> dict:
    """Same-track scene groups around each requested date. Dates without radar scenes are listed in `missing`. `extra` dates of the same track come back under `extra`."""
    cat = catalog or SarCatalog()
    best, seen = None, set()
    # The acquisition plan changes over the years, so the track that passes near the first date can be absent near the others.
    for start in dict.fromkeys((dates[0], dates[-1], dates[len(dates) // 2])):
        anchor = cat.find_anchor(geometry, start - timedelta(days=6), direction=direction)
        if anchor is None or anchor.track in seen:
            continue
        seen.add(anchor.track)
        with ThreadPoolExecutor(min(6, len(dates))) as pool:
            found = list(pool.map(lambda d: pick_scenes(cat.same_track(anchor, geometry, d - timedelta(days=36), d + timedelta(days=36)), d, looks), dates))
        groups = [{"date": d.isoformat(), "scenes": sc} for d, sc in zip(dates, found) if sc]
        res = {"track": anchor.track, "anchor": anchor, "groups": groups, "missing": [d.isoformat() for d, sc in zip(dates, found) if not sc]}
        if best is None or len(groups) > len(best["groups"]):
            best = res
        if not best["missing"]:
            break
    if best is None:
        raise RuntimeError("No Sentinel-1 pass covers the whole area near these dates.")
    with ThreadPoolExecutor(min(6, len(extra) or 1)) as pool:
        found = pool.map(lambda d: pick_scenes(cat.same_track(best["anchor"], geometry, d - timedelta(days=36), d + timedelta(days=36)), d, looks), extra)
        best["extra"] = {d: sc for d, sc in zip(extra, found) if sc}
    return best
