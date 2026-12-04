"""Offline tests for the redesign HTTP adapter (api/).

The catalogue and rasters are the synthetic SOFTWARE-TEST scenes from tests/synthetic.py (never shown as results).
Parity tests call the same `terramind` functions directly and require identical outputs from the API.
"""
from __future__ import annotations

import io
import time
from datetime import date

import numpy as np
import pytest

fastapi = pytest.importorskip("fastapi")
from fastapi.testclient import TestClient  # noqa: E402

from synthetic import local_loader, local_same_day, make_scene, roi_geometry  # noqa: E402


def _found(obs):
    return {"observations": obs, "removed": [], "catalogue_count": len(obs), "truncated": False, "gaps_quarter": [],
            "sensor": "sentinel-2-l2a", "provider": "planetary-computer"}


@pytest.fixture
def api(tmp_path, monkeypatch):
    from api import main, settings
    from terramind import event_store

    monkeypatch.setenv("TERRAMIND_DB_PATH", str(tmp_path / "redesign.sqlite"))
    monkeypatch.setenv("TERRAMIND_RUN_CACHE_SIZE", "2")
    original_db = event_store.DB_PATH
    cfg = settings.load_settings(env_file=None)
    app = main.create_app(cfg)
    from api.state import get_state

    obs = [make_scene(tmp_path, "S1", "2023-01-10T05:30:00", []),
           make_scene(tmp_path, "S2", "2024-01-12T05:30:00", [(60, 100, 60, 100)]),
           make_scene(tmp_path, "S3", "2025-01-15T05:30:00", [(60, 120, 60, 120)], cloud_box=(150, 190, 150, 190))]
    st = get_state()
    st.extra["discover"] = lambda params, max_items=500: _found(obs)
    st.extra["item_loader"] = local_loader
    st.extra["same_day_loader"] = local_same_day
    client = TestClient(app)
    yield client, obs, tmp_path
    event_store.DB_PATH = original_db


def _search(client):
    r = client.post("/api/search", json={"area": {"name": "Synthetic", "geometry": roi_geometry()}, "start": "2023-01-01",
                                         "end": "2025-02-01", "sensor": "sentinel-2-l2a", "max_cloud": 50})
    assert r.status_code == 200, r.text
    return r.json()


def _run(client, sid, ids, **kw):
    body = {"search_id": sid, "selected_ids": ids, "index": "ndvi", "extra_indices": ["ndwi", "ndbi"], "threshold": 0.2,
            "strategy": "all", **kw}
    r = client.post("/api/runs", json=body)
    assert r.status_code == 202, r.text
    rid = r.json()["run_id"]
    for _ in range(300):
        s = client.get(f"/api/runs/{rid}").json()
        if s["status"] in ("completed", "failed"):
            break
        time.sleep(0.05)
    assert s["status"] == "completed", s
    return rid, r.json()


def _direct(client, rid):
    from api.state import get_state

    return get_state().jobs.result(rid)


# --------------------------------------------------------------------------------------------- meta
def test_meta_endpoints(api):
    client, _, _ = api
    assert client.get("/api/health").json()["status"] == "ok"
    areas = client.get("/api/study-areas").json()["study_areas"]
    ak = next(a for a in areas if a["id"] == "akurdi-pimpri")
    assert ak["bbox"] == [73.75, 18.63, 73.80, 18.68] and ak["default"] is True
    sensors = {s["key"] for s in client.get("/api/sensors").json()}
    assert {"sentinel-2-l2a", "landsat-c2-l2", "sentinel-2-l2a-cdse"} <= sensors
    idx = {i["key"]: i for i in client.get("/api/indices").json()}
    assert set(idx) == {"ndvi", "ndwi", "mndwi", "ndbi"}
    from terramind.visualization import INDEX_DISPLAY

    assert (idx["ndvi"]["display"]["min"], idx["ndvi"]["display"]["max"]) == INDEX_DISPLAY["ndvi"][:2]
    leg = client.get("/api/legends").json()
    from terramind.comparison import CHANGE_PALETTES, palette_hex

    assert leg["palettes"] == {k: palette_hex(k) for k in CHANGE_PALETTES}
    from terramind.results_view import CATEGORY_COLORS

    assert leg["category_colours"] == CATEGORY_COLORS
    st = client.get("/api/status").json()
    assert st["database"]["separate_from_original"] is True
    assert "bhoo" + "nidhi" not in str(st).lower()


