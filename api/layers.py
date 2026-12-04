"""Rasters on the analysis grid → PNG overlays for the Cesium globe.

The RGBA images themselves come from the existing builders (`class_rgba`, `difference_rgba`, `intensity_rgba`,
`index_rgba`, `timeline_rgba`, `count_rgba`, the scenes' `rgb` / `false_color`). This module only re-projects
them, pixel for pixel with nearest-neighbour resampling (no new values), from the run's UTM grid to
geographic WGS84 (EPSG:4326), which is the tiling scheme Cesium's single-image provider expects, and returns
the exact geographic bounds. The original Streamlit app uses the equivalent warp to Web Mercator for Leaflet.
"""
from __future__ import annotations

import numpy as np
from rasterio.crs import CRS
from rasterio.enums import Resampling
from rasterio.warp import calculate_default_transform, reproject

from terramind.raster_analysis import Grid
from terramind.visualization import png_bytes, to_rgba

WGS84 = CRS.from_epsg(4326)


def warp_to_wgs84(arr: np.ndarray, grid: Grid, valid: np.ndarray | None = None) -> tuple[np.ndarray, list[float]]:
    rgba = to_rgba(arr, valid)
    left, bottom, right, top = grid.bounds()
    dst_transform, width, height = calculate_default_transform(grid.crs, WGS84, grid.width, grid.height, left, bottom, right, top)
    out = np.zeros((4, height, width), dtype=np.uint8)
    for b in range(4):
        reproject(source=np.ascontiguousarray(rgba[..., b]), destination=out[b], src_transform=grid.transform, src_crs=grid.crs,
                  dst_transform=dst_transform, dst_crs=WGS84, resampling=Resampling.nearest, src_nodata=None)
    west, north = dst_transform.c, dst_transform.f
    east, south = west + dst_transform.a * width, north + dst_transform.e * height
    return np.moveaxis(out, 0, -1), [west, south, east, north]


def overlay(arr: np.ndarray, grid: Grid, valid: np.ndarray | None = None) -> dict:
    img, bounds = warp_to_wgs84(arr, grid, valid)
    return {"png": png_bytes(img), "bounds": bounds, "width": int(img.shape[1]), "height": int(img.shape[0]),
            "source_crs": str(grid.crs), "source_cell_m": round(grid.resolution_m, 2), "crs": "EPSG:4326"}
