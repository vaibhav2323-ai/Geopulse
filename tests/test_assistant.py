"""The assistant: what it understands, what it may do and what it says. The language model is replaced by a script; its own accuracy is measured in experiments/platform/exp_copilot.py."""
from __future__ import annotations

import time
from datetime import date

import pytest
from fastapi.testclient import TestClient
from test_intelligence import add, box

from terramind import event_store, planner
from terramind_api import assistant

NOW = date(2026, 12, 24)
PW = "a-long-test-password"
AREA = box(9.99, 49.99, 0.03)


def fix(text, *steps, selected=True):
    return planner.check([dict(s) for s in steps], text, selected=selected, today=NOW)


@pytest.mark.parametrize("text, raw, want", [
    ("Show changes in Pune since 2020", {"tool": "show_changes", "where": "named", "place": "Pune", "from": 2001}, {"place": "Pune", "from": 2020, "to": 2026}),
    ("Show changes", {"tool": "show_changes", "where": "named", "place": "Paris", "from": 2019, "kinds": ["water"]}, {"where": "selected", "kinds": []}),           # place, year and kind were made up
    ("Do we know other cases like this?", {"tool": "report", "where": "selected"}, {"tool": "show_changes"}),                                                       # no report was asked for
    ("Is the report ready?", {"tool": "report", "where": "selected"}, {"tool": "status"}),
    ("Which district lost the most trees?", {"tool": "analyse", "where": "selected"}, {"tool": "rank_places", "kinds": ["vegetation"]}),
    ("Watch this every 2 weeks", {"tool": "monitor", "where": "selected", "every_days": 1}, {"every_days": 14}),
    ("changes within 3 km of 32.73, 74.87", {"tool": "show_changes", "where": "world"}, {"where": "point", "point": [74.87, 32.73], "km": 3.0}),
])
def test_what_the_sentence_says_wins_over_the_model(text, raw, want):
    [s] = fix(text, raw)
    assert {k: s.get(k) if s.get(k) is not None else [] if k == "kinds" else None for k in want} == want


def test_a_place_named_for_one_step_holds_for_all():
    a, b = fix("Show changes in Mysuru and then make a report", {"tool": "show_changes", "where": "named", "place": "Mysuru"}, {"tool": "report", "where": "world"})
    assert (a["tool"], b["tool"], b["place"]) == ("show_changes", "report", "Mysuru")
    assert fix("Report about building activity in Patna", {"tool": "report", "where": "world"})[0]["place"] == "Patna"
    assert "place" not in fix("What changed in May 2023", {"tool": "show_changes", "where": "world"})[0]
    assert fix("Show changes in Mysuru", {"tool": "nonsense", "where": "world"}, selected=False)[0]["tool"] == "answer"


# ---------------------------------------------------------------- over the API

@pytest.fixture
def app(tmp_path, monkeypatch):
    monkeypatch.setenv("GEOPULSE_AUTH", "on")
    monkeypatch.setenv("TERRAMIND_DB_PATH", str(tmp_path / "p.sqlite"))
    monkeypatch.setenv("TERRAMIND_DATA_DIR", str(tmp_path / "data"))
    from terramind_api import main

    plans: dict = {"steps": []}
    monkeypatch.setattr(assistant.planner, "plan", lambda *a, **k: {"steps": [dict(s) for s in plans["steps"]], "model": {}})
    with TestClient(main.app, raise_server_exceptions=False) as boss:
        t = boss.post("/api/auth/setup", json={"username": "boss", "password": PW, "code": (tmp_path / "data" / "setup_code.txt").read_text()}).json()["token"]
        boss.headers["Authorization"] = f"Bearer {t}"
        boss.plans = plans

        def member(name, role):
            assert boss.post("/api/admin/users", json={"username": name, "password": PW, "role": role}).status_code in (200, 201)
            boss.cookies.clear()
            k = boss.post("/api/auth/login", json={"username": name, "password": PW}).json()["token"]
            boss.cookies.clear()
            return {"Authorization": f"Bearer {k}"}
        boss.member = member
        boss.cookies.clear()
        yield boss


