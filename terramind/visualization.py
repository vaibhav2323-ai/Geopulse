"""Rendering helpers: PNG encoding, map overlays (warped to Web Mercator) and charts."""
from __future__ import annotations

from io import BytesIO
from typing import Any

import numpy as np
import rasterio
from rasterio.crs import CRS
from rasterio.enums import Resampling
from rasterio.warp import calculate_default_transform, reproject, transform_bounds

from .raster_analysis import Grid

WEB_MERCATOR = CRS.from_epsg(3857)


def png_bytes(arr: np.ndarray) -> bytes:
    from PIL import Image

    buf = BytesIO()
    Image.fromarray(arr).save(buf, format="PNG", compress_level=4)      # same pixels; `optimize=True` took seven times as long for files 3 % smaller
    return buf.getvalue()


def mask_to_rgba(mask: np.ndarray, color: tuple[int, int, int], alpha: int = 170) -> np.ndarray:
    out = np.zeros((*mask.shape, 4), dtype=np.uint8)
    out[mask] = (*color, alpha)
    return out


def to_rgba(arr: np.ndarray, valid: np.ndarray | None = None, alpha: int = 255) -> np.ndarray:
    if arr.ndim == 3 and arr.shape[2] == 4:
        return arr
    rgba = np.zeros((*arr.shape[:2], 4), dtype=np.uint8)
    rgba[..., :3] = arr[..., :3]
    rgba[..., 3] = alpha
    if valid is not None:
        rgba[~valid, 3] = 0
    return rgba


def overlay_for_folium(arr: np.ndarray, grid: Grid, valid: np.ndarray | None = None) -> tuple[np.ndarray, list[list[float]]]:
    """Warp an RGB/RGBA image on the UTM analysis grid to Web Mercator for folium.ImageOverlay.

    Returns (rgba_array, [[south, west], [north, east]]) so the overlay is placed correctly
    instead of stretching a UTM image over lat/lon bounds.
    """
    rgba = to_rgba(arr, valid)
    left, bottom, right, top = grid.bounds()
    dst_transform, width, height = calculate_default_transform(grid.crs, WEB_MERCATOR, grid.width, grid.height, left, bottom, right, top)
    out = np.zeros((4, height, width), dtype=np.uint8)
    for b in range(4):
        reproject(source=np.ascontiguousarray(rgba[..., b]), destination=out[b], src_transform=grid.transform, src_crs=grid.crs,
                  dst_transform=dst_transform, dst_crs=WEB_MERCATOR, resampling=Resampling.nearest, src_nodata=None)
    w = dst_transform.c
    n = dst_transform.f
    e = w + dst_transform.a * width
    s = n + dst_transform.e * height
    west, south, east, north = transform_bounds(WEB_MERCATOR, "EPSG:4326", w, s, e, n)
    return np.moveaxis(out, 0, -1), [[south, west], [north, east]]


def time_series_png(rows: list[dict], index_keys: list[str], title: str = "Index medians over the ROI") -> bytes:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from datetime import date

    fig, ax = plt.subplots(figsize=(8, 3.2), dpi=110)
    for key in index_keys:
        pts = [(date.fromisoformat(r["date"]), r.get(f"{key}_median")) for r in rows if r.get(f"{key}_median") is not None]
        if pts:
            xs, ys = zip(*pts)
            ax.plot(xs, ys, marker="o", label=key.upper())
    ax.set_title(title, fontsize=10)
    ax.grid(alpha=0.3)
    ax.legend(fontsize=8)
    fig.autofmt_xdate()
    fig.tight_layout()
    buf = BytesIO()
    fig.savefig(buf, format="png")
    plt.close(fig)
    return buf.getvalue()


def write_geotiff(path: str, arr: np.ndarray, grid: Grid, nodata: float | None = None) -> None:
    """Export an analysis layer (2-D float or uint8) as a GeoTIFF on the analysis grid."""
    data = arr if arr.ndim == 3 else arr[np.newaxis, ...]
    if arr.ndim == 3:
        data = np.moveaxis(arr, -1, 0)
    with rasterio.open(path, "w", driver="GTiff", height=grid.height, width=grid.width, count=data.shape[0],
                       dtype=data.dtype, crs=grid.crs, transform=grid.transform, nodata=nodata, compress="deflate") as dst:
        dst.write(data)


def geotiff_bytes(arr: np.ndarray, grid: Grid, nodata: float | None = None) -> bytes:
    from rasterio.io import MemoryFile

    data = np.moveaxis(arr, -1, 0) if arr.ndim == 3 else arr[np.newaxis, ...]
    with MemoryFile() as mem:
        with mem.open(driver="GTiff", height=grid.height, width=grid.width, count=data.shape[0], dtype=data.dtype,
                      crs=grid.crs, transform=grid.transform, nodata=nodata, compress="deflate") as dst:
            dst.write(data)
        return mem.read()


def describe_grid(grid: Grid) -> dict[str, Any]:
    return {"crs": str(grid.crs), "width": grid.width, "height": grid.height, "cell_size_m": round(grid.resolution_m, 2)}


# Fixed display ranges so the same colour means the same index value on every date.
INDEX_DISPLAY = {
    "ndvi": (-0.1, 0.8, "RdYlGn"),
    "ndwi": (-0.6, 0.4, "RdBu"),
    "mndwi": (-0.6, 0.4, "RdBu"),
    "ndbi": (-0.4, 0.3, "PuOr_r"),
}


def index_rgba(arr: np.ndarray, valid: np.ndarray, index: str, alpha: int = 255) -> np.ndarray:
    """Colour an index raster with a fixed, index-specific range (masked pixels transparent)."""
    from matplotlib import colormaps

    vmin, vmax, cmap_name = INDEX_DISPLAY.get(index, (-1.0, 1.0, "viridis"))
    norm = np.clip((np.nan_to_num(arr, nan=vmin) - vmin) / (vmax - vmin), 0, 1)
    rgba = (colormaps[cmap_name](norm) * 255).astype(np.uint8)
    rgba[..., 3] = alpha
    rgba[~(valid & np.isfinite(arr)), 3] = 0
    return rgba


def index_legend_html(index: str, label: str) -> str:
    """Small HTML colour bar for the fixed display range of `index`."""
    from matplotlib import colormaps

    vmin, vmax, cmap_name = INDEX_DISPLAY.get(index, (-1.0, 1.0, "viridis"))
    cmap = colormaps[cmap_name]
    stops = ", ".join("rgb({},{},{})".format(*(int(c * 255) for c in cmap(t)[:3])) for t in np.linspace(0, 1, 7))
    return (f"<div style='font-size:0.8rem'>{label}: <span style='display:inline-block;width:220px;height:10px;"
            f"background:linear-gradient(90deg,{stops});vertical-align:middle;margin:0 6px'></span>"
            f"{vmin:g} → {vmax:g}</div>")
