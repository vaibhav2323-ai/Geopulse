"""Scans of whole towns: what was looked at, what is missing, and how strong the evidence of each change is."""
from datetime import date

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
