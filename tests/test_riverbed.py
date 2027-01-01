"""River beds: moving sand and water are told apart from building work with the yearly land-cover maps."""
from __future__ import annotations


import numpy as np
from shapely.geometry import box

from terramind import intelligence, riverbed
from terramind.geo import bbox_to_polygon, to_wgs84_geojson
from terramind.raster_analysis import make_grid

CROPS, BARE, BUILT, WATER = 5, 8, 7, 1


def scene():
    """A river with a sand bank in the west, fields in the east, a desert patch far from water."""
    geometry = bbox_to_polygon(74.80, 32.70, 74.84, 32.73)
    grid = make_grid(geometry)
    maps = {}
    for y in range(2017, 2026):
        m = np.full((grid.height, grid.width), CROPS, np.uint8)
        m[:, 20:40] = WATER if y % 3 == 0 else BARE       # wet in some years only
        m[:, 40:50] = BARE                                # sand that never was under water
        m[:, 250:300] = BARE                              # dry bare ground
        maps[y] = m
    return geometry, grid, maps


def det(grid, c0, c1, category="new_construction_signal", after="2024-03-01"):
    t = grid.transform
    p = box(t.c + t.a * c0, t.f + t.e * 60, t.c + t.a * c1, t.f + t.e * 40)
    return {"change_category": category, "geometry": to_wgs84_geojson(p, grid.crs.to_epsg()), "after": {"date": after}, "uncertainty_flags": ["x"], "area_ha": 1.0, "index": "cnn"}


def test_marks_in_a_river_bed_get_the_flag_and_others_do_not():
    geometry, grid, maps = scene()
    sand, bank, field, desert, water = det(grid, 22, 38), det(grid, 41, 49), det(grid, 100, 120), det(grid, 260, 290), det(grid, 22, 38, "water_increase_signal")
    assert riverbed.mark([sand, bank, field, desert, water], grid, geometry, reader=lambda y, g: maps[y]) == 2
    assert sand["uncertainty_flags"] == ["x", "river_bed"] and "river_bed" in bank["uncertainty_flags"]
    assert all("river_bed" not in d["uncertainty_flags"] for d in (field, desert, water))


def test_ground_that_became_built_up_is_building_work():
    geometry, grid, maps = scene()
    maps[2025][:, 20:40] = BUILT
    d = det(grid, 22, 38)
    assert riverbed.mark([d], grid, geometry, reader=lambda y, g: maps[y]) == 0


def test_years_after_the_change_do_not_count():
    """A new lake is no old river bed."""
    _, grid, maps = scene()
    for y in range(2017, 2026):
        maps[y][:] = WATER if y >= 2023 else CROPS
    assert not riverbed.bed(maps, 2023, 10.0).any() and riverbed.bed(maps, 2024, 10.0).all()


def test_an_event_counts_as_watery_when_most_of_its_ground_does():
    a, b = ({"index": "cnn", "area_ha": x, "uncertainty_flags": f} for x, f in ((3.0, ["river_bed"]), (1.0, [])))
    assert intelligence.open_water({"detection_records": [a, b]})
    assert not intelligence.open_water({"detection_records": [{**a, "area_ha": 1.0}, b]})
