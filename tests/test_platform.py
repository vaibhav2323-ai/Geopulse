"""GeoPulse 1.0 platform tests: migrations, sign-in, roles, job queue, monitoring, tiles, places, evidence check, retrieval.
Offline: rasters are synthetic and only exercise the program logic; no accuracy is measured here."""
from __future__ import annotations

from datetime import date
import os
import sqlite3
import threading

import pytest
from fastapi.testclient import TestClient

from synthetic import local_loader, local_same_day, make_scene, roi_geometry

PW = "correct-horse-7"


@pytest.fixture
def secured(tmp_path, monkeypatch):
    monkeypatch.setenv("GEOPULSE_AUTH", "on")
    monkeypatch.setenv("TERRAMIND_DB_PATH", str(tmp_path / "p.sqlite"))
    monkeypatch.setenv("TERRAMIND_DATA_DIR", str(tmp_path / "data"))
    from terramind_api import main

    with TestClient(main.app, raise_server_exceptions=False) as c:
        c.data = tmp_path / "data"
        yield c


def _setup(c, name="boss"):
    r = c.post("/api/auth/setup", json={"username": name, "password": PW, "code": (c.data / "setup_code.txt").read_text()})
    assert r.status_code == 200, r.text
    return r.json()["token"]


# ---------------------------------------------------------------- database

@pytest.mark.skipif(os.environ.get("GEOPULSE_TEST_BACKEND") == "postgres", reason="version 0.6 only existed on SQLite")
def test_v2_database_is_migrated_and_keeps_its_events(tmp_path, monkeypatch):
    from terramind import event_store, migrations
    from terramind.event_engine import new_event

    monkeypatch.setattr(event_store, "DB_PATH", tmp_path / "old.sqlite")
    with monkeypatch.context() as m:
        m.setattr(migrations, "MIGRATIONS", [])
        event_store.init_db()  # exactly the v0.6.0 schema
        det = {"detection_id": "D1", "index": "ndvi", "direction": "decrease", "change_category": "vegetation_loss_signal", "geometry": roi_geometry(), "area_ha": 1.0, "n_pixels": 9,
               "mean_delta": -0.3, "evidence_score": 0.5, "before": {"item_id": "a", "date": "2024-01-01"}, "after": {"item_id": "b", "date": "2024-02-01"}}
        ev = new_event(det, None, "old", {"run_id": "R"})
        event_store.upsert_change_event(ev)
    with sqlite3.connect(tmp_path / "old.sqlite") as c:
        assert c.execute("SELECT value FROM tm_meta WHERE key='db_schema_version'").fetchone()[0] == "2"
    event_store.init_db()
    event_store.init_db()  # running it again changes nothing
    with event_store._connect() as c:
        assert migrations.current_version(c) == migrations.LATEST
    copy = event_store.DB_PATH.with_name(event_store.DB_PATH.name + f".before_v{migrations.LATEST}")
    assert copy.exists()  # a filled database is copied before its schema changes
    assert [e["event_id"] for e in event_store.list_change_events(bbox=ev["bbox"])] == [ev["event_id"]]
    assert event_store.list_change_events(bbox=(0, 0, 1, 1)) == []
    ev["bbox"] = [0.2, 0.2, 0.3, 0.3]
    event_store.upsert_change_event(ev)
    assert len(event_store.list_change_events(bbox=(0, 0, 1, 1))) == 1