def ask(c, text, steps, headers=None, **body):
    c.plans["steps"] = steps
    r = c.post("/api/assistant/messages", json={"text": text, "area": {"geometry": AREA}, "area_name": "Testville", **body}, headers=headers)
    assert r.status_code == 202, r.text
    return read(c, r.json()["thread_id"], headers)


def read(c, tid, headers=None):
    for _ in range(100):
        t = c.get(f"/api/assistant/threads/{tid}", headers=headers).json()
        if t["messages"][-1]["status"] != "working":
            return t
        time.sleep(0.05)
    raise AssertionError("no reply")


def last(t, i=0):
    return t["messages"][-1]["doc"]["steps"][i]


def jobs(kind=None):
    return [j for j in event_store.list_jobs(None, limit=50) if not kind or j["kind"] == kind]


def seed():
    from terramind.geo import bbox_to_polygon

    event_store.save_roi("Testville", bbox_to_polygon(9.99, 49.99, 10.02, 50.02))
    return add(event_store, "A", box(10, 50), "2022-01-01", "2023-01-01")


def test_stored_changes_are_shown_with_their_numbers(app):
    ev = seed()
    s = last(ask(app, "Show changes", [{"tool": "show_changes", "where": "selected"}]))
    assert s["status"] == "done" and [e["event_id"] for e in s["events"]] == [ev["event_id"]] and "1 stored change" in s["text"] and "3.2 ha" in s["text"]


def test_an_area_nobody_analysed_starts_an_analysis_and_is_not_called_done(app):
    t = ask(app, "Show building changes since 2020", [{"tool": "show_changes", "where": "selected", "kinds": ["building"], "from": 2020, "to": 2026}])
    s = last(t)
    assert s["status"] == "ask" and not t["busy"] and "has not been analysed" in s["text"] and not jobs("investigation")      # since 1.6 a question about stored changes starts no work unasked
    app.post(f"/api/assistant/threads/{t['thread_id']}/confirm", json={"message_id": t["messages"][-1]["id"], "step": 0, "yes": True})
    t = read(app, t["thread_id"])
    s = last(t)
    assert s["status"] == "running" and t["busy"] and len(jobs("investigation")) == 1
    event_store.update_job(s["job_id"], status="failed", error={"message": "No images."})
    t = read(app, t["thread_id"])
    assert last(t)["status"] == "failed" and "No images." in last(t)["text"] and not t["busy"]


def test_a_regular_check_needs_a_yes_and_only_once(app):
    t = ask(app, "Monitor every week", [{"tool": "monitor", "where": "selected", "every_days": 7}])
    assert last(t)["status"] == "ask" and app.get("/api/monitors").json()["items"] == []
    say = {"message_id": t["messages"][-1]["id"], "step": 0, "yes": True}
    url = f"/api/assistant/threads/{t['thread_id']}/confirm"
    assert app.post(url, json=say).status_code == 202
    s = last(read(app, t["thread_id"]))
    [m] = app.get("/api/monitors").json()["items"]
    assert s["status"] == "done" and m["interval_minutes"] == 7 * 1440 and m["name"] == "Testville"
    assert app.post(url, json=say).status_code == 409 and len(app.get("/api/monitors").json()["items"]) == 1


def test_a_no_starts_nothing(app):
    t = ask(app, "Monitor every week", [{"tool": "monitor", "where": "selected", "every_days": 7}])
    app.post(f"/api/assistant/threads/{t['thread_id']}/confirm", json={"message_id": t["messages"][-1]["id"], "step": 0, "yes": False})
    assert last(read(app, t["thread_id"]))["status"] == "stopped" and app.get("/api/monitors").json()["items"] == []


@pytest.mark.parametrize("step", [{"tool": "monitor", "every_days": 7, "yes": True}, {"tool": "report"}, {"tool": "predict", "years_ahead": 3}, {"tool": "investigate"}, {"tool": "analyse", "yes": True}])
def test_a_viewer_can_read_but_never_start_work(app, step):
    h = app.member("vera", "viewer")
    s = last(ask(app, "do it", [{"where": "selected", **step}], headers=h))
    assert s["status"] == "stopped" and "cannot start work in this project" in s["text"] and not jobs()
    s = last(ask(app, "Show changes", [{"tool": "show_changes", "where": "selected"}], headers=h))
    assert "cannot start an analysis" in s["text"] and not jobs()


