"""Linking methods: distance limits per category, geometry agreement, explanations and the spatial index."""
from __future__ import annotations

import uuid

import pytest

from terramind.event_engine import AssociationConfig, EventError, associate, distance_limit, new_event, process_detections
from terramind.geo import area_ha, bbox_to_polygon, shape_similarity

LON, LAT = 73.0, 18.6
M = 1 / 105_500           # degrees of longitude per metre here, close enough for these tests
N = 1 / 110_700


def det(x, y, w=40, h=40, day="2021-02-01", before="2020-02-01", cat="new_construction_signal", index="cnn"):
    g = bbox_to_polygon(LON + x * M, LAT + y * N, LON + (x + w) * M, LAT + (y + h) * N)
    return {"detection_id": "D-" + uuid.uuid4().hex[:6], "geometry": g, "area_ha": area_ha(g), "change_category": cat, "index": index, "direction": "increase",
            "before": {"item_id": before, "date": before}, "after": {"item_id": day, "date": day}, "evidence_score": 0.5, "uncertainty_flags": []}


def run(dets, **cfg):
    return process_detections(dets, [], roi_id=None, roi_name="t", provenance={"run_id": "R"}, cfg=AssociationConfig(**cfg))


def test_building_limit_keeps_neighbours_apart_and_site_limit_joins_them():
    pair = [det(0, 0), det(70, 0, day="2022-02-01", before="2021-02-01")]            # 30 m apart
    assert len(run(pair, place="building")["events"]) == 2
    assert len(run(pair, place="site")["events"]) == 1


def test_limits_differ_by_category_and_can_be_overridden():
    cfg = AssociationConfig(place="site", distance_m={"water_increase_signal": 7})
    assert distance_limit(cfg, "new_construction_signal", "new_construction_signal") == 45
    assert distance_limit(cfg, "water_increase_signal", "water_increase_signal") == 7
    assert distance_limit(cfg, "new_construction_signal", "vegetation_loss_signal") == 20       # two signals: the stricter limit
    with pytest.raises(EventError):
        distance_limit(AssociationConfig(place="city"), "new_construction_signal", "new_construction_signal")


def test_decision_explains_the_link():
    first = new_event(det(0, 0), None, "t", {"run_id": "R"})
    d = associate(det(10, 0, day="2022-02-01"), [first], AssociationConfig())
    assert d["action"] == "ATTACH" and d["method"] == "distance"
    assert d["reason"].startswith(f"Detection linked to {first['event_id']} because its outline overlaps by 75%")
    assert "temporal continuity is established (365 days" in d["reason"]
    assert d["evidence"]["distance_limit_m"] == 5 and d["evidence"]["gap_days"] == 365


@pytest.mark.parametrize("second, words", [
    (det(500, 0, day="2022-02-01"), "no open event lies close enough"),
    (det(0, 0, day="2024-02-01"), "last observed 1095 days earlier"),
    (det(0, 0, day="2022-02-01", cat="water_increase_signal", index="mndwi"), "different kind of change"),
])
def test_decision_explains_a_new_event(second, words):
    d = associate(second, [new_event(det(0, 0), None, "t", {"run_id": "R"})], AssociationConfig())
    assert d["action"] == "CREATE" and words in d["reason"]


def test_overlap_wins_over_touching_and_the_larger_share_wins():
    a, b = (new_event(det(x, 0), None, "t", {"run_id": "R"}) for x in (0, 42))
    assert associate(det(30, 0, day="2022-02-01"), [a, b], AssociationConfig())["event_id"] == b["event_id"]


def test_link_never_stretches_an_event_beyond_the_limit():
    d = associate(det(1060, 0, day="2022-02-01"), [new_event(det(0, 0, w=1000), None, "t", {"run_id": "R"})], AssociationConfig(place="site", distance_m={"new_construction_signal": 80}, max_extent_m=900))
    assert d["action"] == "CREATE" and "larger than 900 m" in d["reason"]


def test_geometry_method_rejects_a_poor_match_and_reports_shape():
    first = new_event(det(0, 0, w=400, h=400), None, "t", {"run_id": "R"})
    touching, same = det(401, 0, w=10, h=10, day="2022-02-01"), det(5, 5, w=400, h=400, day="2022-02-01")
    cfg = AssociationConfig(method="geometry")
    assert associate(touching, [first], cfg)["action"] == "CREATE"
    d = associate(same, [first], cfg)
    assert d["action"] == "ATTACH" and d["evidence"]["shape_similarity"] > 0.95 and "the shapes agree by" in d["reason"]


def test_patch_that_joins_two_events_merges_them_only_when_asked():
    dets = [det(0, 0), det(60, 0), det(0, 0, w=100, day="2022-02-01", before="2021-02-01")]
    live = lambda r: [e for e in r["events"].values() if e["lifecycle_state"] != "resolved"]  # noqa: E731
    assert len(live(run(dets, auto_merge=False))) == 2
    merged = run(dets, auto_merge=True)
    assert len(live(merged)) == 1 and len(merged["merges"]) == 1


