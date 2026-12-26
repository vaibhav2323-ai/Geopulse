from datetime import date

import pytest

from terramind.sensors import LANDSAT_C2_L2, PROFILES, SENTINEL2_L2A, get_profile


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
    assert {p.provider for p in PROFILES.values()} == {"planetary-computer", "copernicus-dataspace", "aws-open-data"}


def test_landsat7_slc_off_flag():
    flags = LANDSAT_C2_L2.quality_flags({"platform": "landsat-7"}, date(2010, 5, 1))
    assert "landsat7_slc_off_stripes" in flags
    assert LANDSAT_C2_L2.quality_flags({"platform": "landsat-8"}, date(2020, 5, 1)) == []


def test_unknown_profile():
    with pytest.raises(KeyError):
        get_profile("worldview-9")


def test_removed_provider_has_no_traces_in_code():
    """v0.4.0 removed the ISRO provider completely: no module, profile, setting, UI text or API host remains."""
    from pathlib import Path

    word = "bhoo" + "nidhi"
    root = Path(__file__).resolve().parents[1]
    files = [root / "app.py", root / ".env.example", *(root / "terramind").glob("*.py"), *(root / "scripts").glob("*.py")]
    hits = [str(f.relative_to(root)) for f in files if word in f.read_text(encoding="utf-8").lower()]
    assert hits == []
