"""The job queue under trouble: double requests, urgency, faults that pass, workers that are killed, stopped or come back late.
Runs on SQLite and, with GEOPULSE_TEST_BACKEND=postgres, on PostgreSQL."""
import os
from pathlib import Path
import signal
import subprocess
import sys
import threading
import time

import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def runner(temp_db, monkeypatch):
    from terramind_api import jobs

    r = jobs.JobRunner(workers=1)
    monkeypatch.setattr(jobs, "release_memory", lambda: None)
    monkeypatch.setattr(jobs, "RUNNER", r)
    yield r
    r.stop()


def handle(monkeypatch, kind, fn):
    from terramind_api import jobs

    monkeypatch.setitem(jobs.HANDLERS, kind, fn)


def claim(store, worker="w1"):
    return store.claim_job(worker) | {"project_id": None}


def test_the_same_request_twice_gives_one_job(temp_db):
    p = {"roi_name": "A", "geometry": {"type": "Polygon"}}
    first = temp_db.create_job("PRED-1", "prediction", p)
    assert temp_db.create_job("PRED-2", "prediction", dict(reversed(p.items())))["job_id"] == first["job_id"] and temp_db.count_jobs() == 1
    assert temp_db.create_job("PRED-3", "prediction", p | {"roi_name": "B"})["job_id"] == "PRED-3"
    assert temp_db.create_job("T1", "investigation", p, parent_id="AREA")["job_id"] != temp_db.create_job("T2", "investigation", p, parent_id="AREA")["job_id"]
    temp_db.cancel_job("PRED-1")
    assert temp_db.create_job("PRED-4", "prediction", p)["job_id"] == "PRED-4"       # a finished one does not block a new run


