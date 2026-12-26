"""Land-cover transition (v0.6.0). Offline: a fake STAC catalogue and synthetic class rasters test the arithmetic,
the job, the API and the report. They do not test the live Impact Observatory product (see FOUR_ROI_VALIDATION.md)."""
from __future__ import annotations

from datetime import datetime
from types import SimpleNamespace

import numpy as np
import pytest

from terramind import landcover_transition as lt


def test_matrix_counts_areas_and_excludes_nodata_and_clouds():
    a = np.array([[1, 1, 2, 2], [5, 5, 7, 0], [11, 11, 10, 1]], dtype=np.uint8)
    b = np.array([[1, 7, 2, 7], [5, 7, 7, 1], [2, 11, 1, 1]], dtype=np.uint8)
    roi = np.ones_like(a, dtype=bool)
    r = lt.transition_matrix(a, b, roi, pixel_area_m2=100.0)  # 100 m² = 0.01 ha per pixel
    assert r["roi_pixels"] == 12
    assert r["comparable_pixels"] == 10  # one nodata (0) and one 'clouds' (10) excluded
    assert r["not_comparable_area_ha"] == pytest.approx(0.02)
    assert r["changed_area_ha"] == pytest.approx(0.04)  # 1→7, 2→7, 5→7, 11→2
    assert r["changed_pct_of_comparable"] == pytest.approx(40.0)
    groups = {g["key"]: g for g in r["groups"]}
    assert groups["to_built"]["pixels"] == 3
    assert groups["water_loss"]["pixels"] == 0
    assert sum(g["pixels"] for g in r["groups"]) == 4  # every changed pixel belongs to exactly one group
    assert sum(t["pixels"] for t in r["transitions"]) == r["comparable_pixels"]


def test_group_raster_codes_and_nodata():
    a = np.array([[1, 7, 0]], dtype=np.uint8)
    b = np.array([[7, 7, 7]], dtype=np.uint8)
    g = lt.group_raster(a, b, np.ones_like(a, dtype=bool))
    assert g.tolist() == [[lt.GROUP_CODES["to_built"], 1, 0]]


def test_findings_use_only_computed_values():
    a = np.full((10, 10), 11, dtype=np.uint8)
    b = a.copy()
    b[:3] = 7
    r = lt.transition_matrix(a, b, np.ones_like(a, dtype=bool), 100.0)
    text = " ".join(lt.findings(r, 2018, 2023))
    assert "0.3 ha" in text and "30.0%" in text and "classification error" in text


# --- job and API -------------------------------------------------------------------------------------------------

class _Item(SimpleNamespace):
    pass


class FakeCatalog:
    def get_collection(self, _):
        return SimpleNamespace(extent=SimpleNamespace(temporal=SimpleNamespace(intervals=[[datetime(2017, 1, 1), datetime(2023, 12, 31)]])))

    def search(self, *, datetime, **_):
        year = int(datetime[:4])
        return SimpleNamespace(items=lambda: [_Item(id=f"lulc-{year}-tileA", year=year)])


def fake_reader(item, grid):
    arr = np.full((grid.height, grid.width), 11, dtype=np.uint8)  # rangeland
    if item.year >= 2022:
        arr[: grid.height // 4] = 7  # top quarter becomes built area
    return arr


@pytest.fixture
def client(tmp_path, monkeypatch):
    pytest.importorskip("fastapi")
    from fastapi.testclient import TestClient
    monkeypatch.setenv("TERRAMIND_DB_PATH", str(tmp_path / "api.sqlite"))
    monkeypatch.setenv("TERRAMIND_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("TERRAMIND_SERVE_FRONTEND", "0")
    from terramind_api import main
    from terramind_api.jobs import RUNNER
    monkeypatch.setattr(RUNNER, "landcover_catalog", FakeCatalog())
    monkeypatch.setattr(RUNNER, "landcover_reader", fake_reader)
    with TestClient(main.app, raise_server_exceptions=False) as c:
        yield c


GEOM = {"type": "Polygon", "coordinates": [[[73.75, 18.63], [73.76, 18.63], [73.76, 18.64], [73.75, 18.64], [73.75, 18.63]]]}


def test_landcover_investigation_end_to_end(client):
    body = {"roi_name": "LC test", "geometry": GEOM, "start": "2020-01-01", "end": "2026-11-30", "analysis_type": "landcover"}
    j = client.post("/api/investigations?sync=true", json=body).json()
    inv = j["investigation_id"]
    job = client.get(f"/api/investigations/{inv}").json()
    assert job["status"] == "succeeded", job
    m = client.get(f"/api/investigations/{inv}/results").json()
    assert m["kind"] == "landcover" and m["data_origin"] == "test"
    assert (m["year_before"], m["year_after"]) == (2020, 2023)  # end year clamped to the product's last year
    assert m["items_before"] == ["lulc-2020-tileA"] and m["items_after"] == ["lulc-2023-tileA"]
    res = m["result"]
    assert res["comparable_pct_of_roi"] == 100.0
    assert 20 <= res["changed_pct_of_comparable"] <= 30
    built = next(g for g in res["groups"] if g["key"] == "to_built")
    assert built["area_ha"] == pytest.approx(res["changed_area_ha"])
    files = {e["file"] for e in m["exports"]}
    assert {"landcover_2020.tif", "landcover_2023.tif", "landcover_transition_groups.tif", "landcover_transitions.csv", "landcover_report.html"} <= files
    rep = client.get(f"/api/reports/{inv}").text
    assert "Rangeland" in rep and "Built area" in rep and "not ground truth" in rep
    assert client.get(f"/api/investigations/{inv}/layers/{m['layers']['transitions']['file']}").status_code == 200
    # spectral-only tools refuse politely
    assert client.get(f"/api/investigations/{inv}/observations").status_code == 404
    assert client.get(f"/api/investigations/{inv}/history").status_code == 400


def test_landcover_needs_two_years(client):
    body = {"roi_name": "LC", "geometry": GEOM, "start": "2026-01-01", "end": "2026-06-30", "analysis_type": "landcover"}
    inv = client.post("/api/investigations?sync=true", json=body).json()["investigation_id"]
    job = client.get(f"/api/investigations/{inv}").json()
    # both years clamp to 2023, so the earlier year steps back to 2022
    assert job["status"] == "succeeded"
    assert client.get(f"/api/investigations/{inv}/results").json()["year_before"] == 2022


def test_osm_context_is_not_an_investigation(client):
    body = {"roi_name": "x", "geometry": GEOM, "start": "2022-01-01", "end": "2023-01-01", "analysis_type": "osm_context"}
    r = client.post("/api/investigations", json=body)
    assert r.status_code == 400


def test_meta_lists_six_analysis_options(client):
    m = client.get("/api/meta").json()
    keys = [a["key"] for a in m["analysis_types"]]
    assert keys == ["vegetation", "water", "builtup", "landcover", "osm_context", "general"]
    for a in m["analysis_types"]:
        assert a["measures"] and a["not"] and a["sources"] and a["output"]
    assert "ohsome" in m["context_available"]
