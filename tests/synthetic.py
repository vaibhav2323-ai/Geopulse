"""Synthetic Sentinel-2-like GeoTIFF scenes for SOFTWARE TESTS ONLY.

These rasters are generated in the test run to exercise the pipeline logic offline.
They are not satellite imagery and must never be presented as analytical results.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pystac
import rasterio
from rasterio.transform import from_origin
from datetime import datetime, timezone

from terramind.models import Observation
from terramind.sensors import SENTINEL2_L2A

EPSG = 32643
ORIGIN_X, ORIGIN_Y = 370000.0, 2065000.0  # inside UTM 43N near Pune
SIZE = 200
RES = 10.0


def roi_geometry(margin_px: int = 20) -> dict:
    from pyproj import Transformer

    t = Transformer.from_crs(EPSG, 4326, always_xy=True)
    x0, y1 = ORIGIN_X + margin_px * RES, ORIGIN_Y - margin_px * RES
    x1, y0 = ORIGIN_X + (SIZE - margin_px) * RES, ORIGIN_Y - (SIZE - margin_px) * RES
    pts = [t.transform(x, y) for x, y in [(x0, y0), (x1, y0), (x1, y1), (x0, y1), (x0, y0)]]
    return {"type": "Polygon", "coordinates": [[list(p) for p in pts]]}


def _write(path: Path, arr: np.ndarray, res: float = RES) -> None:
    with rasterio.open(path, "w", driver="GTiff", height=arr.shape[0], width=arr.shape[1], count=1, dtype=arr.dtype,
                       crs=f"EPSG:{EPSG}", transform=from_origin(ORIGIN_X, ORIGIN_Y, res, res), nodata=0) as dst:
        dst.write(arr, 1)


def make_scene(tmp: Path, name: str, when: str, cleared: list[tuple[int, int, int, int]], cloud_box=None,
               baseline: str = "05.11", tile: str = "43QCA", profile=SENTINEL2_L2A) -> Observation:
    """Vegetated scene; `cleared` boxes (r0, r1, c0, c1) become bare/built (low NDVI, higher SWIR)."""
    d = tmp / name
    d.mkdir(parents=True, exist_ok=True)
    refl = {"B02": np.full((SIZE, SIZE), 0.04), "B03": np.full((SIZE, SIZE), 0.07), "B04": np.full((SIZE, SIZE), 0.05),
            "B08": np.full((SIZE, SIZE), 0.40), "B11": np.full((SIZE, SIZE), 0.18)}
    for r0, r1, c0, c1 in cleared:
        refl["B02"][r0:r1, c0:c1] = 0.12
        refl["B03"][r0:r1, c0:c1] = 0.14
        refl["B04"][r0:r1, c0:c1] = 0.18
        refl["B08"][r0:r1, c0:c1] = 0.22
        refl["B11"][r0:r1, c0:c1] = 0.30
    offset = 1000 if float(baseline) >= 4.0 else 0
    b = profile.band_assets  # every archive names its files differently
    names = {"B02": b["blue"], "B03": b["green"], "B04": b["red"], "B08": b["nir"], "B11": b["swir16"]}
    assets = {}
    for band, arr in refl.items():
        dn = (arr * 10000 + offset).astype(np.uint16)
        if band == "B11":  # native 20 m band
            dn = dn[::2, ::2]
            _write(d / f"{band}.tif", dn, RES * 2)
        else:
            _write(d / f"{band}.tif", dn)
        assets[names[band]] = pystac.Asset(href=str(d / f"{band}.tif"), media_type=pystac.MediaType.COG)
    scl = np.full((SIZE // 2, SIZE // 2), 4, dtype=np.uint8)  # 4 = vegetation
    if cloud_box:
        r0, r1, c0, c1 = cloud_box
        scl[r0 // 2:r1 // 2, c0 // 2:c1 // 2] = 9
    _write(d / "SCL.tif", scl, RES * 2)
    assets[profile.mask_asset] = pystac.Asset(href=str(d / "SCL.tif"), media_type=pystac.MediaType.COG)
    geom = roi_geometry(margin_px=0)
    dt = datetime.fromisoformat(when).replace(tzinfo=timezone.utc)
    item = pystac.Item(id=name, geometry=geom, bbox=None, datetime=dt,
                       properties={"eo:cloud_cover": 1.0, "platform": "Sentinel-2B", "s2:mgrs_tile": tile,
                                   "s2:processing_baseline": baseline, "proj:epsg": EPSG, "instruments": ["msi"]},
                       collection="sentinel-2-l2a")
    for k, a in assets.items():
        item.add_asset(k, a)
    from terramind.stac_service import item_to_observation

    return item_to_observation(item, profile, roi_geometry())


def local_loader(obs: Observation):
    return pystac.Item.from_dict({k: v for k, v in obs.raw.items() if not k.startswith("_terramind")})


def local_same_day(obs: Observation):
    return [pystac.Item.from_dict(r) for r in obs.raw.get("_terramind_same_day", [])]
