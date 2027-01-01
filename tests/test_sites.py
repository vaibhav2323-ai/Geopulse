"""Sites: grouping, headline and confidence with its reasons. Made-up events test the logic only."""
from __future__ import annotations

from terramind import sites as S
from terramind.event_engine import attach_detection
from test_intelligence import add, box, det

BUILD, ROUGH, LOSS = "new_construction_signal", "radar_backscatter_increase_signal", "vegetation_loss_signal"
Y1, Y2 = ("2022-01-01", "2023-01-01"), ("2023-01-01", "2024-01-01")


def test_near_changes_form_one_site_and_do_not_chain(temp_db):
    # The first three lie 179 m apart in a row. Each reaches 200 m, so the first takes in the second but not the third.
    for n, lon in enumerate((10.0, 10.0025, 10.005, 10.03)):
        add(temp_db, f"E{n}", box(lon, 50.0, 0.001), *Y1, area=4.0 - n * 0.1)
    r = S.top()
    assert r["total_events"] == 4 and r["total_sites"] == 3
    assert sorted(s["events"] for s in r["sites"]) == [1, 1, 2]
    assert [s["rank"] for s in r["sites"]] == [1, 2, 3]


def test_confidence_needs_two_satellites_and_two_periods(temp_db):
    one = add(temp_db, "A", box(10, 50), *Y1, cat=BUILD, index="cnn")
    assert S.of_event(one["event_id"])["confidence"]["level"] == "low"
    assert S.of_event(one["event_id"])["headline"] == "Possible new construction"
    add(temp_db, "B", box(10, 50), *Y1, cat=ROUGH, index="sar")
    c = S.of_event(one["event_id"])
    assert (c["confidence"]["level"], c["headline"]) == ("medium", "Likely new construction") and "Seen in one period only" in c["confidence"]["against"]
    two = add(temp_db, "C", box(11, 50), *Y1, Y2, cat=BUILD, index="cnn")
    assert S.of_event(two["event_id"])["confidence"]["level"] == "medium"     # one method, but seen again
    add(temp_db, "D", box(11, 50), *Y1, cat=ROUGH, index="sar")
    assert S.of_event(two["event_id"])["confidence"]["level"] == "high"


def test_a_low_building_score_is_never_strong_evidence(temp_db):
    for i, lon, delta in (("A", 10, 0.5), ("B", 11, 0.7)):
        add(temp_db, i, box(lon, 50), *Y1, Y2, cat=BUILD, index="cnn", delta=delta)
        add(temp_db, i + "R", box(lon, 50), *Y1, cat=ROUGH, index="sar")
    assert [S.of_event(e["event_id"])["confidence"]["level"] for e in sorted(temp_db.list_change_events(), key=lambda e: e["bbox"][0]) if e["change_category"] == BUILD] == ["medium", "high"]


def test_only_the_same_ground_and_period_confirm(temp_db):
    a = add(temp_db, "A", box(10, 50), *Y1, cat=BUILD, index="cnn")
    add(temp_db, "B", box(10, 50), "2024-01-01", "2025-01-01", cat=ROUGH, index="sar")          # later
    add(temp_db, "C", box(10.0025, 50), *Y1, cat=ROUGH, index="sar")                            # next to it
    add(temp_db, "D", box(10, 50), *Y1, cat="water_increase_signal", index="mndwi")             # does not fit
    c = S.of_event(a["event_id"])["confidence"]
    assert c["methods"] == ["cnn"] and c["level"] == "low"


def test_same_period_is_not_counted_twice():
    d = lambda b, a: {"before": b, "after": a}
    assert S.comparisons([d("2022-01-01", "2023-01-01"), d("2022-02-01", "2023-03-10")]) == 1
    assert S.comparisons([d("2022-01-01", "2023-01-01"), d("2023-01-01", "2024-01-01")]) == 2
    assert S.comparisons([]) == 0


def test_small_building_does_not_rename_a_field(temp_db):
    field = add(temp_db, "A", box(10, 50, 0.01), *Y1, cat=LOSS, area=80.0)
    add(temp_db, "B", box(10.001, 50.001, 0.001), *Y1, cat=BUILD, index="cnn", area=0.8)
    c = S.of_event(field["event_id"])
    assert c["headline"] == "Plants disappeared" and "New construction" in c["also"]


