"""Land-cover context from the Impact Observatory / Esri 10 m Annual LULC (io-lulc-annual-v02)
on Microsoft Planetary Computer (CC-BY-4.0, annual maps 2017-2023 at the time of writing).

Used as *contextual evidence* (what classes a candidate change area belonged to), not as
ground truth: it is itself a model output with its own errors.
"""
from __future__ import annotations

from typing import Any

import numpy as np
from rasterio.enums import Resampling

from .raster_analysis import Grid, read_band

COLLECTION = "io-lulc-annual-v02"
CLASSES = {
    1: "Water", 2: "Trees", 4: "Flooded vegetation", 5: "Crops", 7: "Built area",
    8: "Bare ground", 9: "Snow/ice", 10: "Clouds", 11: "Rangeland",
}
FIRST_YEAR, LAST_YEAR = 2017, 2023


def nearest_year(year: int) -> int:
    return min(LAST_YEAR, max(FIRST_YEAR, year))


def find_item(catalog: Any, geometry: dict, year: int):
    """Return the annual LULC item intersecting the ROI for `year` (clamped to the available range)."""
    y = nearest_year(year)
    search = catalog.search(collections=[COLLECTION], intersects=geometry,
                            datetime=f"{y}-01-01T00:00:00Z/{y}-12-31T23:59:59Z", max_items=10)
    items = list(search.items())
    return (items[0], y) if items else (None, y)


def read_landcover(item: Any, grid: Grid) -> np.ndarray:
    data = read_band(item.assets["data"].href, grid, Resampling.nearest)
    return np.where(np.isfinite(data), data, 0).astype(np.uint8)


def class_composition(classes: np.ndarray, mask: np.ndarray, pixel_area_m2: float) -> list[dict]:
    """Share of each land-cover class inside `mask` (e.g. the changed pixels or an event polygon)."""
    sel = classes[mask & (classes > 0)]
    total = sel.size
    if total == 0:
        return []
    values, counts = np.unique(sel, return_counts=True)
    rows = [{"class_value": int(v), "class_name": CLASSES.get(int(v), f"class {int(v)}"),
             "pct": round(100.0 * c / total, 2), "area_ha": round(c * pixel_area_m2 / 10000.0, 3)}
            for v, c in zip(values, counts)]
    rows.sort(key=lambda r: r["pct"], reverse=True)
    return rows


def landcover_evidence(composition: list[dict], year: int, item_id: str, scope: str) -> dict:
    return {
        "kind": "land_cover_composition",
        "source": f"Impact Observatory/Esri 10 m Annual LULC ({COLLECTION}), item {item_id}",
        "license": "CC-BY-4.0",
        "year": year,
        "scope": scope,
        "composition": composition,
        "stance": "context",
        "caveat": "Modelled land-cover map (annual, 10 m) used as context only; it has its own classification errors.",
    }