def test_each_job_is_claimed_once_by_parallel_workers(temp_db):
    for i in range(40):
        temp_db.create_job(f"J{i}", "x", {})
    got, lock = [], threading.Lock()

    def work(n):
        while j := temp_db.claim_job(f"w{n}"):
            with lock:
                got.append(j["job_id"])
    ts = [threading.Thread(target=work, args=(i,)) for i in range(4)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert len(got) == 40 and len(set(got)) == 40


def test_job_of_a_dead_worker_is_retried_twice_then_given_up(temp_db):
    temp_db.create_job("J", "x", {})
    for expected in ("queued", "queued", "interrupted"):
        assert temp_db.claim_job("w")["status"] == "running"
        with temp_db._connect() as c:
            c.execute("UPDATE tm_jobs SET heartbeat_at='2020-01-01T00:00:00+00:00'")
        temp_db.recover_stale_jobs()
        assert temp_db.get_job("J")["status"] == expected


# ---------------------------------------------------------------- accounts

def test_everything_needs_sign_in_except_the_open_routes(secured):
    assert secured.get("/api/health").json().get("database") is None
    assert secured.get("/api/auth/state").json()["setup_needed"] is True
    for path in ("/api/events", "/api/meta", "/api/rois", "/api/system/status", "/api/investigations/INV-1/layers/x.png", "/api/openapi.json"):
        r = secured.get(path)
        assert r.status_code == 401 and r.json()["error"]["code"] == "sign_in_required", path


def test_setup_needs_the_code_and_works_once(secured):
    bad = secured.post("/api/auth/setup", json={"username": "eve", "password": PW, "code": "00000000"})
    assert bad.status_code == 403
    _setup(secured)
    assert not (secured.data / "setup_code.txt").exists()
    assert secured.post("/api/auth/setup", json={"username": "eve", "password": PW, "code": "x"}).status_code == 409
    assert secured.get("/api/events").status_code == 200  # cookie


def test_roles_cross_site_and_logout(secured):
    _setup(secured)
    for u, role in (("vera", "viewer"), ("anna", "analyst")):
        assert secured.post("/api/admin/users", json={"username": u, "password": PW, "role": role}).status_code == 201
    assert secured.post("/api/rois", json={"name": "a", "bbox": [73, 18, 73.1, 18.1]}, headers={"origin": "https://evil.example"}).status_code == 403
    from terramind_api import main

    v, a = (TestClient(main.app, raise_server_exceptions=False) for _ in range(2))
    tok = v.post("/api/auth/login", json={"username": "vera", "password": PW}).json()["token"]
    a.post("/api/auth/login", json={"username": "ANNA", "password": PW})
    body = {"name": "area", "bbox": [73, 18, 73.1, 18.1]}
    assert v.get("/api/events").status_code == 200 and v.post("/api/rois", json=body).status_code == 403
    assert a.post("/api/rois", json=body).status_code == 201 and a.get("/api/admin/users").status_code == 403
    v.post("/api/auth/logout")
    assert v.get("/api/events", headers={"authorization": f"Bearer {tok}"}).status_code == 401
    boss = next(u for u in secured.get("/api/admin/users").json() if u["username"] == "boss")
    assert "password_hash" not in boss
    assert secured.patch(f"/api/admin/users/{boss['user_id']}", json={"role": "viewer"}).status_code == 400  # last admin


def test_account_locks_after_repeated_wrong_passwords(secured):
    _setup(secured)
    for _ in range(6):
        assert secured.post("/api/auth/login", json={"username": "boss", "password": "wrong-password"}).status_code == 401
    r = secured.post("/api/auth/login", json={"username": "boss", "password": PW})
    assert r.status_code == 401 and "locked" in r.json()["error"]["message"]


# ---------------------------------------------------------------- monitoring

class _Catalog:
    pass


def _monitor_world(tmp_path, monkeypatch, scenes):
    """A monitor whose archive is the given list of synthetic scenes; the detection code is the real one."""
    from terramind import monitoring, stac_service
    from terramind_api import handlers
    from terramind_api.jobs import RUNNER

    monkeypatch.setenv("TERRAMIND_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setattr(RUNNER, "item_loader", local_loader)
    monkeypatch.setattr(RUNNER, "same_day_loader", local_same_day)
    monkeypatch.setattr(RUNNER, "optical_catalog", _Catalog(), raising=False)
    monkeypatch.setattr(stac_service, "search_observations", lambda cat, g, s, e, **k: {"observations": [o for o in scenes if s.isoformat() <= o.date <= e.isoformat()], "catalogue_count": len(scenes)})
    real = monitoring.run_check
    monkeypatch.setattr(monitoring, "run_check", lambda *a, **k: real(*a, **k, today=date(2025, 6, 1)))
    return monitoring, lambda job: handlers.monitor(RUNNER, job["job_id"], job["params"], lambda m, f: None)


def test_due_monitor_runs_detection_updates_events_and_notifies(temp_db, tmp_path, monkeypatch):
    s1 = make_scene(tmp_path, "S1", "2025-01-10T05:30:00", [])
    s2 = make_scene(tmp_path, "S2", "2025-02-12T05:30:00", [(60, 100, 60, 100)])
    s3 = make_scene(tmp_path, "S3", "2025-05-15T05:30:00", [(60, 120, 60, 120)])
    scenes = [s1, s2]
    monitoring, run = _monitor_world(tmp_path, monkeypatch, scenes)
    m = monitoring.create("Field", roi_geometry(), 60, {"sensor": "sentinel-2-l2a"}, user="anna")
    ids = monitoring.tick()
    assert len(ids) == 1 and monitoring.tick() == []  # not due again
    run(temp_db.claim_job("w"))
    r1 = monitoring.runs(m["monitor_id"])[0]
    assert r1["status"] == "succeeded" and r1["trigger"] == "schedule" and r1["events_created"] >= 1 and r1["log"]
    n = temp_db.count_change_events()
    # nothing new: no analysis, no notification
    monitoring.enqueue(monitoring.get(m["monitor_id"]), "manual")
    run(temp_db.claim_job("w"))
    r2 = next(r for r in monitoring.runs(m["monitor_id"]) if r["run_id"] != r1["run_id"])
    assert r2["new_observations"] == 0 and r2["investigation_id"] is None and temp_db.count_change_events() == n
    # a new image arrives and extends the same event
    scenes.append(s3)
    monitoring.update(m["monitor_id"], next_run_at="2020-01-01T00:00:00+00:00")
    assert len(monitoring.tick()) == 1
    while job := temp_db.claim_job("w", ["monitor"]):
        run(job)
    r3 = next(r for r in monitoring.runs(m["monitor_id"]) if r["run_id"] not in (r1["run_id"], r2["run_id"]))
    assert r3["new_observations"] == 1 and r3["events_updated"] >= 1
    assert monitoring.notifications("anna")["unread"] == 2 and monitoring.notifications("someone")["unread"] == 0


def test_failing_monitor_is_logged_and_paused(temp_db, tmp_path, monkeypatch):
    monitoring, run = _monitor_world(tmp_path, monkeypatch, [])
    from terramind import stac_service

    def broken(*a, **k):
        raise ConnectionError("archive down")
    monkeypatch.setattr(stac_service, "search_observations", broken)
    m = monitoring.create("Field", roi_geometry(), 60)
    for _ in range(monitoring.MAX_FAILURES):
        monitoring.enqueue(m, "manual")
        with pytest.raises(ConnectionError):
            run(temp_db.claim_job("w"))
    m = monitoring.get(m["monitor_id"])
    assert m["enabled"] is False and m["last_status"] == "failed"
    assert "archive down" in monitoring.runs(m["monitor_id"])[0]["error"]["detail"]


def test_webhook_cannot_reach_internal_addresses():
    from terramind.monitoring import _safe_webhook

    assert not any(_safe_webhook(u) for u in ("http://example.com/x", "https://127.0.0.1/x", "https://169.254.169.254/latest", "https://localhost/"))


# ---------------------------------------------------------------- places and tiles

def test_place_search_worldwide_and_coordinates():
    from terramind import gazetteer as g

    assert g.search("Nairobi")["items"][0]["country"] == "Kenya"
    assert g.search("Paris, Texas")["items"][0]["admin"] == "Texas"
    p = g.search("33.9S 151.2E")["items"][0]
    assert (p["lat"], p["lon"]) == (-33.9, 151.2)
    assert g.search("zzqqxx")["items"] == []
    assert g.find_in_text("What changed near Navi Mumbai in 2024?")["name"] == "Navi Mumbai"


def test_tiles_cover_the_area_without_overlap_and_skip_sea():
    from shapely.geometry import shape
    from shapely.ops import unary_union
    from terramind.geo import bbox_to_polygon
    from terramind.tiling import plan_tiles

    for box in ((72.5, 18.5, 73.5, 19.5), (10, 59, 12, 60), (-61, -4, -60, -3)):
        g = bbox_to_polygon(*box)
        p = plan_tiles(g, 25, skip_sea=False)
        polys = [shape(t["geometry"]) for t in p["tiles"]]
        assert unary_union(polys).area == pytest.approx(shape(g).area, rel=1e-6) == pytest.approx(sum(x.area for x in polys), rel=1e-6)
        assert max(t["area_km2"] for t in p["tiles"]) < 700
    assert plan_tiles(bbox_to_polygon(-140, 0, -139, 1), 25)["tiles"] == []
    with pytest.raises(ValueError):
        plan_tiles(bbox_to_polygon(-20, -30, 50, 30), 10)


# ---------------------------------------------------------------- evidence check

def _ev():
    from terramind.grounding import Evidence, number

    return number([Evidence("observation", "NDVI fell from 0.41 on 2025-01-03 to 0.18 on 2025-02-27 over 4.25 ha.", "x", "2025-02-27"),
                   Evidence("prediction", "Forecast for 2025-08-27: NDVI 0.22, range 0.10 to 0.35.", "x"), Evidence("observation", "Radar changed by -2.4 dB.", "x")])


@pytest.mark.parametrize("claim,group", [
    ({"text": "Greenness fell from 0.41 to 0.18 between 3 January 2025 and 27 February 2025.", "evidence": ["E1"]}, "observations"),
    ({"text": "About 4.3 ha changed.", "evidence": ["E1"]}, "observations"),
    ({"text": "About 7 ha changed.", "evidence": ["E1"]}, "rejected"),
    ({"text": "The change happened in March 2025.", "evidence": ["E1"]}, "rejected"),
    ({"text": "The vegetation decreased.", "evidence": ["E9"]}, "rejected"),
    ({"text": "The vegetation decreased.", "evidence": []}, "rejected"),
    ({"text": "A developer cleared the land because of a new project.", "evidence": ["E1"]}, "interpretations"),
    ({"text": "Greenness will be 0.22 on 27 August 2025.", "evidence": ["E2"], "kind": "observation"}, "predictions"),
    ({"text": "Radar changed by 2.4 dB.", "evidence": ["E1"]}, "observations"),  # citation is completed with E3
])
def test_claims_are_sorted_by_what_the_evidence_supports(claim, group):
    from terramind.grounding import check_claims

    r = check_claims([claim], _ev())
    assert len(r[group]) == 1, r


def test_unhedged_interpretation_is_marked_as_unconfirmed():
    from terramind.grounding import check_claims

    r = check_claims([{"text": "Construction began here.", "evidence": ["E1"], "kind": "observation"}], _ev())
    assert r["interpretations"][0]["text"].startswith("Possible explanation, not confirmed")


# ---------------------------------------------------------------- retrieval

def test_question_understanding(temp_db):
    from terramind.rag import parse_time, understand

    assert parse_time("since 2021") == ("2021-01-01", None)
    assert parse_time("between March 2022 and June 2023") == ("2022-03-01", "2023-06-30")
    assert parse_time("before 2020") == (None, "2020-01-01")
    assert parse_time("on 2024-02-29") == ("2024-02-29", "2024-02-29")
    u = understand("What changed near Nairobi in 2024?")
    assert u["place"].startswith("Nairobi") and u["start"] == "2024-01-01"


def test_retrieval_filters_place_and_time_and_tolerates_missing_model(temp_db):
    from terramind import rag

    rag.put("document", "a", "Road plan Nairobi", "A new road is planned near Nairobi in 2024.", "s", bbox=[36.7, -1.4, 37.0, -1.1], start="2024-01-01", end="2024-12-31")
    rag.put("document", "b", "Road plan Oslo", "A new road is planned near Oslo in 2024.", "s", bbox=[10.6, 59.8, 10.9, 60.0], start="2024-01-01", end="2024-12-31")
    r = rag.retrieve("Which road is planned near Nairobi in 2024?")
    assert [d["title"] for d in r["items"]] == ["Road plan Nairobi"] and "keyword search only" in r["vector_search"]
    assert rag.retrieve("Which road is planned near Nairobi in 2021?")["items"] == []
    assert rag.put("document", "a", "Road plan Nairobi", "A new road is planned near Nairobi in 2024.", "s") is False


def test_ai_routes_say_offline_instead_of_inventing(secured):
    _setup(secured)
    from terramind import rag

    rag.put("document", "a", "Road plan", "A new road is planned.", "s")
    r = secured.post("/api/ask", json={"question": "Which road is planned?"})
    assert r.status_code == 503 and r.json()["error"]["code"] == "ai_offline"


def test_a_question_is_answered_in_the_background_and_belongs_to_the_person(secured, monkeypatch):
    import time

    _setup(secured)
    from terramind import llm, rag

    r = secured.post("/api/ask/start", json={"question": "How many changes are there?"})
    assert r.status_code == 202 and r.json()["status"] == "succeeded" and r.json()["doc"]["route"] == "database"
    assert secured.post("/api/ask/start", json={"question": "Which road is planned?"}).status_code == 503       # the model is off, and the history says so
    rag.put("document", "a", "Road plan", "A new road is planned in 2026.", "s")
    monkeypatch.setattr(llm, "status", lambda: {"language": {"ready": True}, "embedding": {"ready": False}})
    seen = []

    def write(system, user, schema, on_part=None, **k):
        seen.append(1)
        on_part({"claims": [{"text": "A road is planned in 2026.", "kind": "observation", "evidence": ["E1"]}]})
        return {"claims": [{"text": "A road is planned in 2026.", "kind": "observation", "evidence": ["E1"]}], "answered": True}, {"model": "m", "seconds": 1}
    monkeypatch.setattr(rag.llm, "chat_json", write)
    q = secured.post("/api/ask/start", json={"question": "Which road is planned?"}).json()
    for _ in range(100):
        got = secured.get(f"/api/ask/{q['report_id']}").json()
        if got["status"] not in ("queued", "running"):
            break
        time.sleep(0.05)
    assert got["status"] == "succeeded" and got["doc"]["observations"][0]["text"].startswith("A road is planned") and seen, got
    assert [x["status"] for x in secured.get("/api/ask/history").json()["items"]].count("succeeded") == 2
    assert all(x["kind"] != "ask" for x in secured.get("/api/agent/investigations").json()) and secured.get(f"/api/agent/investigations/{q['report_id']}").status_code == 404
    assert "road" not in secured.get("/api/jobs").text.lower(), "other members see that a question runs, not its words"
    assert secured.post(f"/api/ask/{q['report_id']}/cancel").status_code == 409
    assert secured.delete(f"/api/ask/{q['report_id']}").status_code == 200 and secured.get(f"/api/ask/{q['report_id']}").status_code == 404


def test_agent_fills_the_gaps_of_the_evidence_and_stays_inside_its_area(temp_db, monkeypatch):
    """The language model is replaced by a script: the test covers the steps and the guard rails."""
    from terramind import investigator as I
    from terramind.event_engine import new_event

    det = {"detection_id": "D1", "index": "ndvi", "direction": "decrease", "change_category": "vegetation_loss_signal", "geometry": roi_geometry(), "area_ha": 1.0, "n_pixels": 9, "mean_delta": -0.3,
           "threshold": 0.2, "evidence_score": 0.5, "before": {"item_id": "a", "date": "2024-01-01"}, "after": {"item_id": "b", "date": "2024-02-01"}}
    ev = new_event(det, None, "f", {"run_id": "R"}) | {"persistence": {"kind": "lasting", "text": "The difference is still there."}}
    temp_db.upsert_change_event(ev)
    asked, seen = [], []

    def fake(system, user, schema, **k):
        asked.append(user)
        return {"claims": [{"part": "finding", "text": "A vegetation change was seen on 2024-02-01.", "evidence": ["E2"]}, {"part": "finding", "text": "It covers 999 ha.", "evidence": ["E2"]},
                           {"part": "explanation", "text": "The trees may have been cleared.", "evidence": ["E2"]}]}, {}
    monkeypatch.setattr(I.llm, "chat_json", fake)
    work = I.Investigation("What happened?", roi_geometry(), landcover=lambda g: [{"year": 2023, "classes": {"trees": 90.0}}, {"year": 2024, "classes": {"built-up": 80.0}}], partial=seen.append)
    work.run_action({"action": "event_history", "event_id": "EVT-NOPE"}, "test")
    assert work.steps[-1]["status"] == "failed" and not work.items
    work.steps.clear()
    r = work.run()
    assert [(s["action"], s["status"]) for s in r["steps"]] == [("list_events", "ok"), ("event_history", "ok"), ("landcover_history", "ok"), ("related_events", "ok")] and all(s["reason"] for s in r["steps"])
    assert len(asked) == 1, "the language model writes once and chooses nothing"
    said = [x["text"] for x in r["observations"]]
    source = {e["id"]: e for e in r["evidence"]}
    first, second = (source[r["observations"][i]["evidence"][0]]["text"] for i in (0, 1))
    assert ev["event_id"] in first and ev["event_id"] not in said[0] and "ha" in said[0] and r["observations"][0]["counted"] and "'lasting'" in said[1] and second in asked[0], "what is certain is stated first and the model is told"
    assert len(r["rejected"]) == 1 and "999" in r["rejected"][0]["text"] and r["interpretations"][0]["section"] == "explanation"
    assert r["uncertainty"] == "high" and {s["status"] for s in r["stages"]} == {"done"}
    assert seen[0]["partial"] and seen[0]["overview"]["counts"]["changes"], "the plain answer stands before the first step"
    assert seen[1]["partial"] and seen[1]["observations"] and seen[0]["stages"][-1]["status"] == "waiting", "facts can be read before the model has written anything"


def test_agent_starts_with_events_that_fit_the_question():
    from terramind import investigator as I

    ev = lambda i, cat, ha, dates=1, dets=1: {"event_id": i, "change_category": cat, "affected_area_ha": ha, "confidence": {"supporting_observation_dates": dates, "detectors": ["x"] * dets}}
    evs = [ev("BIG", "vegetation_loss_signal", 90), ev("B1", "new_construction_signal", 1), ev("B2", "new_construction_signal", 0.5, dates=3), ev("R", "radar_backscatter_increase_signal", 50)]
    assert [e["event_id"] for e in I.Investigation("Where are new buildings?", None)._rank(evs)] == ["B2", "B1", "BIG", "R"]
    assert [e["event_id"] for e in I.Investigation("What is the largest change?", None)._rank(evs)] == ["BIG", "R", "B1", "B2"]


def test_counts_need_the_same_unit_and_citations_are_completed_from_several_items():
    from terramind.grounding import Evidence, check_claims, number, unsupported_facts

    assert unsupported_facts("It grew for 6 years.", "Mean change +6.01 dB.") == ["6 years"]
    assert unsupported_facts("It was seen on 10 dates.", "Supported by 12 detections on 10 dates.") == []
    items = number([Evidence("observation", "First seen on 2020-01-30.", "a", "2020-01-30"), Evidence("observation", "Radar echo rose 4.50 dB.", "b", "2023-01-25"), Evidence("observation", "NDVI fell to 0.11.", "c", "2026-12-19")])
    c = check_claims([{"text": "It began by 2020-01-30, radar rose 4.5 dB in 2023 and NDVI was 0.11 in 2026.", "kind": "observation", "evidence": ["E1"]},
                      {"text": "It began in 2020 and lost 77 trees.", "kind": "observation", "evidence": ["E1"]}], items)
    assert sorted(c["observations"][0]["evidence"]) == ["E1", "E2", "E3"]
    assert "77" in c["rejected"][0]["reason"]


def test_words_that_contradict_their_numbers_and_own_judgements_are_removed():
    from terramind.grounding import Evidence, check_claims, contradiction, number

    assert contradiction("NDVI dropped from 0.18 to 0.32.") and contradiction("Built-up area increased from 0.02 in 2018 to -0.08 in 2026.")
    assert contradiction("New construction increased from 0.8 ha in 2021 to 2.1 ha in 2020.") and contradiction("NDVI decreasing from 0.09 to 0.09")
    assert not contradiction("Greenness dropped from 0.44 in 2023 to 0.05 by 2026.")
    assert not contradiction("Vegetation decreased from 2021 to 2026.") and not contradiction("It fell from 2026-12-09 to 2026-12-19.")
    items = number([Evidence("observation", "Level 0.18 on 2026-12-04 at first and 0.32 at last. 2 detections.", "a", "2026-12-24")])
    c = check_claims([{"text": "NDVI dropped from 0.18 to 0.32.", "kind": "observation", "evidence": ["E1"]}, {"text": "The evidence is strong with 2 detections.", "kind": "observation", "evidence": ["E1"]},
                      {"text": "Greenness rose from 0.18 to 0.32.", "kind": "observation", "evidence": ["E1"]}], items)
    assert len(c["rejected"]) == 2 and len(c["observations"]) == 1


def test_a_text_that_hit_its_length_limit_has_no_broken_end():
    from terramind.grounding import MAX_TEXT, whole_sentences

    first = "The area changed in 2020. "
    assert whole_sentences((first + "Another source agrees with " + "x" * 400)[:MAX_TEXT]) == first.strip()
    assert whole_sentences(("One change was seen, and another " + "x" * 400)[:MAX_TEXT]) == "One change was seen."
    many = "Gain was seen at " + ", ".join(f"40.{i}000° N, 73.{i}000° W (1.{i} ha)" for i in range(100, 200))
    cut = whole_sentences(many[:MAX_TEXT])
    assert cut.endswith(" ha).") and cut[:-1] in many   # no half coordinates
    assert whole_sentences("NDVI fell to 0.12") == "NDVI fell to 0.12."


def test_a_statement_that_names_the_wrong_source_is_removed():
    from terramind.grounding import Evidence, check_claims, number

    items = number([Evidence("observation", "Radar backscatter increase (Sentinel-1), 7.24 ha, first seen on 2024-02-06.", "a", "2024-02-06"),
                    Evidence("observation", "New-construction signal (neural network), 2.63 ha, first seen on 2023-01-17.", "b", "2023-01-17")])
    c = check_claims([{"text": "A new-construction signal was seen on 2024-02-06 on 7.24 ha.", "kind": "observation", "evidence": ["E1"]},
                      {"text": "The neural network saw new buildings on 2.63 ha by 2023-01-17.", "kind": "observation", "evidence": ["E2"]}], items)
    assert len(c["rejected"]) == 1 and "neural network" in c["rejected"][0]["reason"] and len(c["observations"]) == 1


def test_an_answer_that_hit_the_token_limit_keeps_its_finished_statements():
    from terramind.llm import _complete_part

    assert _complete_part('{"claims": [{"text": "a", "evidence": ["E1"]}, {"text": "b", "evid') == {"claims": [{"text": "a", "evidence": ["E1"]}]}
    assert _complete_part('{"claims": [{"text": "a') is None


def test_a_sentence_about_one_event_cannot_use_the_numbers_of_another():
    from terramind.grounding import Evidence, check_claims, number

    items = number([Evidence("observation", "Event TM-AAAA: new-construction signal, 1.90 ha.", "a", None, {"event_id": "TM-AAAA"}), Evidence("observation", "The radar echo became stronger by 6.03 dB.", "b", None, {"event_id": "TM-BBBB"}),
                    Evidence("observation", "The radar echo became stronger by 4.10 dB.", "c", None, {"event_id": "TM-AAAA"})])
    c = check_claims([{"text": "Event TM-AAAA covers 1.90 ha and its radar echo rose by 6.03 dB.", "kind": "observation", "evidence": ["E1", "E2"]},
                      {"text": "Event TM-AAAA covers 1.90 ha and its radar echo rose by 4.10 dB.", "kind": "observation", "evidence": ["E1"]},
                      {"text": "Event TM-AAAA has a radar signal.", "kind": "observation", "evidence": ["E1"]}], items)
    assert len(c["rejected"]) == 1 and [x["evidence"] for x in c["observations"]] == [["E1", "E3"], ["E1", "E3"]]


def test_agent_collects_what_the_question_needs_and_stops_when_nothing_fits(temp_db, monkeypatch):
    from terramind import investigator as I
    from terramind.event_engine import new_event

    def det(i, cat, day):
        return {"detection_id": i, "index": "ndvi", "direction": "decrease", "change_category": cat, "geometry": roi_geometry(), "area_ha": 1.0, "n_pixels": 9, "mean_delta": -0.3, "threshold": 0.2, "evidence_score": 0.5,
                "before": {"item_id": "a", "date": "2021-01-01"}, "after": {"item_id": "b", "date": day}}
    temp_db.upsert_change_event(new_event(det("D1", "vegetation_loss_signal", "2022-02-01"), None, "f", {"run_id": "R"}))
    calls = []

    def fake(system, user, schema, **k):
        calls.append(1)
        return {"claims": [{"part": "finding", "text": "The most vegetation loss was in 2022.", "evidence": ["E3"]}]}, {}
    monkeypatch.setattr(I.llm, "chat_json", fake)
    lc = lambda g: [{"year": 2020, "classes": {"trees": 90.0}}, {"year": 2023, "classes": {"trees": 60.0}}]
    r = I.Investigation("In which year was the most forest lost, and what comes in the future?", roi_geometry(), landcover=lc).run()
    assert [(p["need"], p["status"]) for p in r["plan"]] == [("development over the years", "covered"), ("prediction", "not available")]
    assert any("The most was in 2022" in e["text"] for e in r["evidence"]) and r["enough"] and r["observations"]
    assert r["observations"][0]["counted"] and "The most was in 2022 with 1.0 ha" in r["observations"][0]["text"]        # the counted table answers, not the retelling
    calls.clear()
    r = I.Investigation("Did a flood cover this area?", roi_geometry(), landcover=lc).run()
    assert r["enough"] is False and not r["observations"] and not calls and r["suggestion"] == {"action": "analyse", "kinds": ["water"]} and "not been analysed" in r["message"]


def test_report_of_an_interrupted_job_does_not_stay_running(temp_db):
    temp_db.create_job("AGNT-1", "agent", {})
    with temp_db._connect() as c:
        c.execute("INSERT INTO gp_reports(report_id, kind, title, status, question, job_id, created_at, updated_at) VALUES ('REP-1', 'agent', 't', 'running', 'q', 'AGNT-1', '2026', '2026')")
    temp_db.update_job("AGNT-1", status="interrupted")
    temp_db.recover_stale_jobs()
    with temp_db._connect() as c:
        assert c.execute("SELECT status FROM gp_reports").fetchone()[0] == "failed"


def test_a_database_that_is_away_is_said_so(secured, monkeypatch):
    """Not the message about satellite services, and a status after which the browser reads once more."""
    psycopg = pytest.importorskip("psycopg")
    from terramind_api import jobs, platform
    from terramind_api.errors import classify_exception

    assert classify_exception(psycopg.OperationalError("connection refused")) == "database_away"
    assert classify_exception(sqlite3.OperationalError("database is locked")) == "database_away" and "database_away" in jobs.PASSING
    assert classify_exception(sqlite3.OperationalError("no such column: x")) == "processing_failed"
    _setup(secured)

    def gone(*a, **k):
        raise psycopg.OperationalError("server closed the connection unexpectedly")
    monkeypatch.setattr(platform.event_store, "list_jobs", gone)
    r = secured.get("/api/jobs")
    assert r.status_code == 503 and r.json()["error"]["code"] == "database_away"


def test_workers_that_are_stopped_and_started_at_once_work_again(temp_db):
    """The threads of the first start may still be ending. They must not keep the new ones from starting."""
    from terramind_api.jobs import JobRunner

    r = JobRunner(1)
    r.start()
    old = list(r._threads)
    r.stop()
    r.start()
    try:
        assert not r._stop.is_set() and any(t not in old and t.is_alive() for t in r._threads)
        r.progress("J-1")("step", 0.5)          # raised "Stopping" before
    finally:
        r.stop()