def test_plain_requests_do_not_wait_for_the_language_model(app, monkeypatch):
    def never(*a, **k):
        raise AssertionError("the language model was asked")
    monkeypatch.setattr(assistant.planner, "plan", never)
    add(event_store, "A", box(10, 50), "2022-01-01", "2023-01-01")
    for text, tool in (("Show building changes since 2020", "show_changes"), ("How many changes are in this area?", "count"), ("Which changes have the highest confidence?", "answer")):
        r = app.post("/api/assistant/messages", json={"text": text, "area": {"geometry": AREA}, "area_name": "Testville"}).json()
        s = last(read(app, r["thread_id"]))
        assert s["tool"] == tool and s["status"] in ("done", "ask"), s
    assert s["events"] and "sites in the selected area" in s["text"]


def test_conversations_are_private(app):
    t = ask(app, "What is running?", [{"tool": "status", "where": "world"}])
    h, url = app.member("anna", "analyst"), f"/api/assistant/threads/{t['thread_id']}"
    assert app.get("/api/assistant/threads", headers=h).json() == []
    assert app.get(url, headers=h).status_code == app.delete(url, headers=h).status_code == 404
    assert app.post(url + "/confirm", headers=h, json={"message_id": 1, "step": 0, "yes": True}).status_code == 404
    assert app.post("/api/assistant/messages", headers=h, json={"text": "hello", "thread_id": t["thread_id"]}).status_code == 404
    assert app.delete(url).status_code == 200 and app.get(url).status_code == 404


def test_a_broken_tool_is_reported_as_failed(app, monkeypatch):
    def broken(*a):
        raise RuntimeError("secret path /srv/x")
    monkeypatch.setattr(assistant.Work, "do_status", broken)
    s = last(ask(app, "What is running?", [{"tool": "status", "where": "world"}]))
    assert s["status"] == "failed" and "secret" not in s["text"]


def test_too_large_areas_are_refused_and_unknown_places_named(app):
    s = last(ask(app, "Analyse Brazil", [{"tool": "analyse", "where": "named", "place": "Brazil"}]))
    assert "km²" in s["text"] and not jobs()
    s = last(ask(app, "Show Xqzzyville", [{"tool": "show_changes", "where": "named", "place": "Xqzzyville"}]))
    assert s["status"] == "stopped" and "Xqzzyville" in s["text"]


def test_area_report_is_built_from_stored_changes(app, monkeypatch):
    from terramind import area_report, imagery

    ev = seed()
    monkeypatch.setattr(imagery, "near", lambda *a, **k: (_ for _ in ()).throw(imagery.NoPicture("offline")))
    monkeypatch.setattr(imagery, "for_event", lambda *a, **k: (_ for _ in ()).throw(imagery.NoPicture("offline")))
    s = last(ask(app, "Make a report", [{"tool": "report", "where": "selected"}]))
    assert s["status"] == "running" and jobs("area_report")
    d = area_report.collect("Testville", AREA)
    html = area_report.render(d)
    assert ev["event_id"] in html and "Testville" in html and "<script" not in html
    assert "<script" not in area_report.render(area_report.collect("<script>x</script>", AREA))


def test_a_method_that_could_not_run_does_not_count_as_nothing_found(app):
    """Seen live in Jammu: 20 m cells had switched the building detector off, and the reply said that no building change was found."""
    from terramind import intelligence, tiling

    big = box(9.9, 49.9, 0.2)
    for summary, detectors in (({}, []), ({"detectors_run": ["cnn"]}, ["cnn"]), ({"detectors_run": []}, [])):
        event_store.save_run("RUN-1", None, {"roi_name": "Big", "geometry": big, "detectors": ["cnn"]}, [{"acquired_at": "2020-06-01"}, {"acquired_at": "2026-06-01"}], summary)
        assert intelligence.coverage(big)["detectors"] == detectors
    assert "has not been analysed for this" in last(ask(app, "Show buildings", [{"tool": "show_changes", "where": "selected", "kinds": ["building"]}]))["text"]
    j = app.post("/api/actions/changes", json={"name": "Big", "geometry": big, "start": "2020-01-01", "kinds": ["building"]}).json()
    assert tiling.width_km(big) > 14 and j["kind"] == "large_area" and event_store.get_job(j["job_id"])["params"]["tile_km"] == tiling.SCAN_TILE_KM == 7
    a = app.post("/api/large-areas", json={"name": "Big", "geometry": big, "tile_km": 20, "analysis": {"start": "2020-01-01", "end": "2024-01-01", "index": "ndvi", "detectors": ["cnn"]}}).json()
    assert 20_000 / event_store.get_job(a["job_id"])["params"]["analysis"]["max_grid_dimension"] < 15