def test_same_images_twice_add_nothing():
    d = [det(0, 0), det(200, 0)]
    once = run(d)
    again = process_detections([{**x, "detection_id": x["detection_id"] + "b"} for x in d], list(once["events"].values()), roi_id=None, roi_name="t", provenance={"run_id": "R2"})
    assert not again["created"] and [x["action"] for x in again["decisions"]] == ["DUPLICATE"] * 2


def test_nearby_index_gives_the_same_events_as_checking_all(monkeypatch):
    import random

    from terramind import event_engine as E

    rnd = random.Random(3)
    dets = [det(rnd.uniform(0, 3000), rnd.uniform(0, 3000), rnd.uniform(10, 90), rnd.uniform(10, 90), day=f"{y}-02-01", before=f"{y - 1}-02-01") for y in (2020, 2021, 2022) for _ in range(60)]
    groups = lambda r: sorted(sorted(d["detection_id"] for d in e["detection_records"]) for e in r["events"].values())  # noqa: E731
    fast = groups(run(dets, place="site"))
    monkeypatch.setattr(E._Nearby, "around", lambda self, g: list(self.events.values()))
    assert fast == groups(run(dets, place="site"))


def test_shape_similarity():
    a, b = det(0, 0)["geometry"], det(300, 0)["geometry"]
    assert shape_similarity(a, b) > 0.97
    assert shape_similarity(a, det(0, 0, w=400, h=10)["geometry"]) < 0.3


def test_unknown_method_is_an_error():
    with pytest.raises(EventError):
        associate(det(0, 0), [], AssociationConfig(method="magic"))


# ---------------------------------------------------------------- four situations the engine has to tell apart (version 1.3)

def live(result):
    return [e for e in result["events"].values() if e["lifecycle_state"] != "resolved"]


def test_one_growing_construction_site_stays_one_event():
    """Two halls begin 60 m apart, the site rests for two years, then the ground between them is built on."""
    r = run([det(0, 0, day="2019-02-01", before="2018-09-01"), det(100, 0, day="2019-02-01", before="2018-09-01"), det(45, 0, w=50, day="2021-06-01", before="2021-01-01")], place="site")
    assert len(live(r)) == 1 and r["merges"][0]["into"] == live(r)[0]["event_id"]
    e = live(r)[0]
    assert e["growth"]["pattern"] == "growing" and [s["date"] for s in e["growth"]["steps"]] == ["2019-02-01", "2021-06-01"]
    assert e["growth"]["steps"][1]["new_ha"] > 0 and e["growth"]["steps"][1]["total_ha"] == pytest.approx(e["affected_area_ha"], rel=0.01)


def test_two_neighbouring_sites_with_their_own_history_stay_two_events():
    dets = [det(x, 0, day=f"{y}-02-01", before=f"{y - 1}-09-01") for y in (2019, 2020, 2021) for x in (0, 100)]     # 60 m of untouched ground between them
    assert sorted(len(e["detection_records"]) for e in live(run(dets, place="site"))) == [3, 3]


def test_expansion_of_one_building_is_an_update_not_a_new_event():
    r = run([det(0, 0, day="2021-02-01"), det(38, 0, w=20, day="2022-02-01", before="2021-02-01")], place="building")
    assert len(live(r)) == 1 and live(r)[0]["growth"]["pattern"] == "growing"


def test_new_building_near_an_existing_event_is_separate_for_buildings_and_part_of_the_site_for_sites():
    dets = [det(0, 0, day="2021-02-01"), det(65, 0, day="2022-02-01", before="2021-02-01")]       # 25 m apart
    assert len(live(run(dets, place="building"))) == 2 and len(live(run(dets, place="site"))) == 1


def test_judged_events_are_never_joined_by_the_program():
    for status in ("confirmed", "rejected"):
        a, b = (new_event(det(x, 0, day="2021-02-01"), None, "t", {"run_id": "R"}) for x in (0, 100))
        b["review_status"] = status
        r = process_detections([det(45, 0, w=50, day="2022-02-01", before="2021-02-01")], [a, b], roi_id=None, roi_name="t", provenance={"run_id": "R2"}, cfg=AssociationConfig(place="site"))
        assert len(live(r)) == 2 and not r["merges"]


def test_stored_event_keeps_its_number_when_places_grow_together():
    """The patch lies nearer to the event made in the same run, but the older, stored one survives and is reported as updated."""
    old = new_event(det(0, 0, day="2020-02-01"), None, "t", {"run_id": "R"})
    r = process_detections([det(120, 0, day="2021-02-01", before="2020-02-01"), det(70, 0, w=45, day="2022-02-01", before="2021-02-01")], [old], roi_id=None, roi_name="t", provenance={"run_id": "R2"}, cfg=AssociationConfig(place="site"))
    assert [e["event_id"] for e in live(r)] == [old["event_id"]] and r["created"] == [] and r["updated"] == [old["event_id"]]


def test_plants_that_change_again_after_years_are_a_new_event_even_on_a_site():
    dets = [det(0, 0, day=d, before=b, cat="vegetation_loss_signal", index="ndvi") for d, b in (("2019-02-01", "2018-02-01"), ("2021-06-01", "2021-01-01"))]
    assert len(live(run(dets, place="site"))) == 2
