"""Private projects and permissions: what one person stores, nobody else may reach by any address."""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from test_platform import PW, _setup, secured  # noqa: F401  (fixture)
from test_linking_methods import det


def event(**kw):
    from terramind.event_engine import new_event

    return new_event({**det(0, 0), **kw}, "ROI-1", "Secret place", {"run_id": "RUN-1"})


def client_for(c, name, role="viewer", shared=True):
    """A second browser with its own account."""
    code = c.post("/api/admin/invites", json={"role": role, "shared_access": shared}).json()["code"]
    other = TestClient(c.app, raise_server_exceptions=False)
    r = other.post("/api/auth/register", json={"username": name, "password": PW, "invite": code})
    assert r.status_code == 201, r.text
    return other


def put_event(pid):
    from terramind import event_store, projects

    ev = event()
    with projects.use(pid):
        event_store.save_roi("Secret place", ev["geometry"], roi_id="ROI-1")
        event_store.upsert_change_event(ev)
        event_store.create_job("INV-SECRET", "investigation", {"roi_name": "Secret place", "geometry": ev["geometry"]}, created_by="ann")
        event_store.update_job("INV-SECRET", status="succeeded", finished_at="2026-01-01T00:00:00+00:00")
        from terramind_api import storage

        rd = storage.run_dir("INV-SECRET", create=True)
        (rd / "layers" / "a.png").write_bytes(b"picture")
        (rd / "exports" / "report.html").write_text("secret report")
        storage.write_json(rd / "manifest.json", {"kind": "landcover", "events": []})
    return ev["event_id"]


def own_project(c):
    p = next(x for x in c.get("/api/projects").json()["items"] if x["private"])
    c.post(f"/api/projects/{p['project_id']}/select")
    return p["project_id"]


def test_private_data_is_out_of_reach_for_everybody_else(secured):  # noqa: F811
    _setup(secured)
    ann, bob = client_for(secured, "ann"), client_for(secured, "bob", "analyst")
    pid = own_project(ann)
    eid = put_event(pid)
    addresses = [f"/api/events/{eid}", f"/api/events/{eid}/profile", f"/api/events/{eid}/images", "/api/investigations/INV-SECRET", "/api/investigations/INV-SECRET/results", "/api/investigations/INV-SECRET/layers/a.png",
                 "/api/investigations/INV-SECRET/exports/report.html", "/api/reports/INV-SECRET", "/api/jobs/INV-SECRET", "/api/rois/ROI-1"]
    assert ann.get(addresses[0]).status_code == 200 and ann.get(addresses[5]).content == b"picture"
    assert ann.get("/api/events").json()["total"] == 1 and eid in ann.get("/api/events/export/csv").text
    for person in (bob, secured):       # an analyst, and the administrator
        for a in addresses:
            assert person.get(a).status_code == 404, a
        assert person.get("/api/events").json()["total"] == 0
        for kind in ("csv", "geojson", "json"):
            assert eid not in person.get(f"/api/events/export/{kind}").text
        assert person.get(addresses[0], headers={"X-GeoPulse-Project": pid}).status_code == 404
        assert person.post(f"/api/projects/{pid}/select").status_code == 404
        assert person.get(f"/api/projects/{pid}").status_code == 404
        assert all(p["project_id"] != pid for p in person.get("/api/projects").json()["items"])
        assert person.patch(f"/api/events/{eid}", json={"note": "x"}).status_code == 404
        assert person.get("/api/overview").json()["totals"]["events"] == 0
        assert person.get("/api/jobs").json()["total"] == 0


def test_map_tiles_of_two_projects_are_never_mixed_up(secured):  # noqa: F811
    _setup(secured)
    ann = client_for(secured, "ann")
    shared_tag = ann.get("/api/map/events/0/0/0").headers["etag"]
    put_event(own_project(ann))
    mine = ann.get("/api/map/events/0/0/0", headers={"If-None-Match": shared_tag})
    assert mine.status_code == 200 and mine.content
    assert secured.get("/api/map/events/0/0/0", headers={"If-None-Match": mine.headers["etag"]}).status_code == 200


