"""Scans of whole towns: what was looked at, what is missing, and how strong the evidence of each change is."""
from datetime import date

import pytest
from shapely.geometry import box as rect, mapping, shape

from terramind import event_store, intelligence, scan, sites, tiling
from terramind.config import patch_limit

from test_intelligence import add, box

TOWN = mapping(rect(74.70, 32.60, 74.95, 32.80))      # about 23 by 22 km: sixteen parts of 7 km
DETS, START, END = ["index", "cnn", "sar"], date(2021, 1, 1), date(2026, 12, 1)


def run(geometry, rid, *, start="2021-01-01", end="2026-12-01", detectors=DETS, kept=800, cells=1400):
    event_store.save_run(rid, None, {"roi_name": rid, "geometry": geometry, "start": start, "end": end, "detectors": detectors, "max_grid_dimension": cells},
                         [{"date": "2021-02-01"}, {"date": "2026-02-01"}], {"detectors_run": detectors} | ({"patches_kept": kept} if kept else {}))


def test_nothing_scanned_yet(temp_db):
    s = scan.status(TOWN, START, END, DETS)
    assert s["parts"] == s["missing_parts"] == 16 and s["share"] == 0 and not s["complete"] and s["minutes"] > 5
    assert abs(shape(s["missing_geometry"]).area - shape(TOWN).area) < 1e-6


def test_scanned_parts_are_left_out_and_the_rest_is_drawn(temp_db):
    tiles = tiling.plan_tiles(TOWN, 7)["tiles"]
    run(tiles[0]["geometry"], "A")
    s = scan.status(TOWN, START, END, DETS)
    assert s["missing_parts"] == 15 and 0.05 < s["share"] < 0.08
    assert shape(s["missing_geometry"]).intersection(shape(tiles[0]["geometry"])).area < 1e-9
    for i, t in enumerate(tiles[1:]):
        run(t["geometry"], f"B{i}")
    s = scan.status(TOWN, START, END, DETS)
    assert s["complete"] and s["minutes"] == 0 and s["missing_geometry"] is None


def test_a_scan_counts_only_when_it_answers_the_question(temp_db):
    """Another period, another method, coarse cells or the short list of earlier versions do not count as scanned, but are mentioned."""
    for rid, kw in {"period": {"start": "2024-01-01"}, "method": {"detectors": ["index"]}, "coarse": {"cells": 600}, "old": {"kept": None}}.items():
        run(TOWN, rid, **kw)
        s = scan.status(TOWN, START, END, DETS)
        assert s["share"] == 0 and s["seen_share"] > 0.99, rid


def test_the_limit_of_marks_grows_with_the_area():
    assert patch_limit(1) == 40 and patch_limit(196) == 196 and patch_limit(49, buildings=True) == 392


def test_level_is_stored_and_follows_new_evidence(temp_db):
    a = add(temp_db, "A", box(74.80, 32.70), "2022-01-01", "2023-01-01")
    sites.settle()
    row = intelligence.find()["events"][0]
    card = sites.top()["sites"][0]
    assert row["level"] == card["confidence"]["level"] == "low"
    assert intelligence.find(sure=True)["total"] == 0 and intelligence.find()["total"] == 1
    b = add(temp_db, "B", box(74.80, 32.70), "2022-01-05", "2023-01-05", cat="radar_backscatter_increase_signal", index="sar")     # radar on the same ground
    b["detection_records"][0]["detector"] = "sar"
    temp_db.upsert_change_event(b)
    with event_store._connect() as c:
        assert c.execute("SELECT COUNT(*) FROM gp_event_index WHERE level IS NULL").fetchone()[0] == 2
    assert sites.settle() == 2 and sites.settle() == 0
    stored = {e["event_id"]: e["level"] for e in intelligence.find()["events"]}
    assert stored[a["event_id"]] == sites.of_event(a["event_id"])["confidence"]["level"] == "medium"