def test_review_changes_the_card_and_rejected_changes_leave(temp_db):
    a = add(temp_db, "A", box(10, 50), *Y1, cat=BUILD, index="cnn")
    b = add(temp_db, "B", box(12, 50), *Y1)
    for ev, status in ((a, "confirmed"), (b, "rejected")):
        ev["review_status"] = status
        temp_db.upsert_change_event(ev)
    r = S.top()
    assert [s["event_id"] for s in r["sites"]] == [a["event_id"]]
    assert r["sites"][0]["confidence"]["level"] == "high" and "person" in r["sites"][0]["confidence"]["for"][0]


def test_site_requests(temp_db):
    from fastapi.testclient import TestClient
    from terramind_api.explore import router
    from fastapi import FastAPI

    app = FastAPI()
    app.include_router(router)
    a = add(temp_db, "A", box(10, 50), *Y1)
    with TestClient(app) as c:
        r = c.post("/api/events/sites", json={"bbox": [9, 49, 11, 51]}).json()
        assert r["total_sites"] == 1 and r["sites"][0]["outline"]["type"] == "Polygon" and r["levels"]["low"] == 1
        assert c.post("/api/events/sites", json={"bbox": [0, 0, 1, 1]}).json()["sites"] == []
        assert c.post("/api/events/sites", json={"limit": 51}).status_code == 422
        assert c.get(f"/api/events/{a['event_id']}/profile").json()["site"]["headline"] == "Plants disappeared"


def test_the_signal_on_most_of_the_ground_names_the_change(temp_db):
    def mixed(i, lon, field_ha):
        ev = add(temp_db, i, box(lon, 50, 0.006), *Y1, cat=BUILD, index="cnn", area=0.2)
        attach_detection(ev, det(f"{i}r", box(lon, 50, 0.002), *Y1, cat=ROUGH, index="sar", area=2.5), {"method": "test"})
        attach_detection(ev, det(f"{i}v", box(lon, 50, 0.006), *Y2, area=field_ha), {"method": "test"})
        temp_db.upsert_change_event(ev)
        return S.of_event(ev["event_id"])
    a, b = mixed("A", 10, 3.0), mixed("B", 11, 23.0)
    assert (a["headline"], a["area_ha"], a["confidence"]["methods"]) == ("Likely new construction", 2.7, ["cnn", "sar"])      # the field is not counted as building ground
    assert b["headline"] == "Plants disappeared" and b["confidence"]["level"] == "low" and b["first"] == "2024-01-01"          # radar saw something else, a year earlier


def test_images_from_different_seasons_are_weak_evidence(temp_db):
    a = add(temp_db, "A", box(10, 50), "2024-11-19", "2025-01-18", area=100.0)
    add(temp_db, "B", box(10, 50), "2024-11-19", "2025-01-18", cat="radar_backscatter_decrease_signal", index="sar", area=100.0)
    add(temp_db, "C", box(12, 50), *Y1, area=20.0)
    c = S.of_event(a["event_id"])
    assert c["confidence"]["level"] == "low" and "season" in c["headline"] and "November and January" in c["confidence"]["against"][0]
    assert S.top()["sites"][0]["lon"] > 11.9


def test_neighbours_that_may_be_one_building_site_are_offered_with_the_measured_share(temp_db):
    from terramind import event_engine, intelligence
    from test_linking_methods import det

    ids = []
    for x, cat in ((0, "new_construction_signal"), (90, "new_construction_signal"), (230, "new_construction_signal"), (-90, "vegetation_loss_signal")):       # 40 m wide each: 50 m, 190 m and 50 m away
        ev = event_engine.new_event(det(x, 0, cat=cat), "R1", "Here", {"run_id": "RUN-1"})
        temp_db.upsert_change_event(ev)
        ids.append(ev["event_id"])
    got = {r["event_id"]: r.get("one_site") for r in intelligence.relations(ids[0])}
    assert got == {ids[1]: 6, ids[2]: None, ids[3]: None}
