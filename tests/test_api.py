"""FastAPI service-layer tests (v0.5.0). Offline: synthetic rasters exercise the pipeline logic only."""
from __future__ import annotations

import ast
import io
from pathlib import Path

import pytest

import terramind

fastapi = pytest.importorskip("fastapi")
from fastapi.testclient import TestClient  # noqa: E402

from synthetic import local_loader, local_same_day, make_scene, roi_geometry  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("TERRAMIND_DB_PATH", str(tmp_path / "api.sqlite"))
    monkeypatch.setenv("TERRAMIND_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("TERRAMIND_SERVE_FRONTEND", "0")
    from terramind_api import main, storage
    from terramind_api.jobs import RUNNER

    storage.SCENES._d.clear()
    monkeypatch.setattr(RUNNER, "item_loader", local_loader)
    monkeypatch.setattr(RUNNER, "same_day_loader", local_same_day)
    with TestClient(main.app, raise_server_exceptions=False) as c:
        yield c


def _search(tmp_path, scenes):
    from terramind_api import storage

    found = {"observations": scenes, "removed": [], "catalogue_count": len(scenes), "truncated": False,
             "gaps_quarter": ["2023-Q3"], "sensor": "sentinel-2-l2a", "provider": "planetary-computer"}
    storage.save_search("SRCH-TEST", found, {})
    return "SRCH-TEST"


def _run(client, tmp_path, **over):
    o1 = make_scene(tmp_path, "S1", "2023-01-10T05:30:00", [])
    o2 = make_scene(tmp_path, "S2", "2024-01-12T05:30:00", [(60, 100, 60, 100)])
    o3 = make_scene(tmp_path, "S3", "2025-01-15T05:30:00", [(60, 120, 60, 120)], cloud_box=(150, 190, 150, 190))
    sid = _search(tmp_path, [o1, o2, o3])
    body = {"roi_name": "Synthetic", "sensor": "sentinel-2-l2a", "geometry": roi_geometry(), "start": "2023-01-01", "end": "2025-02-01",
            "strategy": "all", "search_id": sid, "extra_indices": ["ndbi", "mndwi"], "moderate_threshold": 0.1} | over
    r = client.post("/api/investigations?sync=true", json=body)
    assert r.status_code == 202, r.text
    return r.json()


def test_health_and_meta(client):
    h = client.get("/api/health").json()
    assert h["status"] == "ok" and h["version"] == terramind.__version__
    m = client.get("/api/meta").json()
    assert {s["key"] for s in m["sensors"]} == {"sentinel-2-l2a", "landsat-c2-l2", "sentinel-2-l2a-cdse", "sentinel-2-l2a-aws"}
    assert [i["key"] for i in m["indices"]] == ["ndvi", "ndwi", "mndwi", "ndbi"]
    assert m["defaults"]["threshold"] == 0.2 and m["defaults"]["strategy"] == "best_per_quarter"
    assert "candidate" in m["allowed_transitions"]


def test_presets_match_streamlit_app():
    from terramind_api.catalog import PRESETS

    tree = ast.parse((ROOT / "app.py").read_text(encoding="utf-8"))
    for node in tree.body:
        if isinstance(node, ast.Assign) and getattr(node.targets[0], "id", "") == "PRESETS":
            assert ast.literal_eval(node.value) == PRESETS
            return
    pytest.fail("PRESETS not found in app.py")


def test_geometry_validation(client):
    r = client.post("/api/geometry/validate", json={"bbox": [73.75, 18.63, 73.80, 18.68]})
    assert r.status_code == 200
    d = r.json()
    assert 25 < d["area_km2"] < 32 and d["utm_epsg"] == 32643
    fc = {"type": "FeatureCollection", "features": [{"type": "Feature", "properties": {}, "geometry": d["geometry"]}]}
    assert client.post("/api/geometry/validate", json={"geometry": fc}).status_code == 200
    bad = client.post("/api/geometry/validate", json={"geometry": {"type": "Point", "coordinates": [73, 18]}})
    assert bad.status_code == 400 and bad.json()["error"]["code"] == "invalid_input"
    both = client.post("/api/geometry/validate", json={})
    assert both.status_code == 422 and "error" in both.json()


def test_roi_crud(client):
    r = client.post("/api/rois", json={"name": "Akurdi", "bbox": [73.75, 18.63, 73.80, 18.68], "watch": True})
    assert r.status_code == 201
    roi = r.json()
    again = client.post("/api/rois", json={"name": "Akurdi renamed", "bbox": [73.75, 18.63, 73.80, 18.68]}).json()
    assert again["roi_id"] == roi["roi_id"] and again["name"] == "Akurdi renamed"
    assert len(client.get("/api/rois").json()) == 1
    assert client.get(f"/api/rois/{roi['roi_id']}").json()["event_count"] == 0
    assert client.get("/api/rois/ROI-NOPE").status_code == 404


def test_investigation_end_to_end(client, tmp_path):
    job = _run(client, tmp_path)
    inv = job["investigation_id"]
    status = client.get(f"/api/investigations/{inv}").json()
    assert status["status"] == "succeeded", status
    assert status["results_available"] and status["progress"] == 1.0

    res = client.get(f"/api/investigations/{inv}/results").json()
    ov = res["overview"]
    assert ov["processed_observations"] == 3 and ov["first_date"] == "2023-01-10" and ov["last_date"] == "2025-01-15"
    assert ov["events_created"] >= 1 and ov["detections"] >= 1
    assert res["overall"]["summary"]["decrease_ha"] > 0  # vegetation cleared in the synthetic scene
    assert {c["class"] for c in res["overall"]["classes"]} == {"decrease", "increase", "moderate", "unchanged", "not_comparable"}
    assert len(res["overall"]["sectors"]) == 9 and res["overall"]["boundaries"]
    assert res["history"]["periods"] and res["insights"]
    assert set(res["indices"]) >= {"ndvi", "ndbi", "mndwi"}
    # every referenced layer and export can be downloaded
    layer = res["layers"]["overall"]["classes"]
    assert len(layer["coordinates"]) == 4
    png = client.get(res["layer_base_url"] + layer["file"])
    assert png.status_code == 200 and png.content[:4] == b"\x89PNG"
    names = {e["file"] for e in res["exports"]}
    for f in ("report.html", "run.json", "events.geojson", "detections.geojson", "change_classes.tif", "index_difference.tif",
              "time_series.csv", "observations.csv", "events.csv", "pairs.csv", "change_boundaries.geojson", "timelapse.gif"):
        assert f in names, f
        r = client.get(res["export_base_url"] + f)
        assert r.status_code == 200 and len(r.content) > 0
    assert "Change Events" in client.get(f"/api/reports/{inv}").text
    # path traversal is refused
    assert client.get(f"/api/investigations/{inv}/exports/..%2Fmanifest.json").status_code in (400, 404)

    obs = client.get(f"/api/investigations/{inv}/observations").json()
    assert len(obs["scenes"]) == 3 and obs["processing_log"]

    labels = [s["label"] for s in res["scenes"]]
    cmp = client.get(f"/api/investigations/{inv}/compare", params={"before": labels[0], "after": labels[1], "index": "ndbi",
                                                                   "threshold": 0.05, "sectors": 5}).json()
    assert cmp["summary"]["index"] == "ndbi" and len(cmp["sectors"]) == 25 and cmp["summary"]["increase_ha"] > 0
    assert client.get(cmp["layer_base_url"] + cmp["layers"]["difference"]["file"]).status_code == 200
    bad = client.get(f"/api/investigations/{inv}/compare", params={"before": "1999-01-01", "after": labels[1]})
    assert bad.status_code == 400

    hist = client.get(f"/api/investigations/{inv}/history", params={"threshold": 0.1}).json()
    assert len(hist["periods"]) == 2 and "last_change" in hist["layers"]

    lon, lat = res["roi"]["centroid"]
    insp = client.get(f"/api/investigations/{inv}/inspect", params={"lat": lat, "lon": lon}).json()
    assert insp["status"] == "ok" and len(insp["series"]) == 3

    lst = client.get("/api/investigations").json()
    assert lst["total"] == 1 and lst["items"][0]["investigation_id"] == inv


def test_scenes_reload_from_disk_after_cache_clear(client, tmp_path):
    from terramind_api import storage

    inv = _run(client, tmp_path)["investigation_id"]
    storage.SCENES._d.clear()
    res = client.get(f"/api/investigations/{inv}/results").json()
    labels = [s["label"] for s in res["scenes"]]
    cmp = client.get(f"/api/investigations/{inv}/compare", params={"before": labels[0], "after": labels[-1]}).json()
    assert cmp["summary"]["decrease_ha"] == res["overall"]["summary"]["decrease_ha"]


def test_events_api_lifecycle(client, tmp_path):
    inv = _run(client, tmp_path)["investigation_id"]
    run_id = client.get(f"/api/investigations/{inv}").json()["run_id"]
    page = client.get("/api/events", params={"page_size": 2}).json()
    assert page["total"] >= 1 and len(page["items"]) <= 2
    assert client.get("/api/events", params={"run_id": run_id}).json()["total"] >= 1
    eid = page["items"][0]["event_id"]
    ev = client.get(f"/api/events/{eid}").json()
    assert ev["history"][0]["action"] == "CREATE" and "analyzing" in ev["allowed_transitions"]
    r = client.patch(f"/api/events/{eid}", json={"lifecycle_state": "analyzing", "actor": "tester", "note": "check"})
    assert r.status_code == 200 and r.json()["lifecycle_state"] == "analyzing"
    r = client.patch(f"/api/events/{eid}", json={"review_status": "needs_more_evidence", "hypothesis": "Construction site"})
    assert r.json()["review_status"] == "needs_more_evidence" and r.json()["hypotheses"][0]["statement"] == "Construction site"
    bad = client.patch(f"/api/events/{eid}", json={"lifecycle_state": "escalated"})
    assert bad.status_code == 409 and bad.json()["error"]["code"] == "conflict"
    actions = [h["action"] for h in client.get(f"/api/events/{eid}").json()["history"]]
    assert actions[-3:] == ["TRANSITION", "REVIEW", "ADD_HYPOTHESIS"]
    assert client.get("/api/events/TM-NOPE").status_code == 404
    gj = client.get("/api/events/export/geojson").json()
    assert gj["type"] == "FeatureCollection" and gj["features"]
    assert client.get("/api/events/legacy").status_code == 200
    # split needs >= 2 detections; refusing a 1-detection split is a conflict, not a crash
    one = client.post(f"/api/events/{eid}/split", json={"detection_ids": ["DET-X"]})
    assert one.status_code == 409


def test_merge_requires_same_category(client, tmp_path):
    _run(client, tmp_path)
    items = client.get("/api/events", params={"page_size": 100}).json()["items"]
    cats = {}
    for e in items:
        cats.setdefault(e["change_category"], []).append(e["event_id"])
    diff = [v[0] for v in cats.values()]
    if len(diff) >= 2:
        r = client.post(f"/api/events/{diff[0]}/merge", json={"other_event_id": diff[1]})
        assert r.status_code == 409
    same = next((v for v in cats.values() if len(v) >= 2), None)
    if same:
        r = client.post(f"/api/events/{same[0]}/merge", json={"other_event_id": same[1]})
        assert r.status_code == 200
        assert client.get(f"/api/events/{same[1]}").json()["lifecycle_state"] == "resolved"


def test_failure_is_explained(client, tmp_path):
    o1 = make_scene(tmp_path, "C1", "2023-01-10T05:30:00", [], cloud_box=(0, 200, 0, 200))
    o2 = make_scene(tmp_path, "C2", "2024-01-12T05:30:00", [], cloud_box=(0, 200, 0, 200))
    sid = _search(tmp_path, [o1, o2])
    r = client.post("/api/investigations?sync=true", json={"roi_name": "Cloudy", "sensor": "sentinel-2-l2a", "geometry": roi_geometry(), "start": "2023-01-01",
                                                          "end": "2024-02-01", "strategy": "all", "search_id": sid})
    j = client.get(f"/api/investigations/{r.json()['investigation_id']}").json()
    assert j["status"] == "failed" and j["error"]["code"] == "insufficient_clear_imagery"
    assert "cloudy" in j["error"]["message"].lower() and j["error"]["detail"]
    assert client.get(f"/api/investigations/{j['investigation_id']}/results").status_code == 404


def test_expired_search_and_validation(client, tmp_path):
    r = client.post("/api/investigations?sync=true", json={"sensor": "sentinel-2-l2a", "geometry": roi_geometry(), "start": "2023-01-01", "end": "2024-01-01",
                                                          "search_id": "SRCH-GONE"})
    assert client.get(f"/api/investigations/{r.json()['investigation_id']}").json()["error"]["code"] == "invalid_input"
    v = client.post("/api/investigations", json={"geometry": roi_geometry(), "start": "2023-01-01", "end": "2024-01-01",
                                                 "threshold": 0.1, "moderate_threshold": 0.2})
    assert v.status_code == 422
    v = client.post("/api/investigations", json={"geometry": roi_geometry(), "start": "2024-01-01", "end": "2023-01-01"})
    assert v.status_code == 400
    big = client.post("/api/investigations", json={"bbox": [70, 15, 75, 20], "start": "2023-01-01", "end": "2024-01-01"})
    assert big.status_code == 400 and "limit" in big.json()["error"]["message"]
    s = client.post("/api/observations/search", json={"bbox": [73.75, 18.63, 73.8, 18.68], "start": "2023-01-01",
                                                      "end": "2024-01-01", "sensor": "nope"})
    assert s.status_code == 422


def test_search_endpoint_with_fake_catalog(client, tmp_path, monkeypatch):
    from terramind_api import main

    o1 = make_scene(tmp_path, "S1", "2023-01-10T05:30:00", [])
    o2 = make_scene(tmp_path, "S2", "2023-05-12T05:30:00", [])

    def fake_discover(params, catalog=None, max_items=500):
        return {"observations": [o1, o2], "removed": [{"item_id": "dup", "reason": "duplicate"}], "catalogue_count": 3,
                "truncated": False, "sensor": params.sensor, "provider": "planetary-computer", "gaps_quarter": ["2023-Q3"]}

    monkeypatch.setattr(main, "discover", fake_discover)
    r = client.post("/api/observations/search", json={"geometry": roi_geometry(), "start": "2023-01-01", "end": "2023-12-31",
                                                      "strategy": "all"}).json()
    assert r["unique_count"] == 2 and r["catalogue_count"] == 3 and len(r["auto_selected"]) == 2
    assert r["search_id"].startswith("SRCH-") and "acquisition" in r["note"]
    monkeypatch.setattr(main, "discover", lambda *a, **k: {"observations": [], "removed": [], "catalogue_count": 0,
                                                           "truncated": False, "sensor": "x", "provider": "y", "gaps_quarter": []})
    e = client.post("/api/observations/search", json={"geometry": roi_geometry(), "start": "2023-01-01", "end": "2023-12-31"})
    assert e.status_code == 404 and e.json()["error"]["code"] == "no_observations"


def test_provider_unreachable_is_reported(client, monkeypatch):
    from terramind_api import main

    def boom(*a, **k):
        raise ConnectionError("Max retries exceeded with url: /api/stac/v1 (Failed to establish a new connection)")

    monkeypatch.setattr(main, "discover", boom)
    r = client.post("/api/observations/search", json={"bbox": [73.75, 18.63, 73.8, 18.68], "start": "2023-01-01", "end": "2023-12-31"})
    assert r.status_code == 502 and r.json()["error"]["code"] == "provider_unreachable"


def test_compare_images_tool(client):
    from PIL import Image

    def png(color):
        b = io.BytesIO()
        Image.new("RGB", (20, 20), color).save(b, "PNG")
        return b.getvalue()

    r = client.post("/api/tools/compare-images", files={"before": ("a.png", png((0, 0, 0))), "after": ("b.png", png((255, 255, 255)))})
    assert r.status_code == 200 and r.json()["changed_pct"] == 100.0


def test_interrupted_jobs_marked_on_startup(tmp_path, monkeypatch):
    monkeypatch.setenv("TERRAMIND_DB_PATH", str(tmp_path / "x.sqlite"))
    monkeypatch.setenv("TERRAMIND_DATA_DIR", str(tmp_path / "d"))
    from terramind import event_store
    from terramind_api import main

    event_store.DB_PATH = tmp_path / "x.sqlite"
    event_store.init_db()
    event_store.create_job("INV-OLD", "investigation", {"roi_name": "x"})
    event_store.update_job("INV-OLD", status="running")
    with TestClient(main.app) as c:
        assert c.get("/api/investigations/INV-OLD").json()["status"] == "interrupted"


def test_old_v04_database_still_readable(client, tmp_path, monkeypatch):
    """Events written by the v0.4 code path (direct event_store use, as Streamlit does) are visible through the API."""
    from terramind import event_store
    from terramind.event_engine import new_event

    det = {"detection_id": "DET-OLD", "index": "ndvi", "direction": "decrease", "change_category": "vegetation_loss_signal",
           "geometry": {"type": "Polygon", "coordinates": [[[73.76, 18.64], [73.761, 18.64], [73.761, 18.641], [73.76, 18.641], [73.76, 18.64]]]},
           "area_ha": 1.2, "n_pixels": 120, "mean_delta": -0.3, "evidence_score": 0.6,
           "before": {"item_id": "a", "date": "2022-01-29"}, "after": {"item_id": "b", "date": "2023-01-20"}, "uncertainty_flags": []}
    ev = new_event(det, None, "Akurdi", {"run_id": "RUN-OLD"})
    event_store.upsert_change_event(ev)
    event_store.save_event({"roi_name": "legacy", "roi_geometry": "{}", "period_start": "2022-01-01", "period_end": "2023-01-01",
                            "before_item_id": "a", "after_item_id": "b", "before_observation_date": "2022-01-01",
                            "after_observation_date": "2023-01-01", "before_cloud_pct": 1, "after_cloud_pct": 2, "signal_threshold": 0.2,
                            "analysis_mode": "ndvi", "changed_pixel_pct": 1.0, "estimated_area_ha": 2.0, "mean_abs_ndvi_change": 0.1,
                            "assessment_note": "x", "status": "candidate"})
    assert client.get(f"/api/events/{ev['event_id']}").json()["roi_name"] == "Akurdi"
    assert len(client.get("/api/events/legacy").json()) == 1


def test_rerun_same_images_does_not_double_count(client, tmp_path):
    first = _run(client, tmp_path)
    ev1 = client.get("/api/events?page_size=100").json()["items"]
    second = _run(client, tmp_path)
    assert second["status"] == "succeeded"
    ev2 = client.get("/api/events?page_size=100").json()["items"]
    assert len(ev2) == len(ev1)
    assert {e["event_id"]: e["supporting_detections"] for e in ev2} == {e["event_id"]: e["supporting_detections"] for e in ev1}
    res = client.get(f"/api/investigations/{second['investigation_id']}/results").json()
    assert res["association_decisions"] and all(d["action"] == "DUPLICATE" for d in res["association_decisions"])
    assert first["investigation_id"] != second["investigation_id"]


def test_manual_image_selection(client, tmp_path):
    job = _run(client, tmp_path, selected_ids=["S1", "S3"])
    assert job["status"] == "succeeded", job
    res = client.get(f"/api/investigations/{job['investigation_id']}/results").json()
    assert [s["item_id"] for s in res["scenes"]] == ["S1", "S3"]


def test_report_has_sections_a_to_k_and_test_label(client, tmp_path):
    """v0.6.0 report layout; synthetic runs are labelled as test data, never as real imagery."""
    j = _run(client, tmp_path)
    inv = j["investigation_id"]
    m = client.get(f"/api/investigations/{inv}/results").json()
    assert m["data_origin"] == "test"
    html = client.get(f"/api/reports/{inv}").text
    for h in ("A · Summary", "B · Key findings", "C · Real image comparison", "D · Change map", "E · Graphs",
              "F · Spatial statistics", "H · Sector analysis", "I · Change Events", "J · Data quality",
              "K · Method and provenance", "Detailed data"):
        assert h in html, h
    assert "TEST DATA" in html and "No CNN" in html and "not a calibrated probability" in html
    stored = client.get(f"/api/investigations/{inv}/exports/report.html?download=false").text
    assert "A · Summary" in stored
    assert any(e["file"] == "report_pairs.html" for e in m["exports"])


def test_regions_summary_groups_latest_results(client, tmp_path):
    _run(client, tmp_path, analysis_type="vegetation")
    d = client.get("/api/regions/summary").json()
    assert len(d["regions"]) == 1
    reg = d["regions"][0]
    assert reg["name"] == "Synthetic" and reg["investigations"] == 1
    card = reg["latest"][0]
    assert card["analysis_type"] == "vegetation" and card["source"] == "sentinel-2-l2a" and card["data_origin"] == "test"
    assert card["observations"] >= 2 and card["comparable_pct"] > 0
    assert any("not mean" in r or "never mixed" in r for r in d["comparison_rules"])