def test_members_get_exactly_the_rights_of_their_role(secured):  # noqa: F811
    _setup(secured)
    ann, bob = client_for(secured, "ann"), client_for(secured, "bob")
    pid = own_project(ann)
    eid = put_event(pid)
    assert ann.put(f"/api/projects/{pid}/members", json={"username": "bob", "role": "viewer"}).status_code == 200
    assert bob.post(f"/api/projects/{pid}/select").status_code == 200
    assert bob.get(f"/api/events/{eid}").status_code == 200
    assert bob.patch(f"/api/events/{eid}", json={"note": "hello"}).status_code == 403
    assert bob.put(f"/api/projects/{pid}/members", json={"username": "bob", "role": "owner"}).status_code == 403
    ann.put(f"/api/projects/{pid}/members", json={"username": "bob", "role": "editor"})
    r = bob.patch(f"/api/events/{eid}", json={"note": "hello", "actor": "ann"})
    assert r.status_code == 200 and r.json()["history"][-1]["actor"] == "bob"       # a typed-in name is ignored
    ann.delete(f"/api/projects/{pid}/members/bob")
    assert bob.get(f"/api/events/{eid}").status_code == 404       # falls back to the shared workspace at once
    assert ann.delete(f"/api/projects/{pid}/members/ann").status_code == 400     # the last owner cannot leave


def test_standard_user_reads_shared_data_and_edits_only_their_own(secured):  # noqa: F811
    from terramind import event_store

    _setup(secured)
    ev = event()
    event_store.upsert_change_event(ev)
    ann, far = client_for(secured, "ann"), client_for(secured, "far", shared=False)
    assert ann.get(f"/api/events/{ev['event_id']}").status_code == 200
    assert ann.patch(f"/api/events/{ev['event_id']}", json={"note": "x"}).status_code == 403
    assert ann.get("/api/admin/users").status_code == 403
    assert far.get(f"/api/events/{ev['event_id']}").status_code == 404      # no access to shared data: starts in their own project
    assert far.get("/api/projects").json()["items"][0]["private"] is True
    assert far.post("/api/projects/shared/select").status_code == 404


def test_archived_project_is_closed_for_everybody_and_its_jobs_stop(secured):  # noqa: F811
    from terramind import projects

    _setup(secured)
    ann = client_for(secured, "ann")
    pid = own_project(ann)
    eid = put_event(pid)
    assert ann.post(f"/api/projects/{pid}/archive").json() == {"archived": True}
    assert ann.get(f"/api/events/{eid}").status_code == 404 and pid not in projects.scopes() and pid not in projects.busy()
    assert secured.get("/api/admin/projects").json()[0]["archived_at"]


def test_invitation_works_once_and_registration_is_closed_by_default(secured, monkeypatch):  # noqa: F811
    _setup(secured)
    code = secured.post("/api/admin/invites", json={}).json()["code"]
    new = TestClient(secured.app, raise_server_exceptions=False)
    body = {"username": "carl", "password": PW, "invite": code}
    assert new.post("/api/auth/register", json=body | {"password": "short"}).status_code == 400     # does not use the invitation up
    assert new.post("/api/auth/register", json=body).status_code == 201
    assert new.post("/api/auth/register", json=body | {"username": "dora"}).status_code == 400
    assert new.post("/api/auth/register", json={"username": "dora", "password": PW}).status_code == 400
    monkeypatch.setenv("GEOPULSE_REGISTRATION", "open")
    r = new.post("/api/auth/register", json={"username": "dora", "password": PW})
    assert r.status_code == 201 and r.json()["user"]["role"] == "viewer" and r.json()["user"]["shared_access"] is False


def test_workers_take_jobs_from_every_project_and_return_to_the_right_one(temp_db):
    from terramind import accounts, projects

    u = accounts.create_user("ann", PW)
    a, b = (projects.create(n, u)["project_id"] for n in ("A", "B"))
    for pid in (None, a, b):
        with projects.use(pid):
            temp_db.create_job(f"J-{pid}", "x", {}, created_by="ann")
    assert projects.active_jobs_of("ann") == 3
    got = {}
    while j := projects.claim_job("w"):
        got[j["job_id"]] = j["project_id"]
        with projects.use(j["project_id"]):
            temp_db.update_job(j["job_id"], status="succeeded")
    assert got == {"J-None": None, f"J-{a}": a, f"J-{b}": b}
    assert projects.busy() == [] and projects.active_jobs_of("ann") == 0


