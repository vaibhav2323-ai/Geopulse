"""Questions about numbers: understood by fixed rules, counted by the database, equal to what a direct count gives."""
from __future__ import annotations

from datetime import date

import pytest

from terramind import questions, rag
from terramind.event_engine import attach_detection, new_event, review
from test_linking_methods import det

TODAY = date(2026, 6, 1)


@pytest.fixture
def db(temp_db):
    """Two analysed areas near Pune: Hinjawadi (two tiles, 4 events) and Ulwe (1 event)."""
    made = []
    plan = [("R1", "Hinjawadi · tile 1/2", "new_construction_signal", 100, ("2022-03-01", "2023-03-01")), ("R1", "Hinjawadi · tile 1/2", "new_construction_signal", 40, ("2023-04-01",)), ("R2", "Hinjawadi · tile 2/2", "vegetation_loss_signal", 300, ("2023-05-01",)),
            ("R2", "Hinjawadi · tile 2/2", "water_increase_signal", 60, ("2024-05-01",)), ("R3", "Ulwe, Raigad", "vegetation_loss_signal", 500, ("2024-06-01",))]
    for rid, name, x in (("R1", "Hinjawadi · tile 1/2", 0), ("R2", "Hinjawadi · tile 2/2", 0), ("R3", "Ulwe, Raigad", 30_000)):
        temp_db.save_roi(name, det(x - 500, -500, 9000, 9000)["geometry"], roi_id=rid)
        temp_db.save_run("RUN-" + rid, rid, {}, [{"acquired_at": "2021-01-01"}, {"acquired_at": "2024-06-01"}], {})
    for i, (roi, name, cat, size, days) in enumerate(plan):
        x = (30_000 if roi == "R3" else 0) + 1000 * i
        ev = new_event(det(x, 0, size, size, day=days[0], cat=cat), roi, name, {"run_id": "RUN-" + roi})
        for d in days[1:]:
            attach_detection(ev, det(x, 0, size, size, day=d, before=days[0], cat=cat))
        temp_db.upsert_change_event(ev)
        made.append(ev)
    review(made[0], "confirmed", "ann")
    temp_db.upsert_change_event(made[0])
    return made


def value(a, label):
    return next(f["value"] for f in a["facts"] if f["label"] == label)


@pytest.mark.parametrize("q, n", [
    ("How many change events are there?", 5), ("How many changes in Hinjawadi?", 4), ("How many events were detected in Ulwe?", 1), ("Number of construction events in Hinjawadi", 2),
    ("How many vegetation loss events are there in total?", 2), ("How many changes in Hinjawadi in 2023?", 3), ("How many changes since 2024?", 2), ("How many new events appeared in 2023?", 2),
    ("How many confirmed changes are there?", 1), ("How many events larger than 5 ha?", 2), ("How many changes in Hinjawadi before 2023?", 1)])
def test_counts(db, q, n):
    a = questions.answer(q)
    assert value(a, "Change events") == n and a["text"].startswith(f"{n} stored change"), a["text"]


def test_area_is_the_sum_of_the_outlines(db):
    a = questions.answer("How much area changed in Hinjawadi?")
    assert value(a, "Area (ha)") == round(sum(e["affected_area_ha"] for e in db[:4]), 1)


def test_which_area_most(db):
    a = questions.answer("Which region has the most changes?")
    assert a["text"].startswith("Hinjawadi has the most changes: 4.") and "Ulwe" in a["text"] and [r[:2] for r in a["table"]["rows"]] == [["Hinjawadi", 4], ["Ulwe, Raigad", 1]]


def test_kinds_years_and_comparison(db):
    assert {r[0]: r[1] for r in questions.answer("Show a breakdown of changes by category in Hinjawadi")["table"]["rows"]} == {"New construction": 2, "Vegetation loss": 1, "More water": 1}
    years = questions.answer("How many changes per year in Hinjawadi?")
    assert [r[:2] for r in years["table"]["rows"]] == [[2022, 1], [2023, 3], [2024, 1]]
    a = questions.answer("Were there more changes in Hinjawadi in 2023 than in 2022?")
    assert "3 stored changes had a change in 2023, 2 more than in 2022" in a["text"]


def test_largest_and_latest_name_real_events(db):
    assert questions.answer("What is the largest change in Hinjawadi?")["events"][0] == db[2]["event_id"]
    assert questions.answer("Show the latest changes")["events"][0] == db[4]["event_id"]
    assert len(questions.answer("List the 2 largest changes")["events"]) == 2


def test_summary_of_an_area(db):
    a = questions.answer("Summarise the changes in Hinjawadi")
    assert "4 stored changes" in a["text"] and a["events"][0] == db[2]["event_id"] and "TM-" not in a["text"] and "2021-01-01 to 2024-06-01" in a["coverage"]


def test_a_place_without_an_analysis_is_said_to_be_unknown_not_zero(db):
    a = questions.answer("How many changes are there in Berlin?")
    assert a["answered"] is False and "No analysis has covered Berlin" in a["text"]
    a = questions.answer("How many changes in Xyzzyville?")
    assert a["answered"] is False and "Xyzzyville" in a["text"]


@pytest.mark.parametrize("q", ["How many people moved to Navi Mumbai in 2024?", "Why did vegetation decrease in Hinjawadi?", "What does a radar signal mean?", "How many houses will be built next year?",
                               "Tell me about TM-1234567890", "How accurate is the building detection?", "Who owns the largest site?"])
def test_other_questions_are_left_to_the_evidence_search(db, q):
    assert questions.parse(q, today=TODAY) is None


