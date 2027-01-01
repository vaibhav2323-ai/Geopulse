"""Trash, restore, final removal, moving an area between projects, export and files without an owner."""
from __future__ import annotations

import io
import json
import threading
import zipfile

import pytest

from test_linking_methods import det
from test_platform import _setup, secured  # noqa: F401  (fixture)
from test_projects import client_for, own_project

AREA = {"type": "Polygon", "coordinates": [[[74.0, 15.0], [74.1, 15.0], [74.1, 15.1], [74.0, 15.1], [74.0, 15.0]]]}


def fill(pid, n=4, roi="ROI-7", step=12):
    """An area with two analyses, `n` neighbouring events with history, a report and result files."""
    from terramind import event_store, projects, rag
    from terramind.event_engine import new_event
    from terramind_api import storage

    with projects.use(pid):
        event_store.save_roi("Harbour", AREA, roi_id=roi)
        ids = []
        for k in (1, 2):
            run, job = f"RUN-{roi}-{k}", f"INV-{roi}-{k}"
            event_store.save_run(run, roi, {"roi_name": "Harbour", "geometry": AREA, "start": "2024-01-01", "end": "2024-06-01", "sensor": "s2", "index": "ndvi", "threshold": 0.2}, [], {"detections": n})
            event_store.create_job(job, "investigation", {"k": k, "roi": roi}, created_by="ann")
            event_store.update_job(job, status="succeeded", run_id=run, roi_id=roi, finished_at="2026-01-01T00:00:00+00:00")
            rd = storage.run_dir(job, create=True)
            (rd / "layers" / "a.png").write_bytes(b"picture %d" % k)
            storage.write_json(rd / "manifest.json", {"kind": "landcover", "events": []})
        for i in range(n):
            ev = new_event(det(i * step, 0) | {"mean_delta": -0.3, "threshold": 0.2}, roi, "Harbour", {"run_id": f"RUN-{roi}-1"})
            ev["history"].append({"at": f"2026-02-0{i + 1}T00:00:00+00:00", "action": "NOTE", "actor": "ann", "details": {"text": f"note {i}"}})
            event_store.upsert_change_event(ev)
            rag.index_event(event_store.get_change_event(ev["event_id"]))
            ids.append(ev["event_id"])
        with event_store._connect() as c:
            c.execute("INSERT INTO gp_reports(report_id, kind, ref_id, title, status, job_id, created_at, updated_at) VALUES ('REP-'||?, 'area', NULL, 'Report', 'succeeded', ?, '2026', '2026')", (roi, f"INV-{roi}-1"))
    return ids


def snapshot(pid, ids):
    from terramind import event_store, projects

    with projects.use(pid), event_store._connect() as c:
        rel = sorted(tuple(r) for r in c.execute("SELECT a, kind, b, distance_m, days, overlap FROM gp_relations"))
        runs = sorted(tuple(r) for r in c.execute("SELECT run_id, event_id FROM gp_run_events"))
        dets = sorted(tuple(r) for r in c.execute("SELECT event_id, detection_id, area FROM gp_detections"))
        return [event_store.get_change_event(i) for i in ids], rel, runs, dets


def two(c):
    _setup(c)
    ann = client_for(c, "ann")
    a = own_project(ann)
    b = ann.post("/api/projects", json={"name": "Second"}).json()["project_id"]
    return ann, a, b