def test_database_isolation_refuses_original_db(monkeypatch):
    from api import settings

    monkeypatch.setenv("TERRAMIND_DB_PATH", str(settings.ORIGINAL_DB))
    with pytest.raises(settings.DatabaseIsolationError):
        settings.load_settings(env_file=None)
    monkeypatch.setenv("TERRAMIND_DB_PATH", "data/events.sqlite")
    with pytest.raises(settings.DatabaseIsolationError):
        settings.load_settings(env_file=None)
    monkeypatch.delenv("TERRAMIND_DB_PATH")
    cfg = settings.load_settings(env_file=None)
    assert cfg.db_path.resolve() != settings.ORIGINAL_DB and cfg.db_path.parent.name == "data-redesign"


def test_api_writes_only_to_its_database(api):
    client, obs, tmp = api
    from terramind import event_store

    assert event_store.DB_PATH == tmp / "redesign.sqlite"
    s = _search(client)
    _run(client, s["search_id"], [o["item_id"] for o in s["observations"]])
    assert (tmp / "redesign.sqlite").exists()


# --------------------------------------------------------------------------------------------- validation and errors
def test_validation_and_errors(api):
    client, _, _ = api
    r = client.post("/api/search", json={"area": {"bbox": [73.8, 18.63, 73.75, 18.68]}, "start": "2023-01-01", "end": "2024-01-01"})
    assert r.status_code == 422
    r = client.post("/api/search", json={"area": {"study_area_id": "akurdi-pimpri"}, "start": "2024-01-01", "end": "2023-01-01"})
    assert r.status_code == 422 and "End date" in r.text
    r = client.post("/api/search", json={"area": {"study_area_id": "nope"}, "start": "2023-01-01", "end": "2024-01-01"})
    assert r.status_code == 404
    r = client.post("/api/search", json={"area": {"study_area_id": "akurdi-pimpri"}, "start": "2023-01-01", "end": "2024-01-01", "sensor": "x"})
    assert r.status_code == 422
    assert client.get("/api/runs/RUN-NOPE").status_code == 404
    assert client.get("/api/search/SRC-NOPE").status_code == 410
    assert client.post("/api/runs", json={"search_id": "SRC-NOPE", "selected_ids": ["a", "b"]}).status_code == 410
    assert client.post("/api/runs", json={"search_id": "x", "selected_ids": ["a"]}).status_code == 422


def test_search_and_selection(api):
    client, obs, _ = api
    s = _search(client)
    assert s["unique"] == 3 and [o["date"] for o in s["observations"]] == ["2023-01-10", "2024-01-12", "2025-01-15"]
    sel = client.post(f"/api/search/{s['search_id']}/select", json={"strategy": "best_per_year", "max_observations": 8}).json()
    from terramind.stac_service import select_observations

    assert sel["selected_ids"] == [o.item_id for o in select_observations(obs, "best_per_year", 8, None)]
    bad = client.post(f"/api/runs", json={"search_id": s["search_id"], "selected_ids": ["S1", "XX"]})
    assert bad.status_code == 422


# --------------------------------------------------------------------------------------------- jobs
def test_run_job_progress_dedup_and_eviction(api):
    client, obs, _ = api
    s = _search(client)
    ids = [o["item_id"] for o in s["observations"]]
    rid, first = _run(client, s["search_id"], ids)
    st = client.get(f"/api/runs/{rid}").json()
    assert st["progress"] == 1.0 and st["message"] == "Done" and st["summary"]["processed"] == 3
    again = client.post("/api/runs", json={"search_id": s["search_id"], "selected_ids": ids, "index": "ndvi",
                                           "extra_indices": ["ndwi", "ndbi"], "threshold": 0.2, "strategy": "all"}).json()
    assert again["run_id"] == rid and again["created"] is False  # no duplicate execution
    rid2, _ = _run(client, s["search_id"], ids, threshold=0.25)
    rid3, _ = _run(client, s["search_id"], ids, threshold=0.3)  # cache size 2 -> first run evicted
    assert client.get(f"/api/runs/{rid}").json()["status"] == "evicted"
    assert client.get(f"/api/runs/{rid}/result").status_code == 410
    assert client.get(f"/api/runs/{rid3}/result").status_code == 200