def test_one_person_cannot_take_all_of_the_language_model(app, monkeypatch):
    monkeypatch.setattr(assistant, "_start", lambda *a: None)       # the requests stay open
    codes = [app.post("/api/assistant/messages", json={"text": "What is running?"}).status_code for _ in range(assistant.MAX_OPEN + 1)]
    assert codes == [202] * assistant.MAX_OPEN + [429]
    h = app.member("nina", "viewer")
    assert app.post("/api/assistant/messages", json={"text": "What is running?"}, headers=h).status_code == 202


def no_model(app, monkeypatch, exc=AssertionError("the language model was asked")):
    def plan(*a, **k):
        raise exc
    monkeypatch.setattr(assistant.planner, "plan", plan)


def say(app, text, **body):
    r = app.post("/api/assistant/messages", json={"text": text, **body}).json()
    return read(app, r["thread_id"])


HERE = {"area": {"geometry": AREA}, "area_name": "Testville"}


def test_small_talk_is_answered_as_small_talk_and_a_yes_goes_on(app, monkeypatch):
    seed()
    no_model(app, monkeypatch)
    t = say(app, "how are ur", **HERE)
    m = t["messages"][-1]
    assert m["status"] == "done" and not m["doc"]["steps"] and m["text"].startswith("I am fine") and "Testville" in m["text"]
    s = last(say(app, "yes", thread_id=t["thread_id"], **HERE))
    assert s["tool"] == "overview" and s["overview"]["counts"]["changes"] == 1
    assert "did not understand" in say(app, "qwrt zzxx", **HERE)["messages"][-1]["text"]


def test_a_general_question_gets_the_plain_answer_about_the_place_on_the_map(app, monkeypatch):
    """No place is named and nothing is chosen: the part on the map is meant, not some other town in the database."""
    ev = seed()
    add(event_store, "FAR", box(20, 40), "2022-01-01", "2023-01-01")
    no_model(app, monkeypatch)
    s = last(say(app, "give me insights", view=[9.98, 49.98, 10.03, 50.03]))
    assert [p["event_id"] for p in s["overview"]["look_first"]] == [ev["event_id"]]
    assert ev["event_id"] not in " ".join([s["text"], s["overview"]["headline"], *s["overview"]["said"]])
    s = last(say(app, "How many changes are there?", view=[9.98, 49.98, 10.03, 50.03]))
    assert "1 " in s["text"] and "2 " not in s["text"].split(".")[0]


def test_without_the_model_the_stored_answer_is_given_and_said_so(app, monkeypatch):
    seed()
    no_model(app, monkeypatch, assistant.llm.ModelOffline("The local AI model did not answer in time."))
    m = say(app, "kindly explain the situation to a buyer of land", **HERE)["messages"][-1]
    assert m["status"] == "done" and "AI is not answering" in m["text"] and m["doc"]["steps"][0]["overview"]["headline"]
    m = say(app, "kindly explain the situation to a buyer of land")["messages"][-1]
    assert m["status"] == "failed" and "What changed here?" in m["text"]


def test_a_place_in_small_letters_beside_the_map_is_meant(app):
    w = assistant.Work({"username": "x", "role": "admin"}, {}, "why is land being cleared near jammu cantonment")
    view = w._area("the map", assistant.bbox_to_polygon(74.75, 32.64, 74.98, 32.83), view=True)
    assert w._near(view)["name"] == "Jammu Cantonment"
    w.text = "why is land being cleared in pune"        # far away from the map: the name decides, not the map
    assert w._near(view) is None


def test_the_name_of_a_place_alone_asks_what_changed_there(app, monkeypatch):
    no_model(app, monkeypatch)
    s = last(say(app, "latur"))
    assert s["tool"] == "overview" and "Nobody has scanned Latur yet" in s["text"]