@pytest.mark.parametrize("move", [False, True])
def test_an_area_arrives_complete_and_a_move_leaves_nothing_behind(secured, move):  # noqa: F811
    from terramind import event_store, projects
    from terramind_api import storage

    ann, a, b = two(secured)
    ids = fill(a)
    other = fill(a, n=2, roi="ROI-8", step=5)      # a second area on the same ground stays where it is
    before, rel, runs, dets = snapshot(a, ids)
    assert any(r[0] in ids and r[2] in ids for r in rel) and any((r[0] in ids) != (r[2] in ids) for r in rel), "the test needs connections inside and across"
    r = ann.post(f"/api/projects/{a}/areas/ROI-7/transfer", json={"to": b, "move": move})
    assert r.status_code == 200, r.text
    assert r.json() | {"history_entries": 0} == {"roi_id": "ROI-7", "moved": move, "analyses": 2, "events": 4, "history_entries": 0, "reports": 1, "folders": 2}
    after, rel2, runs2, dets2 = snapshot(b, ids)
    assert after == before                                                      # documents and their whole history
    assert rel2 == [x for x in rel if x[0] in ids and x[2] in ids]              # connections inside the area, with distance and days
    assert runs2 == [x for x in runs if x[1] in ids] and dets2 == [x for x in dets if x[0] in ids]
    with projects.use(b):
        assert (storage.run_dir("INV-ROI-7-2") / "layers" / "a.png").read_bytes() == b"picture 2"
        boxes = [e["bbox"] for e in after]
        around = (min(x[0] for x in boxes), min(x[1] for x in boxes), max(x[2] for x in boxes), max(x[3] for x in boxes))
        assert event_store.count_change_events(bbox=around) == event_store.count_change_events() == 4     # also in the spatial index
    with projects.use(a), event_store._connect() as c:
        left = {r[0] for r in c.execute("SELECT event_id FROM tm_events")}
        assert left == (set(other) if move else set(ids + other))
        if move:
            for t, k in (("gp_event_index", "event_id"), ("tm_event_history", "event_id"), ("gp_detections", "event_id"), ("gp_run_events", "event_id"), ("gp_relations", "a"), ("gp_relations", "b")):
                assert {r[0] for r in c.execute(f"SELECT {k} FROM {t}")} <= set(other), t
            assert not storage.run_dir("INV-ROI-7-1").exists() and storage.run_dir("INV-ROI-8-1").exists()
            assert event_store.get_roi("ROI-7") is None and event_store.get_job("INV-ROI-7-1") is None
    again = ann.post(f"/api/projects/{a}/areas/ROI-7/transfer", json={"to": b, "move": False})
    assert again.status_code == 400


def test_a_failed_copy_changes_neither_project(secured, monkeypatch):  # noqa: F811
    from terramind import lifecycle

    ann, a, b = two(secured)
    ids = fill(a)
    before = snapshot(a, ids)
    real, calls = lifecycle._inside, []
    monkeypatch.setattr(lifecycle, "_inside", lambda c, i: calls.append(1) or (real(c, i) if len(calls) == 1 else []))     # the connections come back wrong
    assert ann.post(f"/api/projects/{a}/areas/ROI-7/transfer", json={"to": b, "move": True}).status_code == 500
    assert snapshot(a, ids) == before and snapshot(b, ids) == ([None] * 4, [], [], [])
    monkeypatch.setattr(lifecycle, "_inside", real)
    real_out = lifecycle._take_out                          # the program stops between the copy and the removal
    monkeypatch.setattr(lifecycle, "_take_out", lambda *_: (_ for _ in ()).throw(OSError("stopped")))
    assert ann.post(f"/api/projects/{a}/areas/ROI-7/transfer", json={"to": b, "move": True}).status_code == 500
    monkeypatch.setattr(lifecycle, "_take_out", real_out)
    assert ann.post(f"/api/projects/{a}/areas/ROI-7/transfer", json={"to": b, "move": True}).json()["moved"]      # asking again finishes the move
    assert snapshot(b, ids)[0] == before[0] and snapshot(a, ids)[0] == [None] * 4


def test_two_moves_in_opposite_directions_do_not_block_each_other(secured):  # noqa: F811
    from terramind import event_store, lifecycle, projects

    _, a, b = two(secured)
    fill(a), fill(b, roi="ROI-9")
    errors = []

    def go(*args):
        try:
            lifecycle.transfer(*args, "ann", move=True)
        except Exception as exc:
            errors.append(exc)
    t = [threading.Thread(target=go, args=x, daemon=True) for x in (("ROI-7", a, b), ("ROI-9", b, a))]
    [x.start() for x in t], [x.join(40) for x in t]
    assert not errors and not any(x.is_alive() for x in t)
    for pid, roi in ((a, "ROI-9"), (b, "ROI-7")):
        with projects.use(pid):
            assert [r["roi_id"] for r in event_store.list_rois()] == [roi]


def test_transfer_needs_rights_in_both_projects(secured):  # noqa: F811
    ann, a, b = two(secured)
    fill(a)
    bob = client_for(secured, "bob")
    url = f"/api/projects/{a}/areas/ROI-7/transfer"
    mine = own_project(bob)
    assert bob.post(url, json={"to": mine}).status_code == 404
    ann.put(f"/api/projects/{a}/members", json={"username": "bob", "role": "viewer"})
    assert bob.post(url, json={"to": mine}).status_code == 403 and bob.post(f"/api/projects/{a}/export").status_code == 403
    ann.put(f"/api/projects/{a}/members", json={"username": "bob", "role": "editor"})
    assert bob.post(url, json={"to": mine, "move": True}).status_code == 403
    assert bob.post(url, json={"to": b}).status_code == 404             # not a member there
    assert bob.post(url, json={"to": mine}).status_code == 200
    from terramind import event_store, projects

    with projects.use(a):
        event_store.create_job("INV-NOW", "investigation", {"x": 1})
        event_store.update_job("INV-NOW", roi_id="ROI-7")
    assert "still running" in ann.post(url, json={"to": b}).json()["error"]["message"]


