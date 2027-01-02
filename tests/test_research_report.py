"""The five research reports: every number comes from stored records, and the exported documents are checked themselves."""
from __future__ import annotations

import json
import re

import pytest
from test_assistant import AREA, app, ask, jobs, last, seed  # noqa: F401  (fixture)

from terramind import area_report, imagery, research_report as R
from terramind_api import assistant

KINDS = ["area", "temporal", "environment", "urban"]


@pytest.fixture(autouse=True)
def no_archive(monkeypatch):
    """Tests read no satellite picture. The report then has to say so."""
    def none(*a, **k):
        raise imagery.NoPicture("offline")
    monkeypatch.setattr(imagery, "near", none)
    monkeypatch.setattr(imagery, "for_event", none)


def made(kind, **kw):
    d = R.collect(kind, kw.pop("name", "Testville"), kw.pop("geometry", AREA), landcover=[], **kw)
    return d, R.render(d)


@pytest.mark.parametrize("kind", [*KINDS, "event"])
def test_each_report_has_the_chapters_of_a_study(app, kind):  # noqa: F811
    ev = seed()
    d, page = made(kind, **({"event_id": ev["event_id"]} if kind == "event" else {}))
    for chapter in ("Executive summary", "Objectives", "Study area", "Data", "Methodology", "Results", "Discussion", "Limitations", "Conclusions", "References"):
        assert re.search(rf"<h2[^>]*>.*{chapter}", page), f"{kind}: {chapter}"
    assert R.TITLES[kind] in page and "No AI model wrote any part" in page and "<script" not in page
    numbers = [int(n) for n in re.findall(r"<b>Table (\d+)\.</b>", page)]
    assert numbers == list(range(1, len(numbers) + 1)) and numbers
    assert json.loads(R.to_json(d))["kind"] == kind


def test_the_numbers_are_those_of_the_stored_changes(app):  # noqa: F811
    ev = seed()
    d, page = made("area")
    assert d["events_found"] == 1 and ev["event_id"] in page and "3.2 ha" in page


@pytest.mark.parametrize("kind", KINDS)
def test_an_area_without_changes_gets_no_findings(app, kind):  # noqa: F811
    d, page = made(kind)
    assert d["events_found"] == 0 and "Place 1" not in page and "Conclusions" in page
    assert re.search(r"not been analysed|no analysis|nobody|not analysed|0 % of it", page, re.I), "the report must say that nobody looked, not that nothing changed"


def test_a_name_cannot_put_code_into_a_report(app):  # noqa: F811
    seed()
    for kind in KINDS:
        assert "<img src=x" not in made(kind, name="<img src=x onerror=alert(1)>")[1]


def test_an_ai_discussion_with_wrong_numbers_is_not_used(app, monkeypatch):  # noqa: F811
    from terramind import llm

    seed()
    d, _ = made("area")
    claims = [{"text": "The images support 1 change in this area.", "evidence": ["E1"], "kind": "observation"},
              {"text": "It covers 987 ha and was built by a housing company.", "evidence": ["E1"], "kind": "observation"}]
    monkeypatch.setattr(llm, "chat_json", lambda *a, **k: ({"claims": claims}, {"model": "test-model", "provider": None}))
    ai = R.discuss(d)
    page = R.render(d, discussion=ai)
    assert "987" not in page and "housing company" not in page and (ai is None or ai["left_out"] >= 1)

    def off(*a, **k):
        raise llm.ModelOffline("off")
    monkeypatch.setattr(llm, "chat_json", off)
    assert R.discuss(d) is None          # a missing model leaves the report whole


def test_the_pdf_itself(app):  # noqa: F811
    pymupdf = pytest.importorskip("pymupdf")
    seed()
    _, page = made("area")
    pdf = area_report.pdf(page)
    if not pdf:
        pytest.skip("weasyprint is not installed")
    doc = pymupdf.open(stream=pdf, filetype="pdf")
    text = [p.get_text() for p in doc]
    assert len(doc) > 4 and "Study Area Intelligence Report" in text[0] and "Testville" in text[0]
    assert all(f"{i} / {len(doc)}" in t for i, t in enumerate(text[1:], 2)), "every page after the cover has its number"
    assert "Contents" in text[1]


def test_reports_over_the_api(app):  # noqa: F811
    ev = seed()
    body = {"name": "Testville", "geometry": AREA}
    for kind in (*KINDS, "short"):
        assert app.post("/api/actions/report", json=body | {"type": kind}).status_code == 202
    assert app.post("/api/actions/report", json=body | {"type": "guess"}).status_code in (400, 422)
    assert app.post(f"/api/events/{ev['event_id']}/report", json={}).status_code == 202
    assert app.post("/api/events/TM-NOTHERE/report", json={}).status_code == 404
    assert sorted(j["params"]["type"] for j in jobs("area_report")) == sorted([*KINDS, "short", "event"])
    reader = app.member("reader", "viewer")
    assert app.post(f"/api/events/{ev['event_id']}/report", json={}, headers=reader).status_code == 403


@pytest.mark.parametrize("text, kind", [("Make a report", "area"), ("Report on the vegetation", "environment"), ("Write an urban development report", "urban"), ("Report on how it changed over time", "temporal")])
def test_the_words_choose_the_report(text, kind):
    assert assistant._report_kind(text) == kind


# ---------------------------------------------------------------- the assistant knows what is open

def test_the_years_of_the_timeline_hold_until_the_question_names_others(app):  # noqa: F811
    seed()          # first seen in 2023
    steps = [{"tool": "show_changes", "where": "selected"}]
    s = last(ask(app, "Show changes", steps, years=[2023, 2024]))
    assert len(s["events"]) == 1 and "2023 to 2024, as chosen on the timeline" in s["note"]
    assert not last(ask(app, "Show changes", steps, years=[2025, 2026])).get("events")
    assert "timeline" not in (last(ask(app, "Show changes since 2020", steps, years=[2025, 2026])).get("note") or "")
    assert app.post("/api/assistant/messages", json={"text": "Show changes", "years": [1, 2]}).status_code in (400, 422)


def test_questions_of_a_study_need_no_model(app):  # noqa: F811
    ev = seed()
    app.plans["steps"] = [{"tool": "status", "where": "world"}]         # would show that the model was asked
    t = ask(app, "Is this definitely new construction?", app.plans["steps"])
    assert t["messages"][-1]["text"].startswith("No, this cannot be called definite")
    assert last(ask(app, "Is this definitely new construction?", app.plans["steps"], event_id=ev["event_id"]))["tool"] == "event"
    assert last(ask(app, "What changed here?", app.plans["steps"], event_id=ev["event_id"]))["tool"] == "event"
    for q, tool in (("Explain this in simple English.", "overview"), ("What are the main findings?", "overview"), ("Show the most important changes.", "overview"),
                    ("Which changes need human verification?", "show_changes"), ("What is the strongest evidence?", "show_changes")):
        assert last(ask(app, q, app.plans["steps"]))["tool"] == tool, q


def test_ai_status_says_nothing_about_keys(app, monkeypatch):  # noqa: F811
    monkeypatch.setenv("GEOPULSE_AI_PROVIDER", "groq")
    monkeypatch.setenv("GEOPULSE_AI_KEY", "secret-key-value")
    r = app.get("/api/ai/status")
    assert r.status_code == 200 and "secret" not in r.text
