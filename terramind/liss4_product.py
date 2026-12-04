"""Inspect a real Resourcesat LISS-IV product (ZIP or GeoTIFFs) before any analysis.

The handbook rule applies: do not assume band order, scale, nodata or packaging. This
module (1) safely extracts an archive, (2) reports every raster's actual metadata
(size, band count, CRS, pixel size, dtype, nodata, descriptions, tags) and text
metadata files, (3) *suggests* a band mapping from file names/descriptions, which the
user must confirm, and (4) renders a false-colour preview (NIR, Red, Green) and a
DN-based NDVI only for the bands the user confirmed.
"""
from __future__ import annotations

from dataclasses import dataclass, field
import os
from pathlib import Path
import re
import tempfile
from typing import Any
import zipfile

import numpy as np
import rasterio
from rasterio.enums import Resampling

RASTER_EXT = (".tif", ".tiff", ".img", ".jp2")
META_EXT = (".txt", ".xml", ".met", ".json", ".meta")
LISS4_BANDS = {
    "B2": "Green (0.52-0.59 um)",
    "B3": "Red (0.62-0.68 um)",
    "B4": "NIR (0.77-0.86 um)",
}


@dataclass
class RasterInfo:
    path: str
    name: str
    width: int
    height: int
    count: int
    dtype: str
    crs: str | None
    pixel_size: tuple[float, float] | None
    nodata: float | None
    descriptions: list[str | None]
    scales: list[float]
    offsets: list[float]
    tags: dict[str, Any] = field(default_factory=dict)
    suggested_band: str | None = None

    def as_row(self) -> dict:
        return {
            "file": self.name, "width": self.width, "height": self.height, "bands": self.count, "dtype": self.dtype,
            "crs": self.crs, "pixel_size": None if not self.pixel_size else f"{self.pixel_size[0]:.3f} x {self.pixel_size[1]:.3f}",
            "nodata": self.nodata, "descriptions": "; ".join(str(d) for d in self.descriptions if d) or "-",
            "scale/offset": ", ".join(f"{s}/{o}" for s, o in zip(self.scales, self.offsets)),
            "suggested_band": self.suggested_band or "-",
        }


def safe_extract(archive_path: str | Path, dest: str | Path) -> list[Path]:
    """Extract a ZIP while rejecting absolute paths / path traversal (zip-slip)."""
    dest = Path(dest).resolve()
    out = []
    with zipfile.ZipFile(archive_path) as zf:
        for member in zf.infolist():
            if member.is_dir():
                continue
            target = (dest / member.filename).resolve()
            if not str(target).startswith(str(dest) + os.sep):
                raise ValueError(f"Unsafe path in archive: {member.filename}")
            target.parent.mkdir(parents=True, exist_ok=True)
            with zf.open(member) as src, open(target, "wb") as dst:
                dst.write(src.read())
            out.append(target)
    return out


def suggest_band(name: str, descriptions: list[str | None]) -> str | None:
    text = " ".join([name] + [d or "" for d in descriptions]).upper()
    for band in ("B2", "B3", "B4"):
        n = band[1]
        if re.search(rf"(BAND[_\- ]?{n}|\bB{n}\b|_B{n}[_.]|BAND{n})", text):
            return band
    return None


def inspect_raster(path: str | Path) -> RasterInfo:
    with rasterio.open(path) as src:
        res = (abs(src.transform.a), abs(src.transform.e)) if src.transform else None
        info = RasterInfo(
            path=str(path), name=Path(path).name, width=src.width, height=src.height, count=src.count,
            dtype=src.dtypes[0], crs=src.crs.to_string() if src.crs else None, pixel_size=res, nodata=src.nodata,
            descriptions=list(src.descriptions), scales=list(src.scales), offsets=list(src.offsets),
            tags={k: v for k, v in src.tags().items()},
        )
    info.suggested_band = suggest_band(info.name, info.descriptions)
    return info