@pytest.fixture
def api(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    monkeypatch.setenv("GEOPULSE_AUTH", "off")
    monkeypatch.setenv("TERRAMIND_DB_PATH", str(tmp_path / "s.sqlite"))
    monkeypatch.setenv("TERRAMIND_DATA_DIR", str(tmp_path / "data"))
    from terramind_api import jobs, main

    monkeypatch.setattr(jobs.JobRunner, "start", lambda self: None)       # jobs stay in the queue, nothing is downloaded
    with TestClient(main.app, raise_server_exceptions=False) as c:
        yield c


ASK = {"geometry": TOWN, "start": "2021-01-01", "end": "2026-12-01"}


def test_a_scan_can_be_started_and_found_again(api):
    s = api.post("/api/scan/status", json=ASK).json()
    assert s["missing_parts"] == 16 and s["job"] is None and not s["too_large"]
    j = api.post("/api/actions/changes", json=ASK | {"name": "Town", "only_missing": True})
    assert j.status_code == 202 and j.json()["kind"] == "large_area", j.text
    assert api.post("/api/scan/status", json=ASK).json()["job"]["job_id"] == j.json()["job_id"]      # another window shows the same bar
    p = event_store.get_job(j.json()["job_id"])["params"]
    assert p["keep"] == "changes" and p["only_missing"] and p["tile_km"] == 7


def test_an_area_above_the_limit_is_refused_with_the_reason(api):
    wide = ASK | {"geometry": mapping(rect(74, 32, 76, 34))}
    assert api.post("/api/scan/status", json=wide).json()["too_large"]
    r = api.post("/api/actions/changes", json=wide | {"name": "Region"})
    assert r.status_code == 400 and "3,000 km²" in r.text


def test_a_part_stores_no_pictures_and_says_so(api):
    from types import SimpleNamespace as N

    from terramind_api import errors, handlers, main, storage

    run = {"params": {"roi_name": "Town"}, "run_id": "R", "roi_id": None, "chosen": [N(date="2024-01-01")], "detections": [], "events": []}
    event_store.create_job("INV-0123456789", "investigation", {})
    handlers.keep_changes("INV-0123456789", run)
    assert [f.name for f in storage.run_dir("INV-0123456789").rglob("*")] == ["manifest.json"]
    with pytest.raises(errors.ApiError) as e:
        main._manifest("INV-0123456789")
    assert e.value.status_code == 409 and "town scan" in str(e.value.detail)


def test_a_scan_stops_before_the_disk_is_full(api, monkeypatch):
    from types import SimpleNamespace as N

    from terramind_api import errors, handlers

    monkeypatch.setattr(handlers.shutil, "disk_usage", lambda p: N(free=1e9))
    with pytest.raises(errors.DiskFull):
        handlers.enough_disk()
    monkeypatch.setattr(handlers.shutil, "disk_usage", lambda p: N(free=9e9))
    handlers.enough_disk()


def _scan_of_four(api):
    from terramind_api import handlers, storage

    parts = tiling.plan_tiles(TOWN, 12)["tiles"][:4]
    event_store.create_job("AREA-P", "large_area", {"roi_name": "Town", "geometry": TOWN, "analysis": {"detectors": DETS}}, created_by="local")
    event_store.update_job("AREA-P", status="running", worker="children")
    for i, t in enumerate(parts):
        event_store.create_job(f"INV-P{i}", "investigation", {"geometry": t["geometry"], "roi_name": f"Town {i}", "detectors": DETS}, parent_id="AREA-P")
    return handlers


def _set(i, **f):
    with event_store._connect() as c:
        c.execute(f"UPDATE tm_jobs SET {', '.join(k + '=?' for k in f)} WHERE job_id=?", (*f.values(), f"INV-P{i}"))


def test_progress_counts_parts_and_measures_the_time_left(api):
    handlers = _scan_of_four(api)
    s = handlers.scan_progress(event_store.get_job("AREA-P"))
    assert (s["total"], s["waiting"], s["percent"]) == (4, 4, 0) and s["seconds_left"] is None and s["estimate_from"] is None     # nothing measured, so nothing is promised
    _set(0, status="succeeded", started_at="2026-01-01T10:00:00+00:00", finished_at="2026-01-01T10:01:00+00:00")
    _set(1, status="running", progress=0.5, started_at="2026-01-01T10:01:00+00:00", message="Radar images")
    _set(2, status="failed", finished_at="2026-01-01T10:02:00+00:00")
    s = handlers.scan_progress(event_store.get_job("AREA-P"))
    assert (s["completed"], s["running"], s["waiting"], s["failed"]) == (1, 1, 1, 1) and s["estimate_from"] == "this scan" and s["seconds_per_part"] == 60
    assert 75 <= s["seconds_left"] <= 105 and 55 < s["percent"] < 70 and s["stages"] == [{"part": 2, "stage": "Radar images", "percent": 50, "started_at": "2026-01-01T10:01:00+00:00"}]


def test_only_the_failed_parts_run_again(api):
    handlers = _scan_of_four(api)
    assert api.post("/api/large-areas/AREA-P/retry").status_code == 409        # still at work
    for i in range(4):
        _set(i, status="failed" if i == 2 else "succeeded", finished_at="2026-01-01T10:02:00+00:00", error_json='{"code": "source_unavailable"}' if i == 2 else None)
    handlers.large_area_progress("AREA-P")
    assert event_store.get_job("AREA-P")["status"] == "succeeded"
    from terramind_api.jobs import RUNNER
    sent, RUNNER.submit = [], lambda j, r: sent.append(j)
    try:
        r = api.post("/api/large-areas/AREA-P/retry")
    finally:
        del RUNNER.submit
    assert r.status_code == 202 and r.json()["retried"] == 1 and sent == ["AREA-P"]
    assert [k["status"] for k in event_store.child_jobs("AREA-P")] == ["succeeded", "succeeded", "queued", "succeeded"]
    assert api.get("/api/jobs/AREA-P").json()["scan"]["waiting"] == 1
    _set(2, status="succeeded", finished_at="2026-01-01T10:05:00+00:00")
    handlers.large_area_progress("AREA-P")
    assert api.post("/api/large-areas/AREA-P/retry").status_code == 409 and event_store.get_job("AREA-P")["status"] == "succeeded"
