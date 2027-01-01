"""Event index, ranking, connections, exact questions, map tiles and the search index. Made-up events test the logic only."""
from __future__ import annotations

import mapbox_vector_tile as mvt
import pytest

from terramind import intelligence as I, maptiles, rag
from terramind.event_engine import attach_detection, new_event
from terramind.geo import bbox_to_polygon


def box(lon, lat, size=0.002):
    return bbox_to_polygon(lon, lat, lon + size, lat + size)


def det(i, g, before, after, cat="vegetation_loss_signal", index="ndvi", area=4.0, delta=None):
    return {"detection_id": i, "index": index, "direction": "decrease", "change_category": cat, "geometry": g, "area_ha": area, "n_pixels": 40, "mean_delta": delta if delta is not None else 0.7 if index == "cnn" else -0.3, "evidence_score": 0.8,
            "before": {"item_id": f"{i}b", "date": before}, "after": {"item_id": f"{i}a", "date": after}}


def add(store, i, g, before, after, *more, run="RUN-AAA", **k):
    ev = new_event(det(i, g, before, after, **k), "ROI-1", "Test", {"run_id": run})
    for n, (b, a) in enumerate(more):
        attach_detection(ev, det(f"{i}-{n}", g, b, a, **k), {"method": "test"})
    store.upsert_change_event(ev)
    return ev


def test_moments_and_episodes():
    assert I.moments(["2024-01-01", "2024-01-20", "2024-06-01"]) == 2
    d = lambda b, a: {"before": {"date": b}, "after": {"date": a}}
    assert I.episodes([d("2020-01-01", "2021-01-01"), d("2021-01-01", "2022-01-01")]) == 1      # it simply went on
    assert I.episodes([d("2020-01-01", "2021-01-01"), d("2023-01-01", "2024-01-01")]) == 2      # quiet from 2021 to 2023


def test_priority_parts_and_review():
    p = I.parts(100, 4, 3, 1)
    assert set(p.values()) == {1.0} and I.priority(p, I.WEIGHTS) == 100
    assert I.priority(p, I.WEIGHTS, review="rejected") == 0
    assert I.priority(p, I.WEIGHTS, water=True) == 30
    assert I.priority(I.parts(0.1, 1, 1, 0), I.WEIGHTS) == 0


def test_find_by_distance_uses_the_real_circle(temp_db):
    a = add(temp_db, "A", box(10.0, 60.0), "2023-01-01", "2023-06-01")
    add(temp_db, "B", box(10.085, 60.043), "2023-01-01", "2023-06-01")   # inside the box around 5 km, but 6.7 km away
    r = I.find(near=(10.0, 60.0, 5))
    assert [e["event_id"] for e in r["events"]] == [a["event_id"]] and r["total"] == 1
    assert I.find(near=(10.0, 60.0, 8))["total"] == 2
    assert I.find(bbox=(9, 59, 11, 61), families=["water"])["total"] == 0
    assert I.find(end="2022-12-31")["total"] == 0 and I.find(start="2023-06-01")["total"] == 2


def test_repeated_first_longest_and_years(temp_db):
    once = add(temp_db, "A", box(10, 50), "2020-01-01", "2021-01-01")
    again = add(temp_db, "B", box(10.1, 50), "2018-01-01", "2019-01-01", ("2022-01-01", "2023-01-01"))
    assert [e["event_id"] for e in I.find(repeated=True)["events"]] == [again["event_id"]]
    assert I.find(sort="first")["events"][0]["event_id"] == again["event_id"] == I.find(sort="longest")["events"][0]["event_id"]
    assert [(y["year"], y["events"]) for y in I.timeline()] == [(2019, 1), (2021, 1), (2023, 1)]
    assert "2 times" in I.describe(again["event_id"])["course"] and I.describe(once["event_id"])["rank_in_area"] in (1, 2)


def test_connections(temp_db):
    a = add(temp_db, "A", box(10, 50), "2020-01-01", "2020-06-01")
    b = add(temp_db, "B", box(10.0002, 50), "2021-01-01", "2021-06-01", cat="vegetation_gain_signal")
    c = add(temp_db, "C", box(10.004, 50), "2021-01-01", "2021-06-01")
    add(temp_db, "D", box(10.2, 50), "2021-01-01", "2021-06-01")
    rel = {r["event_id"]: {x["kind"] for x in r["relations"]} for r in I.relations(a["event_id"])}
    assert set(rel) == {b["event_id"], c["event_id"]}
    assert {"followed_by", "reversed"} <= rel[b["event_id"]] and rel[c["event_id"]] == {"near"}
    back = I.relations(b["event_id"])[0]
    assert back["event_id"] == a["event_id"] and back["relations"][0]["text"].startswith("came before")
    c["lifecycle_state"] = "resolved"
    temp_db.upsert_change_event(c)
    assert {r["event_id"] for r in I.relations(a["event_id"])} == {b["event_id"]}


