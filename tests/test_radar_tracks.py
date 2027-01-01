"""Radar pass matching: joined frames, orbit numbering and a satellite that passes on other days of the cycle."""
from datetime import date

from terramind.geo import bbox_to_polygon
from terramind.sar_service import SarCatalog, SarScene, join_frames, relative_orbit

AREA = bbox_to_polygon(10.0, 0.0, 10.1, 0.1)


def scene(d, t, box, platform="S1A", orbit=7):
    from terramind.geo import coverage_pct
    fp = bbox_to_polygon(*box)
    return SarScene(f"{platform}-{d}-{t}", "p", d, t, platform, orbit, "descending", coverage_pct(AREA, fp) or 0.0, fp)


def test_orbit_numbers_follow_the_move_of_s1c():
    assert relative_orbit("S1A", 175 * 300 + 43) == 146
    assert relative_orbit("S1C", 175 * 10 + 142, "2026-06-08") == 146
    assert relative_orbit("S1C", 175 * 10 + 69, "2026-06-27") == 146
    assert relative_orbit("S1D", 175 * 10 + 12, "2026-08-08") == 146


def test_frames_of_one_pass_are_joined():
    a, b = scene("2026-01-01", "050000", (9, 0.05, 11, 2)), scene("2026-01-01", "050025", (9, -2, 11, 0.05))
    joined = [s for s in join_frames([a, b], AREA) if s.parts]
    assert len(joined) == 1 and joined[0].coverage_pct > 99.9 and joined[0].summary()["frames"] == [a.product_id, b.product_id]
    other_day = scene("2026-01-02", "050025", (9, -2, 11, 0.05))
    assert not [s for s in join_frames([a, other_day], AREA) if s.parts]


def test_same_track_uses_every_satellite_of_the_pass():
    full = (9, -1, 11, 1)
    have = {date(2026, 1, 3): "S1A", date(2026, 1, 15): "S1A", date(2026, 1, 27): "S1A", date(2026, 1, 10): "S1D", date(2026, 1, 22): "S1D"}

    class Fake(SarCatalog):
        def __init__(self):
            self.asked = []

        def scenes_on(self, d, geometry, near_time=None):
            self.asked.append(d)
            return [scene(d.isoformat(), "050010", full, have[d], 99)] if d in have else []
    c = Fake()
    got = c.same_track(scene("2026-01-03", "050000", full), AREA, date(2026, 1, 1), date(2026, 1, 31))
    assert [s.date for s in got] == [d.isoformat() for d in sorted(have)]
    assert {s.track for s in got} == {"descending-7"}
    assert len(c.asked) < 31


def test_the_same_month_of_an_earlier_year():
    from terramind.sar_analysis import same_month_before as f

    assert f(date(2021, 7, 15), date(2021, 8, 20)) is None                      # same season: nothing to check
    assert f(date(2021, 7, 15), date(2022, 7, 20)) == date(2020, 7, 20)         # a year apart: fields carry another crop every year
    assert f(date(2021, 12, 20), date(2022, 1, 10)) is None                     # also across the new year
    assert f(date(2021, 7, 15), date(2023, 1, 15)) == date(2021, 1, 15)
    assert f(date(2021, 7, 15), date(2021, 10, 31)) == date(2020, 10, 28)
    assert f(date(2015, 2, 1), date(2015, 8, 1)) is None                        # no radar images that early


def test_a_harvest_is_left_out_and_a_new_building_stays():
    import numpy as np

    from terramind.raster_analysis import make_grid
    from terramind.sar_analysis import detect

    area = bbox_to_polygon(10.0, 0.0, 10.02, 0.02)
    grid = make_grid(area, 10)
    full = (9, -1, 11, 1)
    was, now, year_before = ([scene(d, "050000", full)] for d in ("2021-07-15", "2023-01-15", "2021-01-15"))
    flat = np.full((grid.height, grid.width), -10.0, np.float32)
    field, house = (slice(20, 60), slice(20, 60)), (slice(120, 140), slice(120, 140))
    summer, winter, old_winter = flat.copy(), flat.copy(), flat.copy()
    winter[field] = old_winter[field] = -16            # bare every winter
    winter[house] = -3                                 # only now
    both = lambda a: {"vv": a, "vh": a}
    comps = {(s[0].product_id,): both(a) for s, a in ((was, summer), (now, winter), (year_before, old_winter))}
    plain = detect(was, now, grid, area, composites=comps)
    checked = detect(was, now, grid, area, composites=comps, references=[year_before])
    assert {d["category"] if "category" in d else d["change_category"] for d in plain["detections"]} == {"radar_backscatter_increase_signal", "radar_backscatter_decrease_signal"}
    season = {d["direction"]: "same_in_an_earlier_year" in d["uncertainty_flags"] for d in checked["detections"]}
    assert len(plain["detections"]) == len(checked["detections"]) == 2 and season == {"increase": False, "decrease": True}
    assert checked["season_check"]["date"] == "2021-01-15" and 15 < checked["season_check"]["seasonal_ha"] < 17
    assert plain["season_check"] is None
    older = [scene("2020-01-15", "050000", full)]
    wet = flat.copy()
    wet[house] = -3                                    # the same place was as bright two winters before, so it is not new
    two = detect(was, now, grid, area, composites=comps | {(older[0].product_id,): both(wet)}, references=[year_before, older])
    assert all("same_in_an_earlier_year" in d["uncertainty_flags"] for d in two["detections"]) and two["season_check"]["dates"] == ["2021-01-15", "2020-01-15"]


def test_earlier_years_of_a_series_are_used_without_new_images():
    from terramind.sar_analysis import earlier_years

    groups = [{"date": d, "scenes": [d]} for d in ("2019-02-01", "2020-01-10", "2020-07-10", "2021-01-20", "2022-01-15", "2023-01-15")]
    assert earlier_years("2022-01-15", "2023-01-15", groups) == [["2021-01-20"], ["2020-01-10"], ["2019-02-01"]]       # the image before the change itself is the comparison, not a reference
    assert earlier_years("2020-07-10", "2021-01-20", groups) == [["2020-01-10"], ["2019-02-01"]]
    assert earlier_years("2019-02-01", "2020-01-10", groups) == []


def test_a_radar_change_that_returns_every_year_is_called_the_season(temp_db):
    from terramind import event_engine, sites
    from test_linking_methods import det

    for i, flags in enumerate((["same_in_an_earlier_year"], [])):
        d = det(3000 * i, 0, 100, 100, day="2023-01-15", before="2022-07-15", cat="radar_backscatter_decrease_signal") | {"index": "sar", "detector": "sar-logratio-v1", "uncertainty_flags": flags}
        temp_db.upsert_change_event(event_engine.new_event(d, "R1", "Here", {"run_id": "RUN-1"}))
    got = sites.top(limit=5)["sites"]
    assert sorted((s["confidence"]["seasonal"], "yearly cycle" in s["headline"]) for s in got) == [(False, False), (True, True)]
