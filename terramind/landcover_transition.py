"""Land-cover transition analysis (v0.6.0).

Compares two annual land-cover maps of the same area from the Impact Observatory / Esri 10 m Annual LULC product
(`io-lulc-annual-v02`, Microsoft Planetary Computer, CC-BY-4.0) and reports class-to-class transitions.

This is a *third-party classification*, not a GeoPulse model. Each annual map is itself a model output with its own
errors, and comparing two maps adds the errors of both: a pixel that "changed class" may simply have been classified
differently in one year. Results are therefore reported as *mapped land-cover transitions* and kept separate from the
spectral-index change signals and from Change Events.
"""
from __future__ import annotations

from typing import Any, Callable

import numpy as np

from .landcover_service import CLASSES, COLLECTION, FIRST_YEAR, LAST_YEAR, read_landcover
from .raster_analysis import Grid

CLOUD_CLASS = 10
# Official Esri 2020-2024 Land Cover legend colours.
CLASS_COLOURS = {
    1: "#419bdf", 2: "#397d49", 4: "#7a87c6", 5: "#e49635", 7: "#c4281b", 8: "#a59b8f", 9: "#a8ebff",
    10: "#616161", 11: "#e3e2c3",
}
VEGETATION = {2, 4, 5, 11}          # trees, flooded vegetation, crops, rangeland
LAND = {2, 4, 5, 7, 8, 9, 11}       # everything except water and clouds

# Transition groups shown on the map. Order matters: the first matching rule wins.
GROUPS: list[tuple[str, str, str, Callable[[int, int], bool]]] = [
    ("to_built", "Became built area", "#c4281b", lambda a, b: b == 7 and a != 7),
    ("water_loss", "Water → land", "#e49635", lambda a, b: a == 1 and b in LAND),
    ("water_gain", "Land → water", "#1f78b4", lambda a, b: a in LAND and b == 1),
    ("veg_to_bare", "Vegetation → bare ground", "#8c6d31", lambda a, b: a in VEGETATION and b == 8),
    ("bare_to_veg", "Bare ground → vegetation", "#33a02c", lambda a, b: a == 8 and b in VEGETATION),
    ("built_to_other", "Built area → other class", "#6a3d9a", lambda a, b: a == 7 and b != 7),
    ("other_change", "Other class change", "#b2b2b2", lambda a, b: a != b),
]
GROUP_CODES = {g[0]: i + 2 for i, g in enumerate(GROUPS)}  # 0 = no data / outside, 1 = unchanged
UNCHANGED_COLOUR = "#f2f2f2"


def comparable_mask(a: np.ndarray, b: np.ndarray, roi: np.ndarray) -> np.ndarray:
    """Pixels inside the ROI with a real class (not nodata 0, not 'clouds' 10) in both years."""
    return roi & (a > 0) & (b > 0) & (a != CLOUD_CLASS) & (b != CLOUD_CLASS)


