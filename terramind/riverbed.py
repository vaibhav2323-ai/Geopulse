"""River beds and lake shores. Sand banks move and the water level changes every year, and both look like building work to the
network and to radar. The yearly land-cover maps tell where water was seen before, without any new satellite image.

A mark gets the flag `river_bed` when a good part of its ground was water, or bare ground beside water, in the years before the change.
Ground that the newest map calls built-up never gets it, so land won from water and houses on a dry bed stay what they are.
More water and less water are left alone: there the water itself is the news."""
from __future__ import annotations

import numpy as np
from rasterio.warp import transform_geom
from scipy.ndimage import binary_dilation
from shapely.geometry import shape

from .growth_prediction import BUILT, FIRST_YEAR, LAST_YEAR, WATER, read_years
from .raster_analysis import Grid

FLAG = "river_bed"
BARE, FLOODED = 8, 4
NEAR_M = 300.0              # bare ground counts as a sand bank only this close to ground that was water
MOST = 0.35                 # part of a mark that has to lie in the bed. In Jammu, marks in the river had 0.4 and more, all others below 0.05
WATER_KINDS = ("water_increase_signal", "water_decrease_signal")


def bed(maps: dict[int, np.ndarray], until: int, cell_m: float) -> np.ndarray:
    """Cells that were river bed, lake or shore in the maps before `until`."""
    years = [y for y in sorted(maps) if y < until] or sorted(maps)[:1]
    stack = np.stack([maps[y] for y in years])
    water = np.isin(stack, (WATER, FLOODED)).any(0)
    if not water.any():
        return water
    r = max(1, round(NEAR_M / cell_m))
    near = binary_dilation(binary_dilation(water, np.ones((1, 2 * r + 1), bool)), np.ones((2 * r + 1, 1), bool))
    sand = (stack == BARE).any(0) & near
    return (water | sand) & (maps[max(maps)] != BUILT)


def warm(grid: Grid, geometry: dict) -> None:
    """Brings the yearly maps into the block store ahead of time. `mark` reads them again and reports any fault."""
    try:
        read_years(grid, geometry, list(range(FIRST_YEAR, LAST_YEAR + 1)))
    except Exception:  # noqa: BLE001
        pass


def mark(detections: list[dict], grid: Grid, geometry: dict, reader=None) -> int:
    """Adds the flag to the marks that lie in a river bed. Returns how many got it."""
    todo = [d for d in detections if d["change_category"] not in WATER_KINDS]
    if not todo:
        return 0
    maps = {y: m for y, m in read_years(grid, geometry, list(range(FIRST_YEAR, LAST_YEAR + 1)), reader).items() if m.any()}
    if not maps:
        return 0
    beds: dict[int, np.ndarray] = {}
    n = 0
    for d in todo:
        year = int(d["after"]["date"][:4])
        if year not in beds:
            beds[year] = bed(maps, year, grid.resolution_m)
        if not beds[year].any():
            continue
        part, inside = grid.cells_of(shape(transform_geom("EPSG:4326", grid.crs, d["geometry"])))
        if inside.any() and beds[year][part][inside].mean() >= MOST:
            d["uncertainty_flags"] = [*d.get("uncertainty_flags", []), FLAG]
            n += 1
    return n