def test_failed_run_is_reported(api):
    client, obs, _ = api
    s = _search(client)
    # S3 has a cloud box; demanding 100 % clear pixels leaves fewer than two usable images -> the workflow raises
    r = client.post("/api/runs", json={"search_id": s["search_id"], "selected_ids": ["S2", "S3"], "min_clear_fraction": 1.0,
                                       "strategy": "all"})
    rid = r.json()["run_id"]
    for _ in range(300):
        st = client.get(f"/api/runs/{rid}").json()
        if st["status"] in ("completed", "failed"):
            break
        time.sleep(0.05)
    assert st["status"] == "failed" and "Fewer than two observations" in st["error"]
    assert client.get(f"/api/runs/{rid}/result").status_code == 422
    assert client.post("/api/runs", json={"search_id": s["search_id"], "selected_ids": ["S1", "S2"], "index": "evi"}).status_code == 422


# --------------------------------------------------------------------------------------------- numerical parity
def test_result_matches_direct_workflow(api):
    client, obs, _ = api
    s = _search(client)
    ids = [o["item_id"] for o in s["observations"]]
    rid, _ = _run(client, s["search_id"], ids)
    run = _direct(client, rid)
    res = client.get(f"/api/runs/{rid}/result").json()
    assert res["dates"] == [o.date for o in run["loaded"]["usable"]]
    for api_row, row in zip(res["time_series"], run["time_series"]):
        for k, v in row.items():
            if isinstance(v, float):
                assert api_row[k] == pytest.approx(v, abs=0, rel=0)
    assert res["detections"] == len(run["detections"])

    # independent direct run with identical inputs gives identical numbers
    from terramind.workflow import InvestigationParams, run_investigation

    p = InvestigationParams("Synthetic", roi_geometry(), date(2023, 1, 1), date(2025, 2, 1), sensor="sentinel-2-l2a", max_cloud=50.0,
                            strategy="all", index="ndvi", extra_indices=["ndwi", "ndbi"], threshold=0.2, max_grid_dimension=1400)
    direct = run_investigation(p, discovered=_found(obs), selected_ids=ids, persist=False, item_loader=local_loader,
                               same_day_loader=local_same_day)
    assert [r for r in direct["time_series"]] == run["time_series"]


def test_compare_inspect_timeline_regions_parity(api):
    client, obs, _ = api
    s = _search(client)
    rid, _ = _run(client, s["search_id"], [o["item_id"] for o in s["observations"]])
    run = _direct(client, rid)
    from terramind.comparison import change_timeline, compare_two, inspect_point, key_insights, change_boundaries

    usable = run["loaded"]["usable"]
    scenes = run["loaded"]["scenes"]
    a, b = usable[0].date, usable[-1].date
    direct = compare_two(scenes[usable[0].item_id], scenes[usable[-1].item_id], run["grid"], index="ndvi", threshold=0.2,
                         before_label=a, after_label=b, extra_indices=[i for i in scenes[usable[0].item_id]["indices"] if i != "ndvi"],
                         sector_grid=(3, 3), moderate_threshold=0.1)
    r = client.get(f"/api/runs/{rid}/compare", params={"a": a, "b": b, "moderate": 0.1}).json()
    for k, v in direct["summary"].items():
        assert r["summary"][k] == v, k
    assert r["classes"] == direct["classes"] and r["histogram"] == direct["histogram"] and r["findings"] == direct["findings"]
    assert r["per_index"] == direct["per_index"]
    assert [{k: v for k, v in x.items() if k != "geometry"} for x in r["sectors"]] == [{k: v for k, v in x.items() if k != "window"} for x in direct["sectors"]]
    seq = [(o.date, scenes[o.item_id]) for o in usable]
    tl = change_timeline(seq, run["grid"], index="ndvi", threshold=0.2, sector_grid=(3, 3))
    polys = change_boundaries(direct["masks"], run["grid"], signed_delta=direct["signed_delta"], min_pixels=6, sectors=direct["sectors"])
    assert r["key_insights"] == key_insights(direct, polys, tl)
    t = client.get(f"/api/runs/{rid}/timeline").json()
    assert t["periods"] == tl["periods"] and t["summary"] == tl["summary"] and t["sector_periods"] == tl["sector_periods"]
    lat, lon = roi_geometry()["coordinates"][0][0][1] + 0.004, roi_geometry()["coordinates"][0][0][0] + 0.004
    ins = client.get(f"/api/runs/{rid}/inspect", params={"lat": lat, "lon": lon, "a": a, "b": b, "moderate": 0.1, "place_name": False}).json()
    d_ins = inspect_point(lat, lon, seq, run["grid"], index="ndvi", threshold=0.2, moderate_threshold=0.1, before_label=a, after_label=b,
                          sectors=direct["sectors"])
    from api.serialize import jsonable

    assert ins["inspection"] == jsonable(d_ins)
    reg = client.get(f"/api/runs/{rid}/regions", params={"a": a, "b": b, "grid": "5x5"}).json()
    assert len(reg["regions"]) == 25
    assert client.get(f"/api/runs/{rid}/compare", params={"a": b, "b": a}).status_code == 422
    assert client.get(f"/api/runs/{rid}/compare", params={"a": a, "b": "1999-01-01"}).status_code == 404
    assert client.get(f"/api/runs/{rid}/compare", params={"a": a, "b": b, "grid": "4x4"}).status_code == 422