@pytest.mark.parametrize("q, n, first", [
    ("Which events in Hinjawadi show new construction?", 2, "1.44 ha"), ("List the changes in Ulwe", 1, "25.0 ha"), ("Show me the vegetation loss events since 2023", 2, "25.0 ha"), ("Which building changes are there near Hinjawadi?", 2, "1.44 ha")])
def test_lists_come_from_the_database(db, q, n, first):
    a = questions.answer(q)
    assert a["intent"] == "list" and a["text"].startswith(f"{n} stored change") and len(a["table"]["rows"]) == n, a["text"]


def test_when_did_it_begin(db):
    a = questions.answer("When did the construction in Hinjawadi begin?")
    assert a["table"]["rows"][0][3] == "2022-03-01" and "first seen on 1 March 2022, the newest on 1 April 2023" in a["text"]


@pytest.mark.parametrize("q", ["Which changes in Hinjawadi are harvest?", "Which events were confirmed by radar and optical images?", "When did the changes near Hinjawadi begin and what could they be?", "Which changes look suspicious?", "What changed in Hinjawadi because of the metro?",
                               "Show me events where the model was wrong"])
def test_a_list_is_given_only_when_every_word_was_understood(db, q):
    assert questions.parse(q, today=TODAY) is None


def stays(temp_db, ev, kind):
    temp_db.upsert_change_event(ev | {"persistence": {"kind": kind}})


def test_lasting_and_seasonal_changes_are_told_apart_and_unjudged_ones_are_named(db, temp_db):
    stays(temp_db, db[2], "lasting")
    a = questions.answer("Which locations experienced persistent vegetation loss?")
    assert a["events"] == [db[2]["event_id"]] and "1 of 2 changes" in a["text"] and "The other 1 have too few images" in a["text"]
    stays(temp_db, db[4], "yearly")
    a = questions.answer("Where did trees disappear permanently?")
    assert a["events"] == [db[2]["event_id"]] and "Judged by the image series" in a["text"]
    assert questions.answer("Which vegetation losses are only seasonal?")["events"] == [db[4]["event_id"]]


def test_the_last_years_are_a_period():
    assert rag.parse_time("largest changes during the last three years", TODAY) == ("2023-06-01", "2026-06-01")
    assert rag.parse_time("in the past 18 months", TODAY) == ("2024-12-01", "2026-06-01")
    assert rag.parse_time("the last 2 years since 2021", TODAY) == ("2021-01-01", None)       # a year that is written wins


def test_a_distance_is_measured_on_the_real_outlines(db):
    lon, lat = db[2]["bbox"][0], db[2]["bbox"][1]
    a = questions.answer(f"How many changes are within 0.3 km of {lat:.5f}, {lon:.5f}?")
    assert value(a, "Change events") == 1, a["text"]
    assert questions.answer(f"What changed near {lat:.4f}, {lon:.4f}?")["events"][0] == db[2]["event_id"]
    a = questions.answer("How many changes are within 5 km of 52.5200, 13.4050?")
    assert a["answered"] is False and "No analysis has covered" in a["text"]


def test_two_areas_side_by_side(db):
    a = questions.answer("Compare vegetation loss in Hinjawadi and Ulwe from 2022 to 2024")
    assert a["intent"] == "compare_places" and [r["name"] for r in a["regions"]] == ["Hinjawadi", "Ulwe, Raigad"]
    assert a["table"]["rows"][0] == ["Vegetation loss", 1, 9.0, 1, 25.0] and "per km²" in a["text"] and ("the larger share" in a["text"] or "the largest share" in a["text"])
    assert questions.answer("Is there more construction in Hinjawadi than in Ulwe?")["table"]["rows"][0] == ["New construction", 2, round(db[0]["affected_area_ha"] + db[1]["affected_area_ha"], 1), 0, 0.0]


def test_the_best_supported_changes_come_with_their_reasons(db):
    a = questions.answer("Which events have the highest confidence?")
    assert a["events"][0] == db[0]["event_id"] and a["table"]["rows"][0][3] == "high" and "a person checked it" in a["text"] and "not a probability" in a["text"]


def test_this_area_without_a_selection_is_asked_back_and_not_counted_everywhere(db):
    a = questions.answer("How many water-body changes occurred in a selected region?")
    assert a["answered"] is False and "No area is selected" in a["text"] and not a["facts"]
    a = questions.answer("How many water-body changes occurred in the selected region?", bbox=list(db[3]["bbox"]))
    assert value(a, "Change events") == 1


def test_ask_counts_without_a_language_model(db):
    r = rag.ask("How many changes in Hinjawadi?")       # the tests point to a model address where nothing runs
    assert r["route"] == "database" and r["answered"] and r["statistics"]["facts"][0]["value"] == 4


def test_rejected_and_merged_events_are_not_counted(db, temp_db):
    review(db[1], "rejected", "ann")
    temp_db.upsert_change_event(db[1])
    assert value(questions.answer("How many changes in Hinjawadi?"), "Change events") == 3


def test_model_answers_are_reused_until_a_record_changes(db, monkeypatch):
    calls = []
    monkeypatch.setattr(rag, "_ask_model", lambda q, **k: calls.append(q) or {"question": q, "answered": True, "model": {"model": "m"}})
    assert [rag.ask("Why is this  here?")["cached"], rag.ask("why is this here?")["cached"]] == [False, True] and len(calls) == 1
    rag.put("document", "x", "A new plan", "Text of a new plan for the town.", "test")
    assert rag.ask("Why is this here?")["cached"] is False
