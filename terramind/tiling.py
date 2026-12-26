"""Large areas: split any region (several countries if wanted) into tiles that one analysis can handle, skipping open sea."""
from __future__ import annotations

from functools import lru_cache
import json
import math
from pathlib import Path

from shapely.geometry import box, mapping, shape
from shapely.ops import unary_union
from shapely.prepared import prep

from .geo import _to_plain, area_km2, roi_bounds

DATA = Path(__file__).parent / "data"
MAX_TILES = 400
FULL_DETAIL_KM = 14.0      # widest area that one analysis reads at 10 m per cell with FULL_DETAIL_CELLS
FULL_DETAIL_CELLS = 1400


def width_km(geometry: dict) -> float:
    """The longer side of the box around an area."""
    w, s, e, n = roi_bounds(geometry)
    return max((n - s) * 110.57, (e - w) * 111.32 * math.cos(math.radians((s + n) / 2)))


@lru_cache(maxsize=1)
def land():
    """Natural Earth 1:50m land polygons (public domain)."""
    return shape(json.loads((DATA / "land_50m.geojson").read_text(encoding="utf-8"))["geometry"])


@lru_cache(maxsize=1)
def _land_prepared():
    return prep(land().buffer(0.05))


def plan_tiles(geometry: dict, tile_km: float = 20.0, max_tiles: int = MAX_TILES, skip_sea: bool = True) -> dict:
    g = shape(geometry)
    w, s, e, n = roi_bounds(geometry)
    dlat = tile_km / 110.57
    rows = max(1, math.ceil((n - s) / dlat - 1e-9))
    if rows * math.ceil((e - w) * 111.32 * 0.2 / tile_km + 1) > 200_000:
        raise ValueError("The area is too large for this tile size. Use larger tiles.")
    pg, tiles, sea = prep(g), [], 0
    for r in range(rows):
        y0 = s + r * (n - s) / rows
        y1 = s + (r + 1) * (n - s) / rows
        dlon = tile_km / max(1.0, 111.32 * math.cos(math.radians((y0 + y1) / 2)))
        cols = max(1, math.ceil((e - w) / dlon - 1e-9))
        for c in range(cols):
            b = box(w + c * (e - w) / cols, y0, w + (c + 1) * (e - w) / cols, y1)
            if not pg.intersects(b):
                continue
            part = b if pg.contains(b) else g.intersection(b)
            polys = [p for p in getattr(part, "geoms", [part]) if p.geom_type == "Polygon" and p.area > 1e-9]
            if not polys:
                continue
            if skip_sea and not _land_prepared().intersects(b):
                sea += 1
                continue
            geom = _to_plain(mapping(unary_union(polys)))
            tiles.append({"row": r, "col": c, "geometry": geom, "area_km2": round(area_km2(geom), 2)})
    if len(tiles) > max_tiles:
        raise ValueError(f"This area needs {len(tiles)} tiles of {tile_km:.0f} km; the limit is {max_tiles}. Use larger tiles or a smaller area.")
    return {"tiles": tiles, "rows": rows, "tile_km": tile_km, "sea_tiles_skipped": sea, "area_km2": round(sum(t["area_km2"] for t in tiles), 1)}