def test_scene_image_matches_streamlit_choice(api):
    client, obs, _ = api
    s = _search(client)
    rid, _ = _run(client, s["search_id"], [o["item_id"] for o in s["observations"]])
    run = _direct(client, rid)
    from api.runview import scene_image
    from terramind.results_view import LAYER_FALSE, LAYER_NATURAL, _scene_image

    sc = run["loaded"]["scenes"][run["loaded"]["usable"][1].item_id]
    for api_layer, st_layer in (("true_color", LAYER_NATURAL), ("false_color", LAYER_FALSE), ("index", "NDVI map")):
        a_img, a_val = scene_image(sc, api_layer, "ndvi")
        s_img, s_val = _scene_image(sc, st_layer, "ndvi")
        assert np.array_equal(a_img, s_img)
        assert (a_val is None and s_val is None) or np.array_equal(a_val, s_val)


# --------------------------------------------------------------------------------------------- rasters
def test_layers_are_backend_rasters_with_correct_bounds(api):
    client, obs, _ = api
    s = _search(client)
    rid, _ = _run(client, s["search_id"], [o["item_id"] for o in s["observations"]])
    run = _direct(client, rid)
    from PIL import Image
    from rasterio.warp import transform_bounds

    from api.layers import warp_to_wgs84
    from terramind.comparison import class_rgba, compare_two

    usable = run["loaded"]["usable"]
    a, b = usable[0].date, usable[-1].date
    r = client.get(f"/api/runs/{rid}/layers/classes.png", params={"a": a, "b": b})
    assert r.status_code == 200 and r.headers["content-type"] == "image/png"
    png = np.array(Image.open(io.BytesIO(r.content)).convert("RGBA"))
    cmp = compare_two(run["loaded"]["scenes"][usable[0].item_id], run["loaded"]["scenes"][usable[-1].item_id], run["grid"],
                      index="ndvi", threshold=0.2, sector_grid=(3, 3))
    src = class_rgba(cmp["masks"], palette="Standard (red / green / yellow / grey)")
    expected, bounds = warp_to_wgs84(src, run["grid"])
    assert np.array_equal(png, expected)
    # nearest-neighbour warp introduces no new colours
    src_colours = {tuple(c) for c in src.reshape(-1, 4)} | {(0, 0, 0, 0)}
    assert {tuple(c) for c in png.reshape(-1, 4)} <= src_colours
    meta = client.get(f"/api/runs/{rid}/layers/classes", params={"a": a, "b": b}).json()
    g = run["grid"]
    exact = transform_bounds(g.crs, "EPSG:4326", *g.bounds())
    assert meta["bounds"] == pytest.approx(bounds) and meta["crs"] == "EPSG:4326" and meta["source_crs"] == str(g.crs)
    assert all(abs(x - y) < 2e-4 for x, y in zip(meta["bounds"], exact))
    hdr = [float(x) for x in r.headers["X-TerraMind-Bounds"].split(",")]
    assert hdr == pytest.approx(bounds, abs=1e-7)
    for kind, params in (("true_color", {"date": a}), ("false_color", {"date": b}), ("index", {"date": a, "index": "ndwi"}),
                         ("change_since_previous", {"date": b}), ("difference", {"a": a, "b": b}),
                         ("intensity", {"a": a, "b": b, "moderate": 0.1}), ("when_last", {}), ("when_first", {}), ("change_count", {})):
        rr = client.get(f"/api/runs/{rid}/layers/{kind}.png", params=params)
        assert rr.status_code == 200, (kind, rr.text)
    assert client.get(f"/api/runs/{rid}/layers/change_since_previous.png", params={"date": a}).status_code == 422
    assert client.get(f"/api/runs/{rid}/layers/bogus.png").status_code == 404
    gif = client.get(f"/api/runs/{rid}/animation.gif")
    assert gif.status_code == 200 and gif.content[:3] == b"GIF"