def test_similar_prefers_the_like_event(temp_db):
    a = add(temp_db, "A", box(10, 50), "2020-01-01", "2020-06-01", area=5)
    like = add(temp_db, "B", box(40, 10), "2021-01-01", "2021-06-01", area=5)
    add(temp_db, "C", box(41, 10, 0.05), "2015-01-01", "2016-01-01", ("2019-01-01", "2020-01-01"), area=900)
    add(temp_db, "D", box(42, 10), "2021-01-01", "2021-06-01", cat="water_increase_signal")
    s = I.similar(a["event_id"])
    assert s[0]["event_id"] == like["event_id"] and s[0]["likeness"] > s[1]["likeness"] and len(s) == 2


def test_run_links_and_old_events_are_filled_in(temp_db):
    a = add(temp_db, "A", box(10, 50), "2020-01-01", "2020-06-01", run="RUN-ONE")
    a["history"].append({"at": "2024-01-01T00:00:00+00:00", "action": "UPDATE", "actor": "system", "details": {"run_id": "RUN-TWO"}})
    temp_db.upsert_change_event(a)
    for run in ("RUN-ONE", "RUN-TWO"):
        assert temp_db.count_change_events(run_id=run) == 1
    assert temp_db.count_change_events(run_id="RUN-THREE") == 0
    with temp_db._connect() as c:
        for t in ("gp_event_index", "gp_run_events", "gp_detections"):
            c.execute(f"DELETE FROM {t}")
    temp_db.init_db()   # as after an upgrade from version 1.0.0
    assert temp_db.count_change_events(run_id="RUN-TWO") == 1 and I.find()["total"] == 1


def test_weights_change_the_order(temp_db):
    big = add(temp_db, "A", box(10, 50, 0.02), "2020-01-01", "2020-06-01")
    long = add(temp_db, "B", box(11, 50, 0.001), "2018-01-01", "2019-01-01", ("2019-01-01", "2020-01-01"), ("2020-01-01", "2021-01-01"), ("2021-01-01", "2022-01-01"))
    I.set_weights({"size": 100, "lasting": 0})
    assert I.find()["events"][0]["event_id"] == big["event_id"]
    I.set_weights({"size": 0, "lasting": 100})
    assert I.find()["events"][0]["event_id"] == long["event_id"]
    for bad in ({"colour": 3}, {"size": -1}, {"size": 0, "lasting": 0, "independent": 0, "evidence": 0}):
        with pytest.raises(ValueError):
            I.set_weights(bad)


def test_map_tiles(temp_db):
    a = add(temp_db, "A", box(10.001, 50.001), "2020-01-01", "2020-06-01")
    add(temp_db, "B", box(10.02, 50.02), "2020-01-01", "2020-06-01")
    t = mvt.decode(maptiles.tile(2, 2, 1), default_options={"y_coord_down": True})
    assert [f["properties"]["n"] for f in t["events"]["features"]] == [2] and "id" not in t["events"]["features"][0]["properties"]
    x, y = (int(v * 2 ** 14) for v in I.mercator(10.002, 50.002))
    t = mvt.decode(maptiles.tile(14, x, y), default_options={"y_coord_down": True})
    assert a["event_id"] in [f["properties"]["id"] for f in t["outlines"]["features"]]
    gx, gy = I.mercator(10.002, 50.002)
    px = next(f for f in t["events"]["features"] if f["properties"]["id"] == a["event_id"])["geometry"]["coordinates"]
    assert abs(px[0] - (gx * 2 ** 14 - x) * 4096) <= 2 and abs(px[1] - (gy * 2 ** 14 - y) * 4096) <= 2
    assert maptiles.tile(2, 2, 1, families=["water"]) != maptiles.tile(2, 2, 1)
    before = maptiles.current_version()
    add(temp_db, "C", box(10.03, 50.03), "2020-01-01", "2020-06-01")
    assert maptiles.current_version() != before
    assert mvt.decode(maptiles.tile(2, 2, 1))["events"]["features"][0]["properties"]["n"] == 3
    with pytest.raises(ValueError):
        maptiles.tile(2, 9, 0)


def test_a_group_on_the_map_is_named_after_a_kind_only_if_most_of_it_is(temp_db):
    add(temp_db, "A", box(10.001, 50.001), "2020-01-01", "2020-06-01")
    add(temp_db, "B", box(10.002, 50.002), "2020-01-01", "2020-06-01", cat="radar_backscatter_increase_signal")
    kind = lambda: mvt.decode(maptiles.tile(2, 2, 1))["events"]["features"][0]["properties"]["family"]  # noqa: E731
    assert kind() == "mixed"
    for i in range(3):
        add(temp_db, f"R{i}", box(10.003 + i / 1000, 50.003), "2020-01-01", "2020-06-01", cat="radar_backscatter_increase_signal")
    assert kind() == "radar"


