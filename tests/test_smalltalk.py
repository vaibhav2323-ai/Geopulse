"""Messages that need no language model, and the ones that must still go to it."""
from __future__ import annotations

from datetime import date

import pytest

from terramind import smalltalk

NOW = date(2026, 12, 1)


@pytest.mark.parametrize("text", ["how are ur", "How are you?", "hi", "Hii", "hello there", "hey, how are you doing?", "thanks!", "thank you so much", "who are you?", "what can you do", "help", "good morning", "ok", "bye", "namaste", "kaise ho", "how do you work", "whats up"])
def test_small_talk_gets_a_reply(text):
    said = smalltalk.reply(text, "in Jammu")
    assert said and "TM-" not in said


@pytest.mark.parametrize("text", ["what changed here", "how are the forests in Jammu", "how are you sure about this change", "hi, show changes in Pune", "what can you say about Jammu", "how many changes are there", "help me find new buildings", "no new buildings since 2020?"])
def test_real_questions_are_no_small_talk(text):
    assert smalltalk.reply(text, "in Jammu") is None and not smalltalk.unclear(text)


@pytest.mark.parametrize("text, tool, more", [
    ("What changed here?", "overview", {}), ("what has changed since 2022", "overview", {"from": 2022, "to": 2026}), ("give me insights", "overview", {}), ("summary of this area", "overview", {}), ("what changed in the whole city", "overview", {}),
    ("Make a report", "report", {}), ("Predict growth for the next 3 years", "predict", {"years_ahead": 3}), ("Monitor this every month", "monitor", {"every_days": 30}), ("Which part changed most?", "rank_places", {}), ("Compare this area with 2021", "compare_years", {"from": 2021, "to": 2026}),
    ("scan the whole city", "analyse", {}), ("investigate this change", "investigate", {}), ("waht changed here", "overview", {}),
])
def test_clear_orders_are_understood_without_the_model(text, tool, more):
    [s] = smalltalk.steps(text, selected=True, view=True, today=NOW)
    assert s["tool"] == tool and s["where"] == "selected" and (tool == "predict" or not s.get("kinds"))
    assert {k: s.get(k) for k in more} == more


@pytest.mark.parametrize("text", ["What changed in Pune?", "why did this change happen", "compare jammu with pune", "make a report and monitor it", "show changes near the airport", "what does radar mean"])
def test_everything_else_goes_to_the_planner(text):
    assert smalltalk.steps(text, selected=True, view=True, today=NOW) is None


def test_orders_need_a_place():
    assert smalltalk.steps("what changed here", selected=False, view=False) is None


def test_words_without_meaning_are_told_apart():
    assert smalltalk.unclear("asdf qwer") and smalltalk.unclear("bla bla")
    assert not smalltalk.unclear("new buildings") and not smalltalk.unclear("why") and not smalltalk.unclear("radar")