# --------------------------------------------------------------------------------------------- exports
def test_pair_inspection_endpoints(api):
    client, obs, _ = api
    s = _search(client)
    rid, _ = _run(client, s["search_id"], [o["item_id"] for o in s["observations"]])
    run = _direct(client, rid)
    from rasterio.io import MemoryFile

    i = next(k for k, p in enumerate(run["pairs"]) if "arrays" in p)
    p = run["pairs"][i]
    r = client.get(f"/api/runs/{rid}/pairs/{i}/mask.tif")
    assert r.status_code == 200
    with MemoryFile(r.content) as mf, mf.open() as ds:
        assert (ds.read(1) == p["arrays"]["changed_mask"].astype("uint8")).all()
    fc = client.get(f"/api/runs/{rid}/pairs/{i}/detections.geojson").json()
    assert [f["properties"]["detection_id"] for f in fc["features"]] == [d["detection_id"] for d in p["detections"]]
    for kind in ("before_rgb", "after_false", "diverging", "changed_mask"):
        assert client.get(f"/api/runs/{rid}/pairs/{i}/layers/{kind}.png").headers["content-type"] == "image/png"
    assert client.get(f"/api/runs/{rid}/pairs/{i}/layers/nope.png").status_code == 404
    assert client.get(f"/api/runs/{rid}/pairs/99/mask.tif").status_code == 404


def test_methods_section(api):
    client, obs, _ = api
    s = _search(client)
    rid, _ = _run(client, s["search_id"], [o["item_id"] for o in s["observations"]])
    m = client.get(f"/api/runs/{rid}/methods").json()
    assert [r["item_id"] for r in m["images_used"]] == [o["item_id"] for o in s["observations"]]
    assert len(m["method"]) == 7 and len(m["limitations"]) == 5
    assert any(r["parameter"] == "analysis grid" for r in m["settings"])


def test_exports(api):
    client, obs, _ = api
    s = _search(client)
    rid, _ = _run(client, s["search_id"], [o["item_id"] for o in s["observations"]])
    run = _direct(client, rid)
    a, b = run["loaded"]["usable"][0].date, run["loaded"]["usable"][-1].date
    html = client.get(f"/api/runs/{rid}/export/report.html")
    assert html.status_code == 200 and run["run_id"] in html.text and "Change Events" in html.text
    js = client.get(f"/api/runs/{rid}/export/run.json")
    assert js.status_code == 200 and run["run_id"] in js.text
    gj = client.get(f"/api/runs/{rid}/export/events.geojson").json()
    assert gj["type"] == "FeatureCollection" and len(gj["features"]) == len(run["events"])
    tif = client.get(f"/api/runs/{rid}/export/classes.tif", params={"a": a, "b": b, "moderate": 0.1})
    assert tif.status_code == 200
    import rasterio
    from rasterio.io import MemoryFile

    from terramind.comparison import compare_two

    cmp = compare_two(run["loaded"]["scenes"][run["loaded"]["usable"][0].item_id], run["loaded"]["scenes"][run["loaded"]["usable"][-1].item_id],
                      run["grid"], index="ndvi", threshold=0.2, moderate_threshold=0.1)
    with MemoryFile(tif.content) as mem, mem.open() as ds:
        arr = ds.read(1)
        assert ds.crs == run["grid"].crs and ds.transform == run["grid"].transform
    assert np.array_equal(arr == 2, cmp["masks"]["decrease"]) and np.array_equal(arr == 3, cmp["masks"]["increase"])
    assert np.array_equal(arr == 1, cmp["masks"]["unchanged"]) and np.array_equal(arr == 4, cmp["masks"]["moderate"])
    csv_ = client.get(f"/api/runs/{rid}/export/regions.csv", params={"a": a, "b": b})
    assert csv_.status_code == 200 and csv_.text.splitlines()[0].startswith("sector,")
    assert client.get(f"/api/runs/{rid}/export/compare.json", params={"a": a, "b": b}).status_code == 200
    assert client.get(f"/api/runs/{rid}/export/boundaries.geojson", params={"a": a, "b": b}).json()["type"] == "FeatureCollection"
    assert client.get("/api/events/export/all.geojson").status_code == 200
    assert client.get("/api/events/export/all.json").status_code == 200
    assert client.get("/api/events/export/legacy.csv").status_code == 200