def test_simultaneous_double_clicks_give_one_job(temp_db):
    got = []
    ts = [threading.Thread(target=lambda i=i: got.append(temp_db.create_job(f"P{i}", "prediction", {"a": 1})["job_id"])) for i in range(8)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert len(got) == 8 and len(set(got)) == 1 and temp_db.count_jobs() == 1


def test_urgent_work_goes_first_but_old_work_is_not_forgotten(temp_db):
    temp_db.create_job("INDEX", "index", {})
    temp_db.create_job("TILE", "investigation", {}, parent_id="AREA")
    temp_db.create_job("MINE", "investigation", {"n": 1})
    temp_db.create_job("EXPLAIN", "explain", {})
    assert [temp_db.claim_job("w")["job_id"] for _ in range(4)] == ["EXPLAIN", "MINE", "TILE", "INDEX"]
    temp_db.create_job("OLD-INDEX", "index", {"n": 2})
    with temp_db._connect() as c:
        c.execute("UPDATE tm_jobs SET sort_at='2020-01-01T00:00:00+00:00' WHERE job_id='OLD-INDEX'")
    temp_db.create_job("NEW", "explain", {"n": 2})
    assert temp_db.claim_job("w")["job_id"] == "OLD-INDEX"


def test_a_passing_fault_is_tried_again_later_and_then_given_up(runner, temp_db, monkeypatch):
    def down(*a):
        raise ConnectionError("Max retries exceeded")
    handle(monkeypatch, "prediction", down)
    temp_db.create_job("P", "prediction", {})
    for n in (1, 2, 3):
        runner._execute(claim(temp_db, runner.name))
        j = temp_db.get_job("P")
        if n < 3:
            assert j["status"] == "queued" and j["not_before"] and j["attempts"] == n and "Next try" in j["message"]
            assert temp_db.claim_job("w") is None        # not before its time
            with temp_db._connect() as c:
                c.execute("UPDATE tm_jobs SET not_before='2020-01-01T00:00:00+00:00'")
    assert j["status"] == "failed" and j["error"]["code"] == "provider_unreachable"


def test_a_lasting_fault_fails_at_once_and_marks_its_report(runner, temp_db, monkeypatch):
    from terramind_api import handlers

    def wrong(*a):
        raise ValueError("no land")
    handle(monkeypatch, "agent", wrong)
    rid = handlers.new_report("agent", "t", "q", "AGNT-1", "ann")
    temp_db.create_job("AGNT-1", "agent", {"report_id": rid})
    runner._execute(claim(temp_db, runner.name))
    with temp_db._connect() as c:
        assert temp_db.get_job("AGNT-1")["status"] == "failed" and c.execute("SELECT status FROM gp_reports").fetchone()[0] == "failed"


def test_a_worker_that_comes_back_late_changes_nothing(temp_db):
    temp_db.create_job("J", "x", {})
    old = claim(temp_db, "slow")
    with temp_db._connect() as c:
        c.execute("UPDATE tm_jobs SET heartbeat_at='2020-01-01T00:00:00+00:00'")
    temp_db.recover_stale_jobs()
    new = claim(temp_db, "fast")
    with temp_db.owning(old):
        for act in (temp_db.still_mine, lambda: temp_db.update_job("J", status="succeeded")):
            with pytest.raises(temp_db.JobLost):
                act()
    with temp_db.owning(new):
        temp_db.still_mine()
        temp_db.update_job("J", status="succeeded", progress=1.0)
    assert temp_db.get_job("J")["worker"] == "fast"


def test_a_cancelled_job_cannot_end_as_finished(runner, temp_db, monkeypatch):
    def work(r, job_id, params, progress):
        temp_db.cancel_job(job_id)          # the user presses Cancel during the last step
        return {"message": "done"}
    handle(monkeypatch, "prediction", work)
    temp_db.create_job("P", "prediction", {})
    runner._execute(claim(temp_db, runner.name))
    assert temp_db.get_job("P")["status"] == "cancelled"


def test_shutdown_returns_the_job_without_using_a_try(runner, temp_db, monkeypatch):
    started = threading.Event()

    def slow(r, job_id, params, progress):
        started.set()
        for i in range(200):
            time.sleep(0.05)
            progress("working", i / 200)
    handle(monkeypatch, "prediction", slow)
    temp_db.create_job("P", "prediction", {})
    runner.start()
    assert started.wait(10)
    runner.stop(wait=5)
    j = temp_db.get_job("P")
    assert j["status"] == "queued" and j["attempts"] == 0 and j["worker"] is None


WORKER = """
import sys, time, uuid
sys.path[:0] = [{root!r}, {tests!r}]
from pathlib import Path
from terramind import db, event_store
event_store.DB_PATH = Path({path!r})
if {schema!r}: db.main_schema = lambda: {schema!r}
event_store.STALE_SECONDS = 2
from terramind_api import jobs, worker, storage
def work(r, job_id, params, progress):
    for i in range(4):
        time.sleep(0.1); progress("step", i / 4)
    with event_store.lock("linking"):
        event_store.still_mine()
        with event_store._connect() as c:
            n = c.execute("SELECT COUNT(*) FROM tm_rois WHERE name=?", (job_id,)).fetchone()[0]
        time.sleep(0.02)
        event_store.save_roi(job_id, {{"type": "Polygon", "coordinates": [[[0.0, 0.0], [1.0, 0.0], [1.0, 1.0], [0.0, 0.0]]]}}, roi_id=f"{{job_id}}-{{n}}")
jobs.HANDLERS = {{"prediction": work}}
import signal, threading
stop = threading.Event()
signal.signal(signal.SIGTERM, lambda *_: stop.set())
r = jobs.JobRunner(workers=2); r.start(); print("up", flush=True); stop.wait(60); r.stop(wait=5)
"""


def test_killed_and_stopped_workers_lose_and_double_nothing(temp_db, tmp_path):
    """Three worker processes share 30 jobs. One is killed without warning, one is stopped politely, a new one joins. Every job is done once."""
    from terramind import db

    code = WORKER.format(root=str(ROOT), tests=str(ROOT / "tests"), path=str(temp_db.DB_PATH), schema=db.main_schema() if db.postgres() else "")
    start = lambda: subprocess.Popen([sys.executable, "-c", code], stdout=subprocess.PIPE, text=True, env=os.environ | {"TERRAMIND_DATA_DIR": str(tmp_path)})
    for i in range(30):
        temp_db.create_job(f"P{i}", "prediction", {"i": i})
    procs = [start() for _ in range(3)]
    try:
        [p.stdout.readline() for p in procs]
        time.sleep(0.8)
        procs[0].send_signal(signal.SIGKILL)
        time.sleep(0.5)
        procs[1].send_signal(signal.SIGTERM)
        assert procs[1].wait(10) == 0
        procs.append(start())
        end = time.time() + 40
        while time.time() < end and temp_db.job_counts() != {"succeeded": 30}:
            time.sleep(0.2)
        assert temp_db.job_counts() == {"succeeded": 30}
        names = [r["name"] for r in temp_db.list_rois()]
        assert sorted(names) == sorted(f"P{i}" for i in range(30))
    finally:
        for p in procs:
            p.kill()
            p.wait()
