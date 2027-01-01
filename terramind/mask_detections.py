"""Turn a change mask from any detector (radar, neural network) into the same detection records the index detector produces,
so that one Change Event Engine can link all of them."""
from __future__ import annotations

from typing import Any
import uuid

import numpy as np
from rasterio.features import geometry_mask, shapes, sieve
from shapely.geometry import shape as shp_shape

from .config import MAX_PATCHES
from .geo import make_valid_geom, to_wgs84_geojson
from .raster_analysis import Grid
from .sensors import SIGNAL_LABELS


def detections_from_mask(mask: np.ndarray, values: np.ndarray, grid: Grid, *, category: str, direction: str, detector: str,
                         index: str, threshold: float, before: dict, after: dict, score_fn, score_method: str,
                         min_pixels: int = 6, max_detections: int = MAX_PATCHES, clear_before: float = 1.0, clear_after: float = 1.0,
                         flags: list[str] | None = None, extra: dict[str, Any] | None = None, marks: dict[str, np.ndarray] | None = None) -> list[dict]:
    """`marks`: flag -> cells it concerns; a patch gets the flag when this is half of its cells or more. `values` is the per-pixel strength (dB change, probability). `score_fn(mean_value, n_pixels)` returns 0..1."""
    m = mask.astype(np.uint8)
    if not m.any():
        return []
    if min_pixels > 1:
        m = sieve(m, size=min_pixels, connectivity=8)
    polys = []
    for geom, v in shapes(m, mask=m.astype(bool), transform=grid.transform, connectivity=8):
        p = make_valid_geom(shp_shape(geom))
        n = int(round(p.area / grid.pixel_area_m2))
        if v == 1 and n >= min_pixels:
            polys.append((n, p))
    polys.sort(key=lambda t: -t[0])
    epsg = grid.crs.to_epsg() or grid.crs.to_wkt()
    out = []
    for n, p in polys[:max_detections]:
        inside = geometry_mask([p.__geo_interface__], out_shape=mask.shape, transform=grid.transform, invert=True)
        vals = values[inside & np.isfinite(values)]
        mean = float(vals.mean()) if vals.size else 0.0
        fl = list(flags or [])
        if n < 3 * min_pixels:
            fl.append("small_relative_to_pixel_size")
        fl += [k for k, cells in (marks or {}).items() if cells[inside].mean() >= 0.5]
        out.append({
            "detection_id": "DET-" + uuid.uuid4().hex[:10].upper(), "index": index, "detector": detector, "direction": direction,
            "change_category": category, "category_label": SIGNAL_LABELS.get(category, category),
            "geometry": to_wgs84_geojson(p, epsg), "area_ha": round(p.area / 1e4, 4), "n_pixels": n,
            "analysis_resolution_m": round(grid.resolution_m, 2), "mean_delta": round(mean, 4),
            "max_abs_delta": round(float(np.abs(vals).max()), 4) if vals.size else 0.0, "threshold": threshold,
            "before": before, "after": after, "clear_fraction_before": round(clear_before, 4), "clear_fraction_after": round(clear_after, 4),
            "uncertainty_flags": fl, "evidence_score": round(float(np.clip(score_fn(mean, n), 0, 1)), 3), "score_method": score_method,
            **(extra or {}),
        })
    return out