def test_position_and_distance_in_a_question(temp_db):
    assert rag.parse_point("near 19.0247° N, 73.0600° E?") == (73.06, 19.0247) and rag.parse_point("at -33.9, 18.4") == (18.4, -33.9)
    assert rag.parse_point("33.9 S, 70.6 W") == (-70.6, -33.9)
    assert rag.parse_point("between 2020 and 2026") is None and rag.parse_point("5, 10 images") is None
    assert rag.parse_radius("within 5 km of Pune") == 5 and rag.parse_radius("within 500 m") == 0.5 and rag.parse_radius("since 2020") is None
    u = rag.understand("changes within 5 km of Pune")
    assert u["near"][2] == 5 and u["bbox"][2] - u["bbox"][0] < 0.12


def test_search_index_follows_every_change(temp_db):
    put = lambda i, text, **k: rag.put("document", i, f"Title {i}", text, "test", **k)
    put("a", "flood wall near the harbour", bbox=(1, 1, 2, 2), start="2020-01-01", end="2020-12-31")
    put("b", "flood in the valley", bbox=(50, 1, 51, 2), start="2024", end="2024")
    get = lambda **k: [d["ref_id"] for d in rag.retrieve("flood", 5, mode="keyword", understand_question=False, **k)["items"]]
    assert set(get()) == {"a", "b"} and get(bbox=[0, 0, 3, 3]) == ["a"] and get(start="2023-01-01") == ["b"] and get(end="2021-01-01") == ["a"]
    put("a", "nothing of interest", bbox=(1, 1, 2, 2))
    assert get() == ["b"]
    put("c", "another flood")
    assert set(get()) == {"b", "c"} and set(get(bbox=[0, 0, 3, 3])) == {"c"}   # records without a place are never filtered out
    assert rag.delete([d for d in rag.retrieve("valley", 1, mode="keyword", understand_question=False)["items"]][0]["doc_id"])
    assert get() == ["c"]


def test_a_place_is_described_by_counted_sentences(temp_db):
    from terramind import event_engine, intelligence, rag
    from test_linking_methods import LAT, LON, det

    for i, (x, cat, stays) in enumerate(((0, "vegetation_loss_signal", "yearly"), (300, "vegetation_loss_signal", "lasting"), (5, "new_construction_signal", None), (900, "vegetation_gain_signal", None))):
        ev = event_engine.new_event(det(x, 0, 100, 100, cat=cat, day=f"202{i + 1}-02-01"), "R1", "Here", {"run_id": "RUN-1"})
        temp_db.upsert_change_event(ev | ({"persistence": {"kind": stays, "text": "."}} if stays else {}))
    box = [LON - 0.01, LAT - 0.01, LON + 0.02, LAT + 0.01]
    said, largest = intelligence.brief(box, ["vegetation"], losses=True)
    assert said[0] == "Counted in all stored changes in this place: Vegetation loss, 2 changes, 2.0 ha."
    assert said[1].startswith("First seen per year: 2021: 1 change with 1.0 ha together; 2022: 1 change")
    assert said[2] == "Compared with the same season in other years: 1 change: lasted; 1 change: part of the yearly cycle."
    assert said[3].startswith("On the same ground or touching: 1 of the changes “Vegetation loss” meet “New construction”") and "not a cause" in said[3]
    assert len(largest) == 2 and intelligence.sentence(largest[0]).startswith(largest[0]["event_id"] + ": Vegetation loss, 1.0")
    assert intelligence.brief([0, 0, 1, 1]) == ([], [])
    assert rag._families("Why did the forest disappear near the river?") == ["vegetation", "water"] and rag._families("What happened here?") is None


def test_sentences_do_not_speak_of_evidence_numbers():
    from terramind import grounding
    from terramind.grounding import OBSERVATION, Evidence, check_claims, number

    items = number([Evidence(OBSERVATION, "5 changes lie on the same ground.", "s"), Evidence(OBSERVATION, "TM-AAAAAAAAAA: New construction, 3.00 ha.", "s", None, {"event_id": "TM-AAAAAAAAAA"})])
    say = lambda text, ids: [x["text"] for k in ("observations", "interpretations") for x in check_claims([{"text": text, "kind": "observation", "evidence": ids}], items)[k]]
    assert say("There are 5 changes on the same ground, as shown by E1.", ["E1"]) == ["There are 5 changes on the same ground."]
    assert grounding.without_numbers_of_evidence("Built up, shown by TM-AB12CD34EF, TM-AB12CD34EF and TM-AB12CD34EF.", {}) == "Built up, shown by TM-AB12CD34EF."
    assert say("E1 shows that 5 changes lie on the same ground.", ["E1"]) == ["5 changes lie on the same ground."]
    assert say("The change E2 has an area of 3.00 ha.", ["E1"]) == ["The change TM-AAAAAAAAAA has an area of 3.00 ha."]
