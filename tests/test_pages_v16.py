"""What the list pages of version 1.6 ask the server: analyses with their results, forecasts, invitations and the security log."""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from terramind import accounts, event_store
from terramind_api import main as api

BOX = {"type": "Polygon", "coordinates": [[[74.85, 32.71], [74.87, 32.71], [74.87, 32.73], [74.85, 32.73], [74.85, 32.71]]]}


def _job(jid, kind="investigation", name="Jammu", status="succeeded", parent=None, run=None, params=None, error=None):
    event_store.create_job(jid, kind, {"roi_name": name, "geometry": BOX, "start": "2024-01-01", "end": "2025-01-31", "detectors": ["index", "sar"], **(params or {})}, parent_id=parent)
    with event_store._connect() as c:
        c.execute("UPDATE tm_jobs SET status=?, run_id=?, error_json=?, started_at=created_at WHERE job_id=?", (status, run, error, jid))


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("GEOPULSE_AUTH", "off")
    monkeypatch.setenv("TERRAMIND_DB_PATH", str(tmp_path / "p.sqlite"))
    monkeypatch.setenv("TERRAMIND_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setattr(api.RUNNER, "embedded", False)      # no worker: the jobs here are rows only
    with TestClient(api.app) as c:
        yield c


def test_analyses_lists_scans_once_and_counts_their_parts(client):
    _job("AREA-1", "large_area", "Pune", "running", params={"analysis": {"start": "2023-01-01", "end": "2024-01-01", "detectors": ["cnn"]}})
    _job("INV-P1", parent="AREA-1", run="RUN-P1"), _job("INV-P2", parent="AREA-1", status="failed"), _job("INV-P3", parent="AREA-1", status="queued")
    _job("INV-1", run="RUN-1"), _job("INV-2", status="failed", name="Delhi 100%", error='{"code": "no_images", "message": "No image was found."}')
    d = client.get("/api/analyses").json()
    by = {i["job_id"]: i for i in d["items"]}
    assert set(by) == {"AREA-1", "INV-1", "INV-2"} and d["total"] == 3 and d["counts"] == {"active": 1, "finished": 1, "stopped": 1}
    assert by["AREA-1"]["tiles"] == {"total": 3, "done": 1, "failed": 1, "waiting": 1, "running": 0}
    assert by["AREA-1"]["methods"] == ["Neural network"] and by["AREA-1"]["start"] == "2023-01-01" and by["AREA-1"]["link"] == "/large-areas/?id=AREA-1"
    assert by["INV-1"]["area_km2"] == pytest.approx(4.2, abs=0.2) and by["INV-2"]["error"]["message"] == "No image was found."
    assert [i["job_id"] for i in client.get("/api/analyses?state=stopped").json()["items"]] == ["INV-2"]
    assert [i["job_id"] for i in client.get("/api/analyses", params={"q": "100%"}).json()["items"]] == ["INV-2"]      # a wildcard in the text is an ordinary letter
    assert client.get("/api/analyses?state=all").status_code == 422


def test_a_change_that_is_seen_again_belongs_to_both_runs(client):
    from test_event_engine import A, det

    from terramind.event_engine import process_detections
    first = process_detections([det("D1", A, "2023-01-01", "2023-06-01")], [], roi_id=None, roi_name="T", provenance={"run_id": "RUN-A"})
    eid = first["created"][0]
    again = process_detections([det("D2", A, "2023-06-01", "2023-12-01")], [first["events"][eid]], roi_id=None, roi_name="T", provenance={"run_id": "RUN-B"})
    assert again["updated"] == [eid]
    event_store.upsert_change_event(again["events"][eid])
    with event_store._connect() as c:
        assert {r[0] for r in c.execute("SELECT run_id FROM gp_run_events WHERE event_id=?", (eid,))} == {"RUN-A", "RUN-B"}


def test_invitations_can_be_seen_and_withdrawn_but_never_show_the_code(client):
    code = client.post("/api/admin/invites", json={"role": "viewer"}).json()["code"]
    row = client.get("/api/admin/invites").json()[0]
    assert row["state"] == "open" and code not in str(row)
    assert client.delete(f"/api/admin/invites/{row['id']}").json() == {"revoked": 1}
    assert client.get("/api/admin/invites").json() == [] and client.delete(f"/api/admin/invites/{row['id']}").status_code == 404
    with pytest.raises(accounts.AccountError):
        accounts.register("late.guest", "a long password 1", code)


def test_security_log_by_group(client):
    for who, what in (("ann", "login"), ("bob", "login_failed"), ("ann", "user_changed"), ("ann", "monitor_created")):
        accounts.audit(who, what)
    got = lambda g: [(r["username"], r["action"]) for r in client.get(f"/api/admin/audit?group={g}").json()]      # noqa: E731
    assert got("refused") == [("bob", "login_failed")] and ("ann", "login") in got("sign_in") and ("ann", "user_changed") in got("people")
    assert ("ann", "monitor_created") in got("work") and not {"login", "login_failed", "user_changed"} & {a for _, a in got("work")}
    assert {r["username"] for r in client.get("/api/admin/audit?username=bob").json()} == {"bob"}