# --------------------------------------------------------------------------------------------- events and areas
def test_event_actions(api):
    client, obs, _ = api
    s = _search(client)
    _run(client, s["search_id"], [o["item_id"] for o in s["observations"]])
    evs = client.get("/api/events").json()["events"]
    assert evs, "the synthetic clearing must create at least one detected change"
    eid = evs[0]["event_id"]
    assert client.get(f"/api/events/{eid}").json()["event_id"] == eid
    meta = client.get("/api/events/meta").json()
    assert "candidate" in meta["lifecycle_states"]
    bad = client.post(f"/api/events/{eid}/transition", json={"new_state": "escalated"})
    assert bad.status_code == 422
    ok = client.post(f"/api/events/{eid}/transition", json={"new_state": "analyzing", "actor": "t", "note": "check"})
    assert ok.status_code == 200 and ok.json()["lifecycle_state"] == "analyzing"
    rv = client.post(f"/api/events/{eid}/review", json={"status": "needs_more_evidence"}).json()
    assert rv["review_status"] == "needs_more_evidence"
    hy = client.post(f"/api/events/{eid}/hypotheses", json={"statement": "construction"}).json()
    assert hy["hypotheses"][-1]["statement"] == "construction"
    hist = client.get(f"/api/events/{eid}/history").json()
    assert [h["action"] for h in hist][-3:] == ["TRANSITION", "REVIEW", "ADD_HYPOTHESIS"]
    assert client.post(f"/api/events/{eid}/merge", json={"other_event_id": eid}).status_code == 422
    assert client.get("/api/events/TM-NOPE").status_code == 404
    det = client.get(f"/api/events/{eid}").json()["detection_records"]
    if len(det) > 1:
        sp = client.post(f"/api/events/{eid}/split", json={"detection_ids": [det[-1]["detection_id"]]})
        assert sp.status_code == 200


def test_rois(api):
    client, _, _ = api
    r = client.post("/api/rois", json={"area": {"study_area_id": "akurdi-pimpri"}, "watch": True}).json()
    assert r["roi_id"] and r["bbox"] == [73.75, 18.63, 73.80, 18.68]
    assert any(x["roi_id"] == r["roi_id"] for x in client.get("/api/rois", params={"watch_only": True}).json())
    info = client.post("/api/rois/area-info", json={"area": {"bbox": [73.75, 18.63, 73.80, 18.68]}}).json()
    assert info["area_km2"] > 25


def test_ohsome_without_key_is_explained(api, monkeypatch):
    client, _, _ = api
    from api.state import get_state

    if get_state().settings.core.ohsome_enabled:
        pytest.skip("ohsome key configured in this environment")
    r = client.post("/api/context/roads", json={"area": {"study_area_id": "akurdi-pimpri"}, "start": "2022-01-01", "end": "2024-01-01"})
    assert r.status_code == 412 and "OHSOME_API_KEY" in r.text


def test_image_pair_fallback(api):
    client, _, _ = api
    from PIL import Image

    def png(color):
        buf = io.BytesIO()
        Image.new("RGB", (32, 32), color).save(buf, format="PNG")
        return buf.getvalue()

    r = client.post("/api/tools/image-pair", files={"before": ("a.png", png((10, 10, 10)), "image/png"),
                                                    "after": ("b.png", png((200, 200, 200)), "image/png")}, data={"threshold": "0.18"})
    assert r.status_code == 200 and "never present it as satellite analysis" in r.json()["warning"]


def test_redesign_code_has_no_removed_provider():
    """Extends the v0.4.0 guard to the redesign: no reference to the removed ISRO provider in api/, frontend/ or config."""
    from pathlib import Path

    word = "bhoo" + "nidhi"
    root = Path(__file__).resolve().parents[1]
    files = [*(root / "api").rglob("*.py"), *(root / "config").rglob("*.json")]
    for extra in ("api/.env.example", "frontend/.env.example", "frontend/package.json", "frontend/index.html"):
        if (root / extra).exists():
            files.append(root / extra)
    src = root / "frontend" / "src"
    if src.exists():
        files += [p for p in src.rglob("*") if p.suffix in (".ts", ".tsx", ".css", ".json")]
    hits = [str(f.relative_to(root)) for f in files if word in f.read_text(encoding="utf-8").lower()]
    assert hits == []
