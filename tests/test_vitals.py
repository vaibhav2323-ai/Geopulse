"""The health page: processes report themselves, work is counted once, and a failure is put where it belongs."""
import threading
import time

import pytest

from terramind import accounts, event_store, vitals


@pytest.fixture()
def clean(temp_db):
    vitals._now.clear()


def _work(kind):
    return [x for x in vitals.load().get(kind, [])]


def test_counts_survive_and_add_up_over_processes(clean):
    for name in ("a", "b"):
        for i in range(10):
            vitals.note("request", 10 * (i + 1), ok=i != 0)
        vitals.report(name, "server", vitals._Cpu(), everything=True)
    total = _work("request")
    assert sum(h["n"] for h in total) == 20 and sum(h["errors"] for h in total) == 2
    assert total[-1]["mean_ms"] == 55 and total[-1]["worst_p95_ms"] == 100
    vitals.report("a", "server", vitals._Cpu(), everything=True)
    assert sum(h["n"] for h in _work("request")) == 20          # nothing is counted twice


def test_timed_tells_faults_from_expected_ends(clean):
    with pytest.raises(KeyError):
        with vitals.timed("image read", expected=(KeyError,)):
            raise KeyError
    with pytest.raises(ValueError):
        with vitals.timed("image read"):
            raise ValueError
    with pytest.raises(ValueError):
        with vitals.timed("language", only=(ConnectionError,)):     # cancelling an answer is no fault of the model
            raise ValueError
    vitals.report("a", "worker", vitals._Cpu(), everything=True)
    assert (_work("image read")[0]["n"], _work("image read")[0]["errors"], _work("language")[0]["errors"]) == (2, 1, 0)


def test_a_process_reports_itself_and_leaves_cleanly(clean):
    stop = threading.Event()
    t = threading.Thread(target=vitals.loop, args=(stop, "w1", "worker", lambda: 2))
    t.start()
    for _ in range(50):
        if vitals.machines():
            break
        time.sleep(0.1)
    m = vitals.machines()[0]
    assert m["alive"] and m["running"] == 2 and m["disk_free_gb"] > 0 and (m["own_mb"] is None or m["own_mb"] > 10)
    stop.set(); t.join(5)
    assert vitals.machines() == []


def test_a_silent_process_is_named(clean):
    vitals.report("w1", "worker", vitals._Cpu())
    with event_store._connect_side() as c:
        c.execute("UPDATE gp_workers SET heartbeat_at='2026-01-01T00:00:00+00:00'")
    ready = {"language": {"ready": True}, "embedding": {"ready": True}}
    found = vitals.problems(vitals.machines(), {}, {"count": 0, "oldest_minutes": 0}, ready, True, True)
    assert found[0]["text"].startswith("No worker is running") and "stopped reporting" in found[1]["text"]
    vitals.report("w2", "worker", vitals._Cpu())        # the same machine has started again
    assert not any("stopped reporting" in p["text"] for p in vitals.problems(vitals.machines(), {}, {"count": 0, "oldest_minutes": 0}, ready, True, True))


@pytest.mark.parametrize("code,source", [("provider_unreachable", "service"), ("ai_offline", "ai"), ("insufficient_clear_imagery", "data"), ("processing_failed", "processing"), ("invalid_input", "input"), (None, "processing")])
def test_failures_go_to_their_source(clean, code, source):
    event_store.create_job("INV-1", "investigation", {})
    event_store.update_job("INV-1", status="failed", finished_at=vitals.STARTED, error={"code": code, "message": "m"})
    accounts.record_error("rid1", "GET", "/api/x", RuntimeError("broken"))
    out = vitals.failures(365)
    n = {s["key"]: s["count"] for s in out["sources"]}
    assert n[source] == 1 and n["application"] == 1 and {r["reference"] for r in out["latest"]} == {"INV-1", "rid1"}


def test_every_error_code_has_a_source():
    from terramind_api.errors import FRIENDLY

    plain = {"processing_failed", "sign_in_required", "sign_in_failed", "forbidden", "no_project", "rate_limited", "method_not_allowed", "conflict", "database_away"}
    assert set(FRIENDLY) - plain == set(vitals._CODE)


def test_admin_page_and_crashes_are_counted(clean, monkeypatch):
    from fastapi.testclient import TestClient

    from terramind_api import main, platform

    monkeypatch.setattr(main, "_configure_db", lambda: None)
    monkeypatch.setattr(platform.RUNNER, "embedded", False)
    with TestClient(main.app, raise_server_exceptions=False) as c:
        with monkeypatch.context() as m:
            m.setattr(event_store, "list_rois", lambda **_: 1 / 0)
            assert c.get("/api/rois").status_code == 500
        with vitals._lock:
            bad = sum(v[0] for (_, k), v in vitals._now.items() if k == "request")
        assert bad == 1                       # before 1.3 a crash was not counted at all
        h = c.get("/api/admin/health").json()
        assert h["failures"]["sources"][0]["count"] == 1 and {"problems", "machines", "load", "waiting", "status"} <= set(h)


def test_a_problem_is_told_once_after_two_checks_and_when_it_is_over():
    full = lambda gb: [{"level": "warn", "source": "application", "text": f"host has only {gb} GB of storage left."}]
    new, over, keep = vitals.alerts(full(2.9), {})
    assert new == [] and over == []                                 # it may be gone at the next look
    new, over, keep = vitals.alerts(full(2.8), keep)
    assert [p["text"] for p in new] == ["host has only 2.8 GB of storage left."]
    new, over, keep = vitals.alerts(full(2.1), keep)                # the same problem with another number
    assert new == over == []
    new, over, keep = vitals.alerts([], keep)                       # not seen once
    assert new == over == []
    new, over, keep = vitals.alerts([], keep)
    assert new == [] and over == ["host has only 2.8 GB of storage left."] and keep == {"told": {}, "seen": []}


def test_administrators_are_told_and_only_one_worker_looks(clean, monkeypatch):
    from terramind import monitoring
    from terramind_api import platform

    for i, (name, role) in enumerate((("boss", "admin"), ("anna", "viewer"))):
        accounts.create_user(name, "Correct horse 9", role)
    monkeypatch.setattr(vitals, "problems", lambda *a: [{"level": "bad", "source": "application", "text": "No worker is running."}])
    clock = [1_800_000_000.0]
    monkeypatch.setattr(platform.time, "time", lambda: clock[0])
    assert platform.watch() == []
    clock[0] += 120
    assert platform.watch() == ["Urgent: No worker is running."] and platform.watch() == []
    assert monitoring.notifications("boss")["unread"] == 1 and monitoring.notifications("anna")["unread"] == 0


def test_outside_services_are_asked_without_telling_who_asks(monkeypatch):
    import requests

    def get(url, **k):
        assert set(k) == {"timeout"}
        if "copernicus" in url:
            raise requests.ConnectionError
        if "sentinel-s1" in url:
            raise requests.Timeout
        r = requests.Response()
        r.status_code = 503 if "sentinel-cogs" in url else 200
        return r
    monkeypatch.setattr(requests, "get", get)
    got = {s["name"].split(" (")[0].split()[0] + str(i): (s["ok"], s["text"]) for i, s in enumerate(vitals.services())}
    assert list(got.values()) == [(True, None), (False, "answered with HTTP 503"), (False, "no answer within 8 seconds"), (False, "not reachable from this server")]
