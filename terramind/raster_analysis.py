"""Read, align and compare optical satellite bands for an ROI.

Sensor-aware: band roles, radiometric scaling and cloud masking come from
`terramind.sensors.SensorProfile`. Sentinel-2 remains the default so the v0.2
call signatures (`make_grid`, `load_scene`, `compare_scenes`) keep working.
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
import math
from typing import Any, Iterable

from affine import Affine
import numpy as np
import rasterio
from rasterio.crs import CRS
from rasterio.enums import Resampling
from rasterio.features import geometry_mask
from rasterio.io import MemoryFile
from rasterio.transform import from_origin
from rasterio.vrt import WarpedVRT
from rasterio.warp import transform_bounds, transform_geom

from . import blockstore, resources, vitals
from .geo import roi_bounds, utm_epsg
from .sensors import INDEX_DEFINITIONS, SENTINEL2_L2A, SensorProfile

S2_SCL_EXCLUDE = [0, 1, 3, 8, 9, 10, 11]  # nodata, saturated, shadow, cloud med/high, cirrus, snow
LANDSAT_QA_EXCLUDE_BITS = [0, 1, 2, 3, 4, 5]  # fill, dilated cloud, cirrus, cloud, shadow, snow


@dataclass
class Grid:
    crs: CRS
    transform: Any
    width: int
    height: int
    pixel_area_m2: float

    @property
    def resolution_m(self) -> float:
        return math.sqrt(self.pixel_area_m2)

    @property
    def km2(self) -> float:
        return self.width * self.height * self.pixel_area_m2 / 1e6

    def cells_of(self, polygon) -> tuple[tuple[slice, slice], np.ndarray]:
        """The part of the grid around a polygon, and which of its cells lie inside. Much faster than a mask of the whole grid."""
        from rasterio.features import geometry_mask
        from rasterio.windows import from_bounds, transform as transform_of

        w = from_bounds(*polygon.bounds, transform=self.transform)
        r0, c0 = max(0, math.floor(w.row_off) - 1), max(0, math.floor(w.col_off) - 1)
        r1, c1 = min(self.height, math.ceil(w.row_off + w.height) + 1), min(self.width, math.ceil(w.col_off + w.width) + 1)
        part = (slice(r0, r1), slice(c0, c1))
        return part, geometry_mask([polygon.__geo_interface__], out_shape=(r1 - r0, c1 - c0), transform=transform_of(((r0, r1), (c0, c1)), self.transform), invert=True)

    def bounds(self) -> tuple[float, float, float, float]:
        left, top = self.transform.c, self.transform.f
        return left, top + self.transform.e * self.height, left + self.transform.a * self.width, top

    def wgs84_bounds(self) -> tuple[float, float, float, float]:
        return transform_bounds(self.crs, "EPSG:4326", *self.bounds(), densify_pts=21)


def _utm_crs(lon: float, lat: float) -> CRS:
    """Kept for backward compatibility with v0.2."""
    return CRS.from_epsg(utm_epsg(lon, lat))


def make_grid(geometry: dict, resolution_m: float = 10.0, max_dimension: int = 1400) -> Grid:
    """Common analysis grid in local UTM covering the ROI bounds.

    If the ROI would exceed `max_dimension` pixels the cell size is enlarged; the
    effective resolution is reported through `Grid.resolution_m` so the UI never
    implies more detail than was analysed.
    """
    west, south, east, north = roi_bounds(geometry)
    lon0, lat0 = (west + east) / 2, (south + north) / 2
    dst_crs = _utm_crs(lon0, lat0)
    left, bottom, right, top = transform_bounds("EPSG:4326", dst_crs, west, south, east, north, densify_pts=21)
    span_x, span_y = max(1.0, right - left), max(1.0, top - bottom)
    width = max(1, math.ceil(span_x / resolution_m))
    height = max(1, math.ceil(span_y / resolution_m))
    scale = max(1.0, width / max_dimension, height / max_dimension)
    width = max(1, math.ceil(width / scale))
    height = max(1, math.ceil(height / scale))
    xres, yres = span_x / width, span_y / height
    transform = from_origin(left, top, xres, yres)
    return Grid(dst_crs, transform, width, height, xres * yres)


def roi_mask(geometry: dict, grid: Grid) -> np.ndarray:
    """True for grid cells inside the ROI polygon (so non-rectangular ROIs are respected)."""
    geom_proj = transform_geom("EPSG:4326", grid.crs, geometry)
    return geometry_mask([geom_proj], out_shape=(grid.height, grid.width), transform=grid.transform, invert=True, all_touched=True)


def read_band(href: str, grid: Grid, resampling: Resampling = Resampling.bilinear) -> np.ndarray:
    """Read one raster band warped onto `grid` (reads only the blocks it needs). NaN = nodata."""
    with resources.IMAGES(), vitals.timed("image read"):
        return _read_band(href, grid, resampling)


def _read_band(href: str, grid: Grid, resampling: Resampling) -> np.ndarray:
    options = {"GDAL_DISABLE_READDIR_ON_OPEN": "EMPTY_DIR", "GDAL_HTTP_MAX_RETRY": "4", "GDAL_HTTP_RETRY_DELAY": "2"}
    if str(href).startswith("s3://eodata/"):
        # Copernicus Data Space S3 store: keys come from the user's .env (raises a clear error if missing).
        from .copernicus_service import prepare_gdal_path

        href = prepare_gdal_path(href)
    if str(href).startswith("https://") and blockstore.enabled():
        out = _read_stored(str(href), grid, resampling)
        if out is not None:
            return out
    with rasterio.Env(**options):
        with rasterio.open(href) as src:
            nodata = src.nodata
            with WarpedVRT(
                src,
                crs=grid.crs,
                transform=grid.transform,
                width=grid.width,
                height=grid.height,
                resampling=resampling,
                src_nodata=nodata,
                nodata=nodata if nodata is not None else 0,
            ) as vrt:
                data = vrt.read(1, masked=True)
    out = data.astype(np.float32).filled(np.nan)
    return out


def _read_stored(href: str, grid: Grid, resampling: Resampling) -> np.ndarray | None:
    """The same as `read_band`, from the stored blocks of the archive. None when the image is not cut into blocks or a coarser copy of it is enough."""
    i = blockstore.info(href)
    if not i["crs"] or i["gcps"] or not blockstore.usable(i):
        return None
    crs, t = CRS.from_wkt(i["crs"]), Affine(*i["transform"])
    left, bottom, right, top = transform_bounds(grid.crs, crs, *grid.bounds(), densify_pts=51)
    w, h = (right - left) / abs(t.a), (top - bottom) / abs(t.e)
    if w > 1.05 * grid.width or h > 1.05 * grid.height:       # the archive has smaller copies for coarse grids, and those are what GDAL reads then
        return None
    c0, r0 = ~t * (left, top)
    c1, r1 = ~t * (right, bottom)
    r0, r1, c0, c1 = max(0, math.floor(r0) - 8), min(i["height"], math.ceil(r1) + 8), max(0, math.floor(c0) - 8), min(i["width"], math.ceil(c1) + 8)
    if r1 <= r0 or c1 <= c0:
        return np.full((grid.height, grid.width), np.nan, np.float32)
    a = blockstore.read(href, r0, r1, c0, c1)
    nodata = i["nodata"]
    with MemoryFile() as mem:
        with mem.open(driver="GTiff", width=a.shape[1], height=a.shape[0], count=1, dtype=a.dtype, crs=crs, transform=t * Affine.translation(c0, r0), nodata=nodata) as dst:
            dst.write(a, 1)
        with mem.open() as src, WarpedVRT(src, crs=grid.crs, transform=grid.transform, width=grid.width, height=grid.height, resampling=resampling, src_nodata=nodata,
                                          nodata=nodata if nodata is not None else 0) as vrt:
            return vrt.read(1, masked=True).astype(np.float32).filled(np.nan)


def _read_asset(item: Any, asset_key: str, grid: Grid, resampling: Resampling = Resampling.bilinear) -> np.ndarray:
    if asset_key not in item.assets:
        raise RuntimeError(f"The selected satellite item has no '{asset_key}' asset.")
    return read_band(item.assets[asset_key].href, grid, resampling)


def read_reflectance(item: Any, role: str, grid: Grid, profile: SensorProfile = SENTINEL2_L2A) -> np.ndarray:
    asset_key = profile.band_assets[role]
    dn = _read_asset(item, asset_key, grid)
    dn[dn <= 0] = np.nan  # 0 is nodata for S2 L2A and Landsat C2 L2
    scale, offset = profile.scale_offset(getattr(item, "properties", {}) or {}, role)
    return dn * scale + offset


def clear_mask(item: Any, grid: Grid, profile: SensorProfile = SENTINEL2_L2A) -> tuple[np.ndarray, bool]:
    """(clear, mask_available). Clear = usable pixel per the provider quality layer."""
    shape = (grid.height, grid.width)
    if profile.mask_method == "none" or not profile.mask_asset or profile.mask_asset not in item.assets:
        return np.ones(shape, dtype=bool), False
    raw = _read_asset(item, profile.mask_asset, grid, Resampling.nearest)
    finite = np.isfinite(raw)
    values = np.where(finite, raw, 0).astype(np.uint32)
    if profile.mask_method == "s2_scl":
        return finite & ~np.isin(values, S2_SCL_EXCLUDE), True
    if profile.mask_method == "landsat_qa_pixel":
        bad = np.zeros(shape, dtype=bool)
        for bit in LANDSAT_QA_EXCLUDE_BITS:
            bad |= (values >> bit) & 1 == 1
        return finite & ~bad, True
    return np.ones(shape, dtype=bool), False


def normalized_difference(a: np.ndarray, b: np.ndarray, valid: np.ndarray | None = None) -> np.ndarray:
    out = np.full(a.shape, np.nan, dtype=np.float32)
    denom = a + b
    ok = np.isfinite(a) & np.isfinite(b) & (np.abs(denom) > 1e-6)
    if valid is not None:
        ok &= valid
    out[ok] = (a[ok] - b[ok]) / denom[ok]
    return np.clip(out, -1, 1)


def compute_index(name: str, bands: dict[str, np.ndarray], valid: np.ndarray | None = None) -> np.ndarray:
    definition = INDEX_DEFINITIONS[name]
    first, second = definition["bands"]
    return normalized_difference(bands[first], bands[second], valid)


def _stretch_rgb(red: np.ndarray, green: np.ndarray, blue: np.ndarray, valid: np.ndarray) -> np.ndarray:
    channels = []
    for band in (red, green, blue):
        vals = band[valid & np.isfinite(band)]
        if vals.size == 0:
            channels.append(np.zeros_like(band, dtype=np.uint8))
            continue
        lo, hi = np.nanpercentile(vals, [2, 98])
        if not np.isfinite(lo) or not np.isfinite(hi) or hi <= lo:
            hi = lo + 1e-6
        scaled = np.clip((band - lo) / (hi - lo), 0, 1)
        channels.append(np.nan_to_num(scaled * 255, nan=0).astype(np.uint8))
    return np.dstack(channels)


def load_scene(
    item: Any,
    grid: Grid,
    profile: SensorProfile = SENTINEL2_L2A,
    indices: Iterable[str] = ("ndvi",),
    roi_geometry: dict | None = None,
    keep_bands: bool = False,
) -> dict:
    """Read the bands needed for `indices` plus RGB, apply the quality mask and compute indices.

    Returns a dict with keys: rgb, false_color, valid, indices{name: array}, ndvi (if requested,
    for v0.2 compatibility), clear_fraction, mask_available, index_stats.
    """
    requested = [i for i in indices if i in profile.supported_indices]
    needed_roles = {"red", "green"}
    if "blue" in profile.band_assets:
        needed_roles.add("blue")
    if "nir" in profile.band_assets:
        needed_roles.add("nir")
    for name in requested:
        needed_roles.update(INDEX_DEFINITIONS[name]["bands"])
    roles = sorted(needed_roles)
    with ThreadPoolExecutor(4) as pool:      # most of the time is spent waiting for the archive
        mask = pool.submit(clear_mask, item, grid, profile)
        bands = dict(zip(roles, pool.map(lambda role: read_reflectance(item, role, grid, profile), roles)))
        clear, mask_available = mask.result()
    inside = roi_mask(roi_geometry, grid) if roi_geometry else np.ones((grid.height, grid.width), dtype=bool)

    data_ok = np.ones_like(clear)
    for arr in bands.values():
        data_ok &= np.isfinite(arr)
    valid = clear & data_ok & inside

    index_arrays = {name: compute_index(name, bands, valid) for name in requested}
    rgb_valid = clear & inside & np.isfinite(bands["red"]) & np.isfinite(bands["green"])
    if "blue" in bands:
        rgb = _stretch_rgb(bands["red"], bands["green"], bands["blue"], rgb_valid)
    else:
        rgb = None
    false_color = _stretch_rgb(bands["nir"], bands["red"], bands["green"], rgb_valid) if "nir" in bands else None

    inside_count = int(inside.sum())
    clear_fraction = float((valid).sum() / inside_count) if inside_count else 0.0
    stats = {}
    for name, arr in index_arrays.items():
        vals = arr[valid & np.isfinite(arr)]
        stats[name] = {
            "median": float(np.median(vals)) if vals.size else None,
            "p10": float(np.percentile(vals, 10)) if vals.size else None,
            "p90": float(np.percentile(vals, 90)) if vals.size else None,
            "valid_pixels": int(vals.size),
        }
    result = {
        "rgb": rgb if rgb is not None else false_color,
        "true_color_available": rgb is not None,
        "false_color": false_color,
        "valid": valid,
        "inside": inside,
        "indices": index_arrays,
        "clear_fraction": clear_fraction,
        "mask_available": mask_available,
        "index_stats": stats,
    }
    if keep_bands:
        result["bands"], result["clear"] = bands, clear
    if "ndvi" in index_arrays:
        result["ndvi"] = index_arrays["ndvi"]
    return result


def diverging_colormap(delta: np.ndarray, valid: np.ndarray, threshold: float) -> np.ndarray:
    """Brown/red for decreases, teal/green for increases, grey for invalid; magnitude-scaled."""
    out = np.full((*delta.shape, 3), 245, dtype=np.uint8)
    scale = max(threshold * 2.5, 0.01)
    mag = np.clip(np.abs(np.nan_to_num(delta)) / scale, 0, 1)
    neg = valid & (np.nan_to_num(delta) < 0)
    pos = valid & (np.nan_to_num(delta) > 0)
    # decrease: white -> (178, 24, 43)
    for c, target in enumerate((178, 24, 43)):
        out[..., c] = np.where(neg, (245 + (target - 245) * mag).astype(np.uint8), out[..., c])
    for c, target in enumerate((1, 102, 94)):
        out[..., c] = np.where(pos, (245 + (target - 245) * mag).astype(np.uint8), out[..., c])
    out[~valid] = [90, 90, 90]
    return out


def _index_array(scene: dict, index: str) -> np.ndarray | None:
    arr = (scene.get("indices") or {}).get(index)
    return arr if arr is not None else scene.get(index)


# NDVI only says something about plants where there are plants. Water, wet ground and shadow also change their NDVI strongly from date to date.
VEGETATION_MIN_NDVI = 0.2


def compare_scenes(before: dict, after: dict, grid: Grid, threshold: float = 0.18, index: str = "ndvi") -> dict:
    """Pixel-wise index difference between two co-registered scenes on the same grid.

    `changed_mask` uses |delta| >= threshold; `loss_mask` / `gain_mask` separate direction.
    For NDVI a pixel must also have been vegetated (NDVI >= 0.2) on at least one of the two dates.
    """
    b_arr, a_arr = _index_array(before, index), _index_array(after, index)
    if b_arr is None or a_arr is None:
        raise RuntimeError(f"Index '{index}' was not computed for both observations.")
    valid = before["valid"] & after["valid"] & np.isfinite(b_arr) & np.isfinite(a_arr)
    if not np.any(valid):
        raise RuntimeError("No overlapping clear pixels were available for comparison. Try another date range or a lower cloud threshold.")
    signed = np.where(valid, a_arr - b_arr, np.nan).astype(np.float32)
    delta = np.abs(signed)
    changed = valid & (delta >= threshold)
    meaningful = valid
    if index == "ndvi":
        meaningful = valid & (np.maximum(np.nan_to_num(b_arr, nan=-1), np.nan_to_num(a_arr, nan=-1)) >= VEGETATION_MIN_NDVI)
        changed &= meaningful
    loss = changed & (signed < 0)
    gain = changed & (signed > 0)
    valid_count = int(valid.sum())
    changed_count = int(changed.sum())
    changed_pct = 100.0 * changed_count / valid_count if valid_count else 0.0
    area_ha = changed_count * grid.pixel_area_m2 / 10000.0
    heat = np.zeros((*delta.shape, 3), dtype=np.uint8)
    intensity = np.clip(np.nan_to_num(delta) / max(threshold * 2.5, 0.01), 0, 1)
    heat[..., 0] = (255 * intensity).astype(np.uint8)
    heat[..., 1] = (90 * (1 - intensity)).astype(np.uint8)
    heat[..., 2] = 40
    heat[~valid] = [55, 55, 55]
    mean_abs = float(np.nanmean(delta[valid]))
    return {
        "index": index,
        "valid": valid,
        "meaningful": meaningful,
        "delta": delta,
        "signed_delta": signed,
        "changed_mask": changed,
        "loss_mask": loss,
        "gain_mask": gain,
        "heatmap": heat,
        "diverging": diverging_colormap(signed, valid, threshold),
        "valid_pixels": valid_count,
        "changed_pixels": changed_count,
        "loss_pixels": int(loss.sum()),
        "gain_pixels": int(gain.sum()),
        "changed_pct": changed_pct,
        "estimated_area_ha": area_ha,
        "loss_area_ha": int(loss.sum()) * grid.pixel_area_m2 / 10000.0,
        "gain_area_ha": int(gain.sum()) * grid.pixel_area_m2 / 10000.0,
        "mean_abs_change": mean_abs,
        "mean_abs_ndvi_change": mean_abs if index == "ndvi" else None,
        "mean_signed_change": float(np.nanmean(signed[valid])),
        "threshold": threshold,
    }


MAX_UPLOAD_PIXELS = 24_000_000
UPLOAD_FORMATS = ("PNG", "JPEG", "WEBP", "TIFF", "BMP")


def open_upload(f):
    """An uploaded picture. Its size is read from the header before anything is unpacked: a file of a few kilobytes can hold a picture that needs gigabytes of memory."""
    from PIL import Image, ImageFile

    ImageFile.LOAD_TRUNCATED_IMAGES = False         # the library for PDF reports switches this on for the whole program; half a picture would then be compared as if the rest had changed
    try:
        im = Image.open(f, formats=UPLOAD_FORMATS)
        if im.width * im.height > MAX_UPLOAD_PIXELS:
            raise ValueError(f"An image has {im.width} by {im.height} pixels. At most {MAX_UPLOAD_PIXELS // 1_000_000} million pixels are possible.")
        return im.convert("RGB")
    except (OSError, SyntaxError, Image.DecompressionBombError):
        raise ValueError("This file is not a picture that can be read. Use PNG, JPEG, WebP or TIFF.") from None


def compare_uploaded_images(before_image, after_image, threshold: float = 0.18) -> dict:
    """Non-geospatial fallback for demonstrating the interface with a supplied image pair."""
    before = open_upload(before_image)
    after = open_upload(after_image).resize(before.size)
    a = np.asarray(before, dtype=np.float32) / 255.0
    b = np.asarray(after, dtype=np.float32) / 255.0
    delta = np.mean(np.abs(b - a), axis=2)
    changed = delta >= threshold
    pct = 100.0 * float(changed.mean())
    display = np.zeros_like(np.asarray(before))
    display[..., 0] = np.clip(delta / max(threshold * 2.5, 0.01), 0, 1) * 255
    display[..., 1] = 70
    display[..., 2] = 30
    return {
        "before_rgb": np.asarray(before),
        "after_rgb": np.asarray(after),
        "heatmap": display.astype(np.uint8),
        "changed_pct": pct,
        "estimated_area_ha": None,
        "mean_abs_ndvi_change": None,
        "changed_pixels": int(changed.sum()),
        "valid_pixels": int(changed.size),
        "note": "Image-pair fallback only: no georeferencing, satellite provenance, NDVI or physical area measurement is available.",
    }
