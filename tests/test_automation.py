"""Suggestions and explained alerts. Made-up events test the rules only."""
from __future__ import annotations

from datetime import date

from test_intelligence import add, box

from terramind import automation as A, monitoring

TODAY = date(2026, 12, 1)


def world(store, amounts: dict[int, float]):
    g = box(9.9, 49.9, 0.3)
    rid = store.save_roi("Testville", g)
    for i, (y, ha) in enumerate(amounts.items()):
        for ev in [add(store, f"E{y}", box(10 + i * 0.01, 50), f"{y - 1}-06-01", f"{y}-06-01", area=ha)]:
            ev["roi_id"] = rid
            store.upsert_change_event(ev)
    store.save_run("RUN-AAA", rid, {"roi_name": "Testville", "geometry": g}, [{"acquired_at": f"{y}-06-01"} for y in range(2020, 2027)], {"detectors_run": ["index"]})
    return g


def test_an_unusual_year_is_found_with_its_numbers_and_told_once(temp_db):
    world(temp_db, {2021: 4, 2022: 5, 2023: 4, 2024: 5, 2025: 4, 2026: 30})
    r = A.refresh(TODAY)
    [s] = r["new_unusual"]
    assert "Testville" in s["title"] and "2026" in s["why"] and "times as much" in s["why"] and s["action"]["from"] == 2026
    assert A.refresh(TODAY)["new_unusual"] == []
    assert {"unusual", "monitor"} <= {x["kind"] for x in A.suggestions()["items"]}


def test_a_normal_year_is_not_called_unusual_and_the_first_year_does_not_count(temp_db):
    world(temp_db, {2021: 20, 2022: 25, 2023: 22, 2024: 21, 2025: 24, 2026: 30})
    assert not [s for s in A.discover(TODAY) if s["kind"] == "unusual"]


def test_dismissed_stays_dismissed_and_a_watched_area_is_not_suggested(temp_db):
    g = world(temp_db, {2025: 6, 2026: 6})
    A.refresh(TODAY)
    [m] = [s for s in A.suggestions()["items"] if s["kind"] == "monitor"]
    assert A.dismiss(m["id"]) and not A.dismiss("SUG-NOPE")
    A.refresh(TODAY)
    assert m["id"] not in {s["id"] for s in A.suggestions()["items"]}
    monitoring.create("w", g, 1440)
    assert not [s for s in A.discover(TODAY) if s["kind"] == "monitor"]


def test_alert_says_what_where_and_why_and_respects_the_level(temp_db):
    a = add(temp_db, "A", box(10, 50), "2024-01-01", "2024-06-01", ("2025-01-01", "2025-06-01"), area=40)
    b = add(temp_db, "B", box(10.1, 50), "2025-01-01", "2025-06-01", area=0.2)
    r = A.explain_alert("Testville", [b["event_id"]], [a["event_id"]], {"min_priority": 30})
    assert "Testville" in r["title"] and "50.0010, 10.0010" in r["body"] and "because" in r["body"] and "0 new and 1 continued" in r["body"] and "1 less important one stayed" in r["body"] and r["events"] == [a["event_id"]]
    assert A.explain_alert("Testville", [b["event_id"]], [], {"min_priority": 90}) is None


def test_due_only_once(temp_db):
    assert A.due() and not A.due()


def test_land_cover_outlook_shows_a_trend_only_where_it_was_proven():
    import numpy as np

    from terramind import landcover_forecast as L

    maps = {}
    for y in range(2018, 2026):
        m = np.full((100, 100), 2, np.uint8)            # trees
        m[: 5 * (y - 2017)] = 5                        # crops eat 5 rows a year
        maps[y] = m
    maps[2024][0, 0] = 10                              # a cloud keeps the class of the year before
    o = L.outlook(maps, np.ones((100, 100), bool), 0.01, (1, 5))
    by = {c["cover"]: c for c in o["classes"]}
    assert set(by) == {"trees", "crops"}
    assert by["crops"]["trend"] and 40 < by["crops"]["horizons"][0]["ha"] < 45 and by["crops"]["horizons"][0]["low_ha"] < 42 < by["crops"]["horizons"][0]["high_ha"]
    assert not by["trees"]["trend"] and by["trees"]["horizons"][0]["ha"] == by["trees"]["history"][-1]["ha"] and "nothing changes" in by["trees"]["basis"]
    assert by["crops"]["horizons"][0]["tested_horizon"] and not by["crops"]["horizons"][1]["tested_horizon"]
    assert o["turned"] == [{"from": "trees", "to": "crops", "ha": 35.0}]
