"""Product inspector logic on a SYNTHETIC archive shaped like a multi-file LISS-IV delivery (structure only)."""
import zipfile

import numpy as np
import pytest
import rasterio
from rasterio.transform import from_origin

from terramind.liss4_product import false_color_preview, inspect_product, safe_extract, suggest_band


def _tif(path, value, crs="EPSG:32643"):
    arr = np.full((50, 60), value, dtype=np.uint16)
    arr[:5, :5] = 0
    with rasterio.open(path, "w", driver="GTiff", height=50, width=60, count=1, dtype="uint16", crs=crs,
                       transform=from_origin(370000, 2065000, 5.8, 5.8), nodata=0) as dst:
        dst.write(arr, 1)


def test_inspect_suggest_and_false_colour(tmp_path):
    for n, v in ((2, 300), (3, 200), (4, 900)):
        _tif(tmp_path / f"BAND{n}.tif", v)
    (tmp_path / "BAND_META.txt").write_text("Satellite=RS2A\nSensor=L4MX\n")
    z = tmp_path / "product.zip"
    with zipfile.ZipFile(z, "w") as zf:
        for name in ("BAND2.tif", "BAND3.tif", "BAND4.tif", "BAND_META.txt"):
            zf.write(tmp_path / name, f"PRODUCT/{name}")
    res = inspect_product(z, tmp_path / "out")
    assert len(res["rasters"]) == 3 and len(res["metadata_files"]) == 1
    by_band = {r.suggested_band: r for r in res["rasters"]}
    assert set(by_band) == {"B2", "B3", "B4"}
    r = by_band["B4"]
    assert r.pixel_size == pytest.approx((5.8, 5.8)) and r.crs == "EPSG:32643" and r.nodata == 0 and r.dtype == "uint16"
    prev = false_color_preview({b: (by_band[b].path, 1) for b in ("B2", "B3", "B4")}, max_dim=30)
    assert prev["false_color"].shape[2] == 3
    nd = prev["ndvi_dn"][np.isfinite(prev["ndvi_dn"])]
    assert nd.size and np.median(nd) == pytest.approx((900 - 200) / 1100, abs=0.02)
    with pytest.raises(ValueError):
        false_color_preview({"B2": (by_band["B2"].path, 1)})


def test_zip_slip_rejected(tmp_path):
    z = tmp_path / "evil.zip"
    with zipfile.ZipFile(z, "w") as zf:
        zf.writestr("../escape.txt", "x")
    with pytest.raises(ValueError):
        safe_extract(z, tmp_path / "dest")


def test_suggest_band_patterns():
    assert suggest_band("L4_BAND3.tif", []) == "B3"
    assert suggest_band("scene.tif", ["B4 NIR"]) == "B4"
    assert suggest_band("scene.tif", [None]) is None