def inspect_product(path: str | Path, workdir: str | Path | None = None) -> dict[str, Any]:
    """Inspect a ZIP archive or single raster. Returns rasters, metadata files and warnings."""
    path = Path(path)
    workdir = Path(workdir or tempfile.mkdtemp(prefix="terramind_liss4_"))
    files = safe_extract(path, workdir) if zipfile.is_zipfile(path) else [path]
    rasters, metadata, errors = [], [], []
    for f in sorted(files):
        low = f.name.lower()
        if low.endswith(RASTER_EXT):
            try:
                rasters.append(inspect_raster(f))
            except Exception as exc:
                errors.append(f"{f.name}: {exc}")
        elif low.endswith(META_EXT):
            try:
                metadata.append({"file": f.name, "path": str(f), "preview": f.read_text(errors="replace")[:4000]})
            except OSError as exc:
                errors.append(f"{f.name}: {exc}")
    warnings = []
    crs_set = {r.crs for r in rasters}
    if len(crs_set) > 1:
        warnings.append("Rasters use different CRSs; they must be reprojected before band stacking.")
    sizes = {(r.width, r.height) for r in rasters}
    if len(sizes) > 1:
        warnings.append("Rasters have different dimensions; check whether some are browse/quick-look images.")
    if not rasters:
        warnings.append("No readable raster found in this product.")
    if any(r.crs is None for r in rasters):
        warnings.append("At least one raster has no CRS (not georeferenced); do not compute areas from it.")
    return {"workdir": str(workdir), "rasters": rasters, "metadata_files": metadata, "errors": errors, "warnings": warnings,
            "all_files": [str(f.relative_to(workdir)) if str(f).startswith(str(workdir)) else f.name for f in files]}


def _read_downsampled(path: str, band: int, max_dim: int) -> tuple[np.ndarray, float | None]:
    with rasterio.open(path) as src:
        scale = max(1.0, src.width / max_dim, src.height / max_dim)
        out_shape = (max(1, int(src.height / scale)), max(1, int(src.width / scale)))
        arr = src.read(band, out_shape=out_shape, resampling=Resampling.average, masked=True).astype(np.float32)
        return arr.filled(np.nan), src.nodata


def false_color_preview(band_sources: dict[str, tuple[str, int]], max_dim: int = 1200) -> dict[str, Any]:
    """band_sources maps 'B2'/'B3'/'B4' to (raster path, band number) *as confirmed by the user*.

    Returns false colour (NIR, Red, Green) uint8 RGB and a DN-based NDVI (relative only).
    """
    missing = [b for b in ("B2", "B3", "B4") if b not in band_sources]
    if missing:
        raise ValueError(f"Confirm a source for every LISS-IV band; missing {missing}.")
    arrays = {b: _read_downsampled(p, i, max_dim)[0] for b, (p, i) in band_sources.items()}
    shapes = {a.shape for a in arrays.values()}
    if len(shapes) != 1:
        raise ValueError(f"Band arrays have different shapes {shapes}; co-register before compositing.")
    valid = np.all([np.isfinite(a) & (a > 0) for a in arrays.values()], axis=0)

    def stretch(a):
        vals = a[valid]
        if vals.size == 0:
            return np.zeros(a.shape, dtype=np.uint8)
        lo, hi = np.percentile(vals, [2, 98])
        hi = hi if hi > lo else lo + 1
        return (np.clip((np.nan_to_num(a) - lo) / (hi - lo), 0, 1) * 255).astype(np.uint8)

    rgb = np.dstack([stretch(arrays["B4"]), stretch(arrays["B3"]), stretch(arrays["B2"])])
    rgb[~valid] = 0
    nir, red = arrays["B4"], arrays["B3"]
    ndvi = np.full(nir.shape, np.nan, dtype=np.float32)
    ok = valid & ((nir + red) > 0)
    ndvi[ok] = (nir[ok] - red[ok]) / (nir[ok] + red[ok])
    return {"false_color": rgb, "ndvi_dn": ndvi, "valid_fraction": float(valid.mean()),
            "note": "False colour composite (R=NIR B4, G=Red B3, B=Green B2). NDVI here uses raw DNs "
                    "(no radiometric calibration) and is a relative signal only."}
