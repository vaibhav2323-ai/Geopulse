from datetime import date

import pytest

from terramind.sensors import LANDSAT_C2_L2, LISS4_MX70, SENTINEL2_L2A, get_profile


def test_sentinel2_baseline_offset():
    # Processing baseline >= 04.00 adds BOA_ADD_OFFSET = -1000 DN (verified: live items use 05.11-05.13).
    scale, offset = SENTINEL2_L2A.scale_offset({"s2:processing_baseline": "05.11"}, "red")
    assert scale == pytest.approx(1e-4)
    assert offset == pytest.approx(-0.1)
    assert SENTINEL2_L2A.scale_offset({"s2:processing_baseline": "03.01"}, "red")[1] == 0.0


def test_landsat_scale_offset_from_stac_metadata():
    # raster:bands for landsat-c2-l2 red: scale 0.0000275, offset -0.2 (checked against the live collection).
    assert LANDSAT_C2_L2.scale_offset({}, "red") == (0.0000275, -0.2)


def test_supported_indices_respect_bands():
    assert set(SENTINEL2_L2A.supported_indices) == {"ndvi", "ndwi", "mndwi", "ndbi"}
    assert set(LISS4_MX70.supported_indices) == {"ndvi", "ndwi"}  # no SWIR, no blue
    assert "blue" not in LISS4_MX70.band_assets


def test_landsat7_slc_off_flag():
    flags = LANDSAT_C2_L2.quality_flags({"platform": "landsat-7"}, date(2010, 5, 1))
    assert "landsat7_slc_off_stripes" in flags
    assert LANDSAT_C2_L2.quality_flags({"platform": "landsat-8"}, date(2020, 5, 1)) == []


def test_unknown_profile():
    with pytest.raises(KeyError):
        get_profile("worldview-9")