def transition_matrix(a: np.ndarray, b: np.ndarray, roi: np.ndarray, pixel_area_m2: float) -> dict[str, Any]:
    """Class-to-class transition table between two classified rasters on the same grid.

    Returns every non-empty (from, to) pair with pixels, hectares and % of the comparable area, the per-class totals in
    each year, and the totals of the transition groups. Non-comparable pixels are counted separately, never as unchanged.
    """
    comp = comparable_mask(a, b, roi)
    n_roi = int(roi.sum())
    n_comp = int(comp.sum())
    ha = pixel_area_m2 / 10000.0
    pairs = a[comp].astype(np.int32) * 100 + b[comp].astype(np.int32)
    values, counts = np.unique(pairs, return_counts=True)
    rows = []
    for v, c in zip(values, counts):
        f, t = int(v // 100), int(v % 100)
        rows.append({"from_value": f, "from": CLASSES.get(f, str(f)), "to_value": t, "to": CLASSES.get(t, str(t)),
                     "pixels": int(c), "area_ha": round(c * ha, 2), "pct_of_comparable": round(100.0 * c / n_comp, 3) if n_comp else None,
                     "changed": f != t})
    rows.sort(key=lambda r: r["pixels"], reverse=True)

    def totals(arr):
        vals, cnts = np.unique(arr[comp], return_counts=True)
        return {CLASSES.get(int(v), str(v)): round(float(c) * ha, 2) for v, c in zip(vals, cnts)}

    groups = []
    for key, label, colour, rule in GROUPS:
        px = sum(r["pixels"] for r in rows if r["changed"] and _group_of(r["from_value"], r["to_value"]) == key)
        groups.append({"key": key, "label": label, "colour": colour, "pixels": px, "area_ha": round(px * ha, 2),
                       "pct_of_comparable": round(100.0 * px / n_comp, 3) if n_comp else None})
    changed_px = sum(r["pixels"] for r in rows if r["changed"])
    return {
        "roi_pixels": n_roi, "comparable_pixels": n_comp,
        "roi_area_ha": round(n_roi * ha, 2), "comparable_area_ha": round(n_comp * ha, 2),
        "comparable_pct_of_roi": round(100.0 * n_comp / n_roi, 2) if n_roi else 0.0,
        "not_comparable_area_ha": round((n_roi - n_comp) * ha, 2),
        "changed_area_ha": round(changed_px * ha, 2),
        "changed_pct_of_comparable": round(100.0 * changed_px / n_comp, 3) if n_comp else None,
        "transitions": rows, "groups": groups,
        "class_area_before_ha": totals(a), "class_area_after_ha": totals(b),
    }


def _group_of(f: int, t: int) -> str | None:
    for key, _, _, rule in GROUPS:
        if rule(f, t):
            return key
    return None


def group_raster(a: np.ndarray, b: np.ndarray, roi: np.ndarray) -> np.ndarray:
    """uint8 map: 0 outside ROI / not comparable, 1 unchanged, 2.. transition group (see GROUP_CODES)."""
    comp = comparable_mask(a, b, roi)
    out = np.zeros(a.shape, dtype=np.uint8)
    out[comp & (a == b)] = 1
    for f in np.unique(a[comp]):
        for t in np.unique(b[comp & (a == f)]):
            if f == t:
                continue
            key = _group_of(int(f), int(t))
            if key:
                out[comp & (a == f) & (b == t)] = GROUP_CODES[key]
    return out


def _hex(c: str) -> tuple[int, int, int]:
    return int(c[1:3], 16), int(c[3:5], 16), int(c[5:7], 16)


def class_rgba(classes: np.ndarray, roi: np.ndarray) -> np.ndarray:
    rgba = np.zeros(classes.shape + (4,), dtype=np.uint8)
    for v, colour in CLASS_COLOURS.items():
        m = (classes == v) & roi
        rgba[m, :3] = _hex(colour)
        rgba[m, 3] = 255
    return rgba


def group_rgba(groups: np.ndarray) -> np.ndarray:
    rgba = np.zeros(groups.shape + (4,), dtype=np.uint8)
    rgba[groups == 1] = (*_hex(UNCHANGED_COLOUR), 140)
    for key, _, colour, _ in GROUPS:
        m = groups == GROUP_CODES[key]
        rgba[m, :3] = _hex(colour)
        rgba[m, 3] = 255
    return rgba


def findings(result: dict, year_a: int, year_b: int) -> list[str]:
    """Deterministic plain-language statements filled only with computed values."""
    out = []
    comp, roi = result["comparable_area_ha"], result["roi_area_ha"]
    out.append(f"{comp:,.1f} ha of the {roi:,.1f} ha area ({result['comparable_pct_of_roi']:.1f}%) had a land-cover class in both "
               f"{year_a} and {year_b} and could be compared.")
    if result["changed_pct_of_comparable"] is not None:
        out.append(f"{result['changed_area_ha']:,.1f} ha ({result['changed_pct_of_comparable']:.1f}% of the comparable area) was mapped "
                   f"with a different class in {year_b} than in {year_a}.")
    top = [r for r in result["transitions"] if r["changed"]][:3]
    if top:
        out.append("Largest mapped transitions: " + "; ".join(f"{r['from']} → {r['to']} {r['area_ha']:,.1f} ha" for r in top) + ".")
    built = next(g for g in result["groups"] if g["key"] == "to_built")
    if built["area_ha"] > 0:
        out.append(f"{built['area_ha']:,.1f} ha was mapped as built area in {year_b} but as another class in {year_a}.")
    before, after = result["class_area_before_ha"], result["class_area_after_ha"]
    if "Water" in before or "Water" in after:
        out.append(f"Mapped water area: {before.get('Water', 0):,.1f} ha in {year_a}, {after.get('Water', 0):,.1f} ha in {year_b}.")
    out.append("These are differences between two independently classified annual maps; part of them can be classification error.")
    return out


def available_years(catalog: Any) -> tuple[int, int]:
    """First and last year of the collection according to its STAC metadata (fallback: module constants)."""
    try:
        col = catalog.get_collection(COLLECTION)
        start, end = col.extent.temporal.intervals[0]
        return (start.year if start else FIRST_YEAR), (end.year if end else LAST_YEAR)
    except Exception:
        return FIRST_YEAR, LAST_YEAR


def find_items(catalog: Any, geometry: dict, year: int) -> list[Any]:
    """All annual LULC tiles intersecting the ROI for one year (an ROI can straddle two tiles)."""
    search = catalog.search(collections=[COLLECTION], intersects=geometry,
                            datetime=f"{year}-01-01T00:00:00Z/{year}-12-31T23:59:59Z", max_items=20)
    return list(search.items())


def read_mosaic(items: list[Any], grid: Grid, reader: Callable = read_landcover) -> np.ndarray:
    """Read every tile onto the grid and fill gaps tile by tile (first non-zero class wins)."""
    out = np.zeros((grid.height, grid.width), dtype=np.uint8)
    for it in items:
        arr = reader(it, grid)
        fill = (out == 0) & (arr > 0)
        out[fill] = arr[fill]
    return out