def test_standard_user_has_a_limit_of_unfinished_jobs(secured, monkeypatch):  # noqa: F811
    from terramind_api.jobs import RUNNER

    monkeypatch.setattr(RUNNER, "submit", lambda *a, **k: None)
    _setup(secured)
    ann = client_for(secured, "ann")
    own_project(ann)
    monkeypatch.setenv("GEOPULSE_JOBS_PER_USER", "2")
    from terramind import projects

    monkeypatch.setattr(projects, "claim_job", lambda w, kinds=None: None)
    got = [ann.post("/api/predictions", json={"name": f"x{i}", "bbox": [73.0, 18.5, 73.05, 18.55], "horizons": [1]}) for i in range(3)]
    assert [r.status_code for r in got] == [202, 202, 429]


@pytest.mark.parametrize("bad", ["../../etc", "PRJ-../x", "PRJ-", "events.sqlite", "PRJ-A/B"])
def test_project_id_cannot_point_outside_its_folder(temp_db, bad):
    with pytest.raises(ValueError):
        temp_db.project_dir(bad)


def test_projects_work_without_sign_in(tmp_path, monkeypatch):
    monkeypatch.setenv("TERRAMIND_DB_PATH", str(tmp_path / "p.sqlite"))
    monkeypatch.setenv("TERRAMIND_DATA_DIR", str(tmp_path / "data"))
    from terramind_api import main

    with TestClient(main.app) as c:
        p = c.post("/api/projects", json={"name": "Coast"}).json()
        eid = put_event(p["project_id"])
        assert c.get(f"/api/events/{eid}").status_code == 404
        c.post(f"/api/projects/{p['project_id']}/select")
        assert c.get(f"/api/events/{eid}").status_code == 200
        r = c.patch(f"/api/events/{eid}", json={"note": "hi", "actor": "Mina"})
        assert r.json()["history"][-1]["actor"] == "Mina"


def test_a_long_ai_job_does_not_hold_up_an_analysis(temp_db, monkeypatch):
    import threading
    import time

    from terramind import event_store
    from terramind_api import jobs

    let_go, done, started = threading.Event(), threading.Event(), threading.Event()
    monkeypatch.setitem(jobs.HANDLERS, "agent", lambda *a: started.set() or let_go.wait(20) and None)
    monkeypatch.setitem(jobs.HANDLERS, "prediction", lambda *a: done.set())
    r = jobs.JobRunner(workers=1)
    for i in range(2):
        event_store.create_job(f"AGNT-{i}", "agent", {})
    event_store.create_job("PRED-1", "prediction", {})
    r.start()
    try:
        assert done.wait(10), "the forecast waited for the language model"
        assert started.wait(10)
        assert sorted(event_store.get_job(f"AGNT-{i}")["status"] for i in range(2)) == ["queued", "running"]
        let_go.set()
        t = time.time()
        while time.time() - t < 10 and event_store.get_job("AGNT-1")["status"] != "succeeded":
            time.sleep(0.05)
        assert event_store.get_job("AGNT-1")["status"] == "succeeded"
    finally:
        let_go.set()
        r.stop()


def test_reports_of_a_private_project_stay_in_it(secured):  # noqa: F811
    from terramind import projects
    from terramind_api import handlers, storage

    _setup(secured)
    ann, bob = client_for(secured, "ann"), client_for(secured, "bob", "analyst")
    pid = own_project(ann)
    eid = put_event(pid)
    with projects.use(pid):
        rid = handlers.new_report("area", "Secret place: study", "q", "ARPT-SECRET", "ann")
        out = storage.run_dir("ARPT-SECRET", create=True) / "exports"
        out.mkdir(exist_ok=True)
        (out / "report.html").write_text("secret report")
    r = ann.get(f"/api/area-reports/{rid}/report.html")
    assert r.text == "secret report" and "default-src 'none'" in r.headers["content-security-policy"]
    for person in (bob, secured):
        assert person.get(f"/api/area-reports/{rid}/report.html").status_code == 404
        assert "Secret" not in person.get("/api/area-reports").text
        assert person.post(f"/api/events/{eid}/report", json={}).status_code == 404
        assert person.get("/api/areas", params={"name": "Secret place"}).status_code == 404
    assert ann.get("/api/areas", params={"name": "Secret place"}).json()["geometry"]["type"] == "Polygon"
