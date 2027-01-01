"""The plain answer about an area: what changed, why it matters, how sure, what to do next, and what nobody looked at."""
import json
import re

from shapely.geometry import box as rect, mapping

from terramind import event_store, intelligence, overview
from test_intelligence import add, box

BUILD, ROUGH, LOSS, GAIN = "new_construction_signal", "radar_backscatter_increase_signal", "vegetation_loss_signal", "vegetation_gain_signal"
Y1, Y2 = ("2022-01-01", "2023-01-01"), ("2023-01-01", "2024-01-01")
TOWN = mapping(rect(9.98, 49.98, 10.08, 50.06))


def scanned(g=TOWN, rid="RUN-1", start="2021-01-01", end="2026-12-31"):
    event_store.save_run(rid, None, {"roi_name": "Town", "geometry": g, "start": start, "end": end, "detectors": ["index", "cnn", "sar"], "max_grid_dimension": 1400},
                         [{"date": "2022-01-01"}, {"date": "2026-01-01"}], {"detectors_run": ["index", "cnn", "sar"], "patches_kept": 400})


def town(db):
    """A building seen by two satellites, one seen by one method only, a large field, and a meadow."""
    a = add(db, "A", box(10.0, 50.0), *Y1, cat=BUILD, index="cnn", area=1.2)
    add(db, "AR", box(10.0, 50.0), *Y1, cat=ROUGH, index="sar", area=1.2)
    b = add(db, "B", box(10.05, 50.0), *Y2, cat=BUILD, index="cnn", area=0.3)
    f = add(db, "F", box(10.03, 50.04, 0.008), *Y1, cat=LOSS, area=90)
    add(db, "M", box(10.0, 50.04), *Y1, cat=GAIN, area=8)
    return a["event_id"], b["event_id"], f["event_id"]


def test_it_answers_the_four_questions_in_plain_words(temp_db):
    a, b, field = town(temp_db)
    scanned()
    o = overview.build(TOWN, "Town", "2021-01-01", "2026-12-31")
    assert o["headline"] == "Town, 2021 to 2026: 1 place with likely new building work, and 1 possible one."
    first = o["look_first"]
    assert [p["event_id"] for p in first][0] == a and b in [p["event_id"] for p in first]
    assert field not in [p["event_id"] for p in first]           # the largest change is a field and matters least
    assert all(p["why"] and p["next"] and p["sure"] for p in first) and first[0]["sure"] == "Some evidence"
    weak = next(p for p in first if p["event_id"] == b)
    assert weak["sure"] == "Weak evidence, check the picture" and "pictures first" in weak["next"]
    assert o["checked"]["complete"] and o["checked"]["text"].startswith("All of Town was scanned")
    assert not any(t["do"] == "scan" for t in o["next"])
    # no codes, no positions, no values of an index in what a person or the model reads
    text = json.dumps([o["headline"], o["said"], [(p["what"], p["why"], p["next"], p["where"]) for p in first], o["together"] and [t["text"] for t in o["together"]], overview.as_sentences(o)])
    assert not re.search(r"TM-|EVT-|ndvi|°|signal", text, re.I)


def test_it_says_what_nobody_looked_at(temp_db):
    o = overview.build(TOWN, "Town")
    assert o["headline"] == "Town has not been scanned yet." and not o["look_first"] and [t["do"] for t in o["next"]] == ["scan"]
    town(temp_db)
    scanned(mapping(rect(9.98, 49.98, 10.08, 50.0)))             # the southern quarter
    o = overview.build(TOWN, "Town", "2021-01-01", "2026-12-31")
    assert "only 25% of Town was scanned" in o["checked"]["text"] and "Nothing can be said about the rest" in o["checked"]["text"]
    assert "scan" in [t["do"] for t in o["next"]]


def test_the_season_is_left_out_and_nothing_important_is_said_plainly(temp_db):
    add(temp_db, "S", box(10.0, 50.0), "2023-02-01", "2023-08-01", cat=LOSS, area=40)     # February against August
    scanned()
    o = overview.build(TOWN, "Town")
    assert "nothing important" in o["headline"] and o["counts"]["passing"] == 1 and not o["look_first"] and not o["important"]


def test_buildings_next_to_each_other_are_told_as_one(temp_db):
    for i in range(5):
        add(temp_db, f"E{i}", box(10.0 + i * 0.0045, 50.0), *Y1, cat=BUILD, index="cnn", area=0.4)
    scanned()
    t = overview.build(TOWN, "Town")["together"]
    assert t and t[0]["text"].startswith("5 places with new building work lie close together") and len(t[0]["event_ids"]) == 5


def test_a_rejected_change_is_not_told(temp_db):
    a, *_ = town(temp_db)
    ev = event_store.get_change_event(a)
    ev["review_status"] = "rejected"
    event_store.upsert_change_event(ev)
    assert a not in [p["event_id"] for p in overview.build(TOWN, "Town")["look_first"]]
    assert intelligence.find()["total"] >= 1


def test_index_values_leave_the_text_and_sizes_stay():
    said = overview.plain("Greenness fell from 0.48 to 0.04 on 0.9 ha near Jammu, and radar backscatter rose from -11.35 to -8.20 dB, 1.5 km from the river.", {})
    assert said == "Greenness fell on 0.9 ha near Jammu, and radar echo rose, 1.5 km from the river."
    assert overview.plain("It grew from 0.5 to 1.2 ha.", {}) == "It grew from 0.5 to 1.2 ha."
