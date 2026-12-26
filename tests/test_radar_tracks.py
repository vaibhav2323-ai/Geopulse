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