def test_trash_restore_and_final_removal(secured, monkeypatch):  # noqa: F811
    from terramind import event_store, lifecycle, projects

    ann, a, _ = two(secured)
    bob = client_for(secured, "bob")
    ids, folder = fill(a), lifecycle.base() / "projects" / a
    name = ann.get(f"/api/projects/{a}").json()["name"]
    with projects.use(a):
        event_store.create_job("J-1", "investigation", {"x": 1})
    assert ann.post(f"/api/projects/{a}/remove", json={"name": name}).status_code == 404        # not in the trash yet
    gone = ann.delete(f"/api/projects/{a}").json()["gone_on"]
    assert ann.delete(f"/api/projects/{a}").json()["gone_on"] == gone
    assert ann.get(f"/api/projects/{a}").status_code == 404
    assert bob.get("/api/projects-closed").json()["items"] == [] and bob.post(f"/api/projects/{a}/restore").status_code == 404
    with projects.use(a):
        assert event_store.get_job("J-1")["status"] == "cancelled"
    assert lifecycle.tidy()["projects"] == 0 and folder.exists()
    assert ann.post(f"/api/projects/{a}/restore").json()["name"] == name
    assert ann.get(f"/api/events/{ids[0]}", headers={"X-GeoPulse-Project": a}).status_code == 200
    ann.delete(f"/api/projects/{a}")
    assert ann.post(f"/api/projects/{a}/remove", json={"name": "wrong"}).status_code == 400 and folder.exists()
    with event_store._connect_main() as c:
        c.execute("UPDATE gp_projects SET deleted_at='2020-01-01T00:00:00+00:00' WHERE project_id=?", (a,))
    assert lifecycle.tidy()["projects"] == 1
    assert not folder.exists() and ann.get("/api/projects-closed").json()["items"] == []
    with pytest.raises(projects.ProjectError):
        lifecycle.remove("../../etc")
    log = [x["action"] for x in secured.get("/api/admin/audit").json()]
    assert log.count("project_deleted") == 3 and "project_restored" in log


def test_export_holds_every_record_and_file(secured):  # noqa: F811
    from terramind import event_store

    ann, a, _ = two(secured)
    ids = fill(a)
    r = ann.post(f"/api/projects/{a}/export")
    assert r.status_code == 200 and "GeoPulse-My-project.zip" in r.headers["content-disposition"]
    z = zipfile.ZipFile(io.BytesIO(r.content))
    assert z.testzip() is None
    assert {json.loads(x)["event_id"] for x in z.read("tables/events.jsonl").splitlines()} == set(ids) == {f["properties"]["event_id"] for f in json.loads(z.read("events.geojson"))["features"]}
    assert z.read("runs/INV-ROI-7-1/layers/a.png") == b"picture 1"
    assert json.loads(z.read("README.json"))["counts"]["event_history"] == sum(len(snapshot(a, [i])[0][0]["history"]) for i in ids)
    assert not list(event_store.DB_PATH.parent.glob(".export_*"))
    assert not any("password" in n or "user" in n for n in z.namelist())


def test_usage_and_files_without_an_owner(secured):  # noqa: F811
    import os

    from terramind import lifecycle

    ann, a, _ = two(secured)
    fill(a)
    u = ann.get(f"/api/projects/{a}/usage").json()
    assert u["counts"]["events"] == 4 and u["by_person"]["ann"] == u["files_bytes"] == u["by_kind"]["investigation"] > 0 and u["database_bytes"] > 0
    root = lifecycle.base()
    lost, new, stray = root / "projects" / a / "runs" / "INV-LOST", root / "projects" / a / "runs" / "INV-NEW", root / "projects" / "PRJ-000000000000"
    for d in (lost, new, stray):
        d.mkdir(parents=True)
        (d / "x.bin").write_bytes(b"1234")
    for d in (lost, stray):
        os.utime(d, (1, 1))
    assert ann.get("/api/admin/storage").status_code == 403
    found = secured.get("/api/admin/storage").json()["items"]
    assert {f["path"] for f in found if f["movable"]} == {f"projects/{a}/runs/INV-LOST", "projects/PRJ-000000000000"}
    assert secured.post("/api/admin/storage/clean").json() == {"moved": 2, "bytes": 8}
    assert not lost.exists() and new.exists() and len(list((root / "trash").rglob("x.bin"))) == 2
    assert (root / "projects" / a / "runs" / "INV-ROI-7-1").exists() and lifecycle.tidy()["folders"] == 0
