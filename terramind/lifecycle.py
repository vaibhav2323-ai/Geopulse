"""What happens to a project and its files after it was made: trash and restore, final removal, moving an area to another project, export, storage use
and files that belong to nothing.

Nothing is removed at once. A deleted project waits in the trash for KEEP_DAYS, files without an owner are moved to a trash folder for the same time, and
an area that moves to another project leaves the old one only after the copy was compared value by value."""
from __future__ import annotations

from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
import hashlib
import json
import logging
import os
from pathlib import Path
import re
import shutil
import time
from typing import Any
import zipfile

from . import db, event_store, intelligence, projects, rag
from .config import get_settings
from .projects import ProjectError

log = logging.getLogger("terramind.lifecycle")
KEEP_DAYS = max(1, int(os.environ.get("GEOPULSE_TRASH_DAYS", "30")))
SEARCH_DAYS = 30                    # stored catalogue searches are only needed until the analysis that uses them has started
_PID = re.compile(r"PRJ-[0-9A-F]{12}\Z")
_RUN = re.compile(r"[A-Za-z0-9_\-]+\Z")
ACTIVE = ("queued", "running")


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(t: datetime) -> str:
    return t.isoformat(timespec="seconds")


def base() -> Path:
    """Folder of the results. The SQLite files can be somewhere else."""
    return Path(os.environ.get("TERRAMIND_DATA_DIR") or get_settings().data_dir)


def _runs(pid: str | None) -> Path:
    return (base() if pid in (None, projects.SHARED) else base() / "projects" / pid) / "runs"


def size(path: Path) -> int:
    n = 0
    for f in path.rglob("*") if path.exists() else ():
        try:
            n += f.stat().st_size if f.is_file() and not f.is_symlink() else 0
        except OSError:         # removed while counting
            pass
    return n


# ---------------------------------------------------------------- trash

def closed(user: dict) -> list[dict]:
    """Archived projects and projects in the trash that this person owns."""
    with event_store._connect_main() as c:
        if user["user_id"] == "local":
            rows = c.execute("SELECT p.* FROM gp_projects p WHERE archived_at IS NOT NULL ORDER BY archived_at DESC").fetchall()
        else:
            rows = c.execute("SELECT p.* FROM gp_projects p JOIN gp_project_members m USING(project_id) WHERE m.user_id=? AND m.role='owner' AND p.archived_at IS NOT NULL ORDER BY p.archived_at DESC",
                             (user["user_id"],)).fetchall()
    return [{"project_id": r["project_id"], "name": r["name"], "archived_at": r["archived_at"], "deleted_at": r["deleted_at"], "gone_on": gone_on(r["deleted_at"])} for r in rows]


def gone_on(deleted_at: str | None) -> str | None:
    return _iso(datetime.fromisoformat(deleted_at) + timedelta(days=KEEP_DAYS))[:10] if deleted_at else None


def owned_closed(user: dict, pid: str) -> dict | None:
    return next((p for p in closed(user) if p["project_id"] == pid), None)


def delete(pid: str, by: str) -> str:
    """Puts a project in the trash: closed for everybody at once, its jobs are cancelled, everything else stays until the day that is returned."""
    with event_store._connect_main() as c:
        r = c.execute("SELECT deleted_at FROM gp_projects WHERE project_id=?", (pid,)).fetchone()
    if r and r["deleted_at"]:
        return gone_on(r["deleted_at"])         # asking twice does not keep it longer
    with projects.use(pid):
        for j in event_store.list_jobs(limit=10_000):
            if j["status"] in ACTIVE:
                event_store.cancel_job(j["job_id"])
    projects.archive(pid)
    now = _iso(_now())
    with event_store._connect_main() as c:
        c.execute("UPDATE gp_projects SET deleted_at=?, deleted_by=? WHERE project_id=?", (now, by, pid))
    return gone_on(now)


def restore(pid: str) -> None:
    with event_store._connect_main() as c:
        c.begin_write()
        r = c.execute("SELECT owner_id, archived_at FROM gp_projects WHERE project_id=?", (pid,)).fetchone()
        if not r or not r["archived_at"]:
            raise ProjectError("This project is not archived.")
        if c.execute("SELECT COUNT(*) FROM gp_projects WHERE owner_id=? AND archived_at IS NULL", (r["owner_id"],)).fetchone()[0] >= projects.MAX_PER_USER:
            raise ProjectError(f"One person can own {projects.MAX_PER_USER} projects. Archive another one first.")
        c.execute("UPDATE gp_projects SET archived_at=NULL, deleted_at=NULL, deleted_by=NULL WHERE project_id=?", (pid,))
    with projects.use(pid):
        if event_store.active_jobs():
            event_store._has_work()


def remove(pid: str) -> None:
    """The final step. Works only for a project in the trash."""
    if not _PID.match(pid):
        raise ProjectError("This is not the id of a private project.")
    with event_store._connect_main() as c:
        r = c.execute("SELECT deleted_at FROM gp_projects WHERE project_id=?", (pid,)).fetchone()
    if not r or not r["deleted_at"]:
        raise ProjectError("Only a project in the trash can be removed for good.")
    if db.postgres():
        db.drop_schema(pid)
    projects._ready.discard(str(event_store.project_dir(pid)))
    for d in {event_store.project_dir(pid).resolve(), (base() / "projects" / pid).resolve()}:       # database and results
        if d.exists():
            shutil.rmtree(d)
    with event_store._connect_main() as c:      # last, so that a stop in between leaves it in the trash and the next round finishes the work
        c.execute("DELETE FROM gp_busy_projects WHERE project_id=?", (pid,))
        c.execute("DELETE FROM gp_project_members WHERE project_id=?", (pid,))
        c.execute("DELETE FROM gp_projects WHERE project_id=?", (pid,))


def tidy() -> dict[str, int]:
    """Runs every hour in the worker: removes what has been in the trash for KEEP_DAYS, and old catalogue searches. One worker at a time."""
    with projects.use(None), event_store.lock("tidy", wait=False) as mine:
        return _tidy() if mine else {}


def _tidy() -> dict[str, int]:
    limit, out = _now() - timedelta(days=KEEP_DAYS), {"projects": 0, "folders": 0, "searches": 0}
    with event_store._connect_main() as c:
        due = [r[0] for r in c.execute("SELECT project_id FROM gp_projects WHERE deleted_at IS NOT NULL AND deleted_at<?", (_iso(limit),))]
    for pid in due:
        remove(pid)
        out["projects"] += 1
        log.info("Project %s was removed after %s days in the trash", pid, KEEP_DAYS)
    for d in (base() / "trash").glob("*"):
        if d.is_dir() and re.match(r"\d{8}T\d{6}", d.name) and datetime.strptime(d.name[:15], "%Y%m%dT%H%M%S").replace(tzinfo=timezone.utc) < limit:
            shutil.rmtree(d)
            out["folders"] += 1
    old = time.time() - SEARCH_DAYS * 86400
    for pid in projects.scopes():
        for f in (_runs(pid).parent / "searches").glob("*.json"):
            if f.stat().st_mtime < old:
                f.unlink(missing_ok=True)
                out["searches"] += 1
    return out


# ---------------------------------------------------------------- storage use and files without an owner

def areas(pid: str | None) -> list[dict[str, Any]]:
    with projects.use(None if pid == projects.SHARED else pid), event_store._connect() as c:
        return [dict(r) for r in c.execute("SELECT r.roi_id, r.name, (SELECT COUNT(*) FROM tm_runs t WHERE t.roi_id=r.roi_id) analyses, "
                                           "(SELECT COUNT(*) FROM tm_events e WHERE e.roi_id=r.roi_id) events FROM tm_rois r ORDER BY r.name, r.roi_id")]


def usage(pid: str | None) -> dict[str, Any]:
    """What a project stores, by kind of result and by person."""
    with projects.use(pid):
        with event_store._connect() as c:
            jobs = {r["job_id"]: dict(r) for r in c.execute("SELECT job_id, kind, created_by FROM tm_jobs")}
            counts = {k: c.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for k, t in (("areas", "tm_rois"), ("analyses", "tm_runs"), ("events", "tm_events"), ("reports", "gp_reports"), ("monitors", "gp_monitors"))}
        f = event_store.db_path()
        database = db.size_bytes(event_store.PROJECT.get()) if db.postgres() else sum(x.stat().st_size for x in (f, f.with_name(f.name + "-wal")) if x.exists())
    kinds, people = {}, {}
    for d in _runs(pid).glob("*"):
        if d.is_dir():
            n, j = size(d), jobs.get(d.name, {})
            kinds[j.get("kind", "no record")] = kinds.get(j.get("kind", "no record"), 0) + n
            people[j.get("created_by") or "no name"] = people.get(j.get("created_by") or "no name", 0) + n
    return {"database_bytes": database, "files_bytes": sum(kinds.values()), "by_kind": dict(sorted(kinds.items(), key=lambda x: -x[1])), "by_person": dict(sorted(people.items(), key=lambda x: -x[1])), "counts": counts}


def orphans() -> list[dict[str, Any]]:
    """Result folders without a record, project folders without a project, and finished analyses whose files are missing. Only looks."""
    out = []
    with event_store._connect_main() as c:
        known = {r["project_id"]: r["archived_at"] for r in c.execute("SELECT project_id, archived_at FROM gp_projects")}
    young = time.time() - 3600              # a folder can exist a moment before its record
    for d in sorted((base() / "projects").glob("*")):
        if d.is_dir() and d.name not in known and d.stat().st_mtime < young:
            out.append({"what": "project folder without a project", "path": f"projects/{d.name}", "bytes": size(d), "movable": True})
    for pid in projects.scopes():
        with projects.use(pid), event_store._connect() as c:
            jobs = {r["job_id"]: r for r in c.execute("SELECT job_id, kind, status FROM tm_jobs")}
        runs = _runs(pid)
        rel = "" if pid is None else f"projects/{pid}/"
        for d in sorted(runs.glob("*")):
            if d.is_dir() and d.name not in jobs and d.stat().st_mtime < young:
                out.append({"what": "results without a record", "path": f"{rel}runs/{d.name}", "bytes": size(d), "movable": True})
        for j in jobs.values():
            if j["kind"] == "investigation" and j["status"] == "succeeded" and not (runs / j["job_id"] / "manifest.json").exists():
                out.append({"what": "finished analysis whose files are missing", "path": f"{rel}runs/{j['job_id']}", "bytes": 0, "movable": False})
    return out


def set_aside() -> dict[str, int]:
    """Moves the files without an owner to the trash folder, where they wait KEEP_DAYS. The list is made again at this moment."""
    todo, n = [o for o in orphans() if o["movable"]], 0
    target = base() / "trash" / _now().strftime("%Y%m%dT%H%M%S")
    for o in todo:
        src, dst = base() / o["path"], target / o["path"]
        dst.parent.mkdir(parents=True, exist_ok=True)
        src.rename(dst)
        n += o["bytes"]
    return {"moved": len(todo), "bytes": n}


# ---------------------------------------------------------------- an area goes to another project

COPIED = ("tm_rois", "tm_runs", "tm_jobs", "tm_events", "tm_event_history", "gp_reports")


def _area(c, roi_id: str) -> dict[str, list[dict]]:
    """Every row that belongs to an area. Row numbers are left out: each database gives its own."""
    def q(sql: str, *a) -> list[dict]:
        return [{k: v for k, v in dict(r).items() if k not in ("id", "rowid", "geom")} for r in c.execute(sql, a)]
    jobs = q("SELECT * FROM tm_jobs WHERE roi_id=? OR run_id IN (SELECT run_id FROM tm_runs WHERE roi_id=?) ORDER BY job_id", roi_id, roi_id)
    ids = json.dumps([j["job_id"] for j in jobs])
    return {"tm_rois": q("SELECT * FROM tm_rois WHERE roi_id=?", roi_id), "tm_runs": q("SELECT * FROM tm_runs WHERE roi_id=? ORDER BY run_id", roi_id), "tm_jobs": jobs,
            "tm_events": q("SELECT * FROM tm_events WHERE roi_id=? ORDER BY event_id", roi_id),
            "tm_event_history": q("SELECT h.event_id, h.at, h.action, h.actor, h.details_json FROM tm_event_history h JOIN tm_events e ON e.event_id=h.event_id WHERE e.roi_id=? ORDER BY h.id", roi_id),
            "gp_reports": q("SELECT * FROM gp_reports WHERE job_id IN (SELECT value FROM json_each(?)) ORDER BY report_id", ids)}


def _inside(c, ids: list[str]) -> list[tuple]:
    """The connections between events of one area."""
    a = json.dumps(ids)
    return sorted(tuple(r) for r in c.execute("SELECT a, b, kind, distance_m, days, overlap FROM gp_relations WHERE a IN (SELECT value FROM json_each(?)) AND b IN (SELECT value FROM json_each(?))", (a, a)))


def _sum(rows: dict[str, list[dict]]) -> dict[str, str]:
    return {t: hashlib.sha256(json.dumps(v, sort_keys=True, default=str).encode()).hexdigest() for t, v in rows.items()}


def _files(d: Path) -> dict[str, str]:
    return {str(f.relative_to(d)): hashlib.sha256(f.read_bytes()).hexdigest() for f in sorted(d.rglob("*")) if f.is_file()} if d.exists() else {}


def _index(rows: dict[str, list[dict]], inside: list[tuple], c) -> None:
    """Connections inside the area are taken over as they were; connections to what the other project already has on the same ground are found anew."""
    past: dict[str, list] = {}
    for h in rows["tm_event_history"]:
        past.setdefault(h["event_id"], []).append({"at": h["at"], "action": h["action"], "actor": h["actor"], "details": json.loads(h["details_json"])})
    events = [json.loads(e["doc_json"]) | {"history": past.get(e["event_id"], [])} for e in rows["tm_events"]]
    w = intelligence.weights(c)
    for relate in (False, True):        # all positions first, then the connections between them
        for ev in events:
            if not relate:
                intelligence.index_event(c, ev, w, relate=False)
            elif ev.get("bbox"):
                intelligence.relate_event(c, ev)
    ids = json.dumps([e["event_id"] for e in events])
    c.execute("DELETE FROM gp_relations WHERE a IN (SELECT value FROM json_each(?)) AND b IN (SELECT value FROM json_each(?))", (ids, ids))
    c.executemany("INSERT INTO gp_relations(a, b, kind, distance_m, days, overlap) VALUES (?,?,?,?,?,?)", inside)


@contextmanager
def _both(a: str | None, b: str | None):
    """No analysis may link changes in either project meanwhile. Always in the same order, so two transfers in opposite directions cannot block each other."""
    first, second = sorted((a, b), key=lambda p: p or "")
    with projects.use(first), event_store.lock("linking"), projects.use(second), event_store.lock("linking"):
        yield


def transfer(roi_id: str, src: str | None, dst: str | None, by: str, *, move: bool = False) -> dict[str, Any]:
    """Copies an area with its analyses, changes, their full history, reports and files. With `move` the source is removed, after the copy was read back and is equal."""
    src, dst = (None if p == projects.SHARED else p for p in (src, dst))
    if src == dst:
        raise ProjectError("Choose another project.")
    with _both(src, dst), projects.use(src):
        with event_store._connect() as c:
            rows = _area(c, roi_id)
            inside = _inside(c, [e["event_id"] for e in rows["tm_events"]])
        if not rows["tm_rois"]:
            raise ProjectError("This area is not stored in the project.")
        if any(j["status"] in ACTIVE for j in rows["tm_jobs"]):
            raise ProjectError("An analysis of this area is still running. Wait until it has finished, or cancel it.")
        mine, folders = _sum(rows), [j["job_id"] for j in rows["tm_jobs"] if _RUN.match(j["job_id"]) and (_runs(src) / j["job_id"]).is_dir()]
        ids = [e["event_id"] for e in rows["tm_events"]]
        with projects.use(dst):
            with event_store._connect() as c:
                there = _area(c, roi_id)
                taken = c.execute("SELECT COUNT(*) FROM tm_events WHERE event_id IN (SELECT value FROM json_each(?))", (json.dumps(ids),)).fetchone()[0]
            if (there["tm_rois"] or taken) and not (move and _sum(there) == mine):       # equal: an earlier move stopped before the last step and goes on here
                raise ProjectError("The other project already has this area.")
            if not there["tm_rois"]:
                for j in folders:
                    a, b = _runs(src) / j, _runs(dst) / j
                    shutil.copytree(a, b, dirs_exist_ok=True)
                with event_store._connect() as c:           # one transaction: everything or nothing
                    c.begin_write()
                    for t in COPIED:
                        for r in rows[t]:
                            c.execute(f"INSERT INTO {t}({', '.join(r)}) VALUES ({','.join('?' * len(r))})", tuple(r.values()))
                    _index(rows, inside, c)
                    c.execute("INSERT INTO gp_transfers(at, username, direction, other_project, doc_json) VALUES (?,?,?,?,?)", (_iso(_now()), by, "in", src or projects.SHARED, json.dumps({"roi_id": roi_id, "moved": move})))
            with event_store._connect() as c:
                back, links = _area(c, roi_id), _inside(c, ids)
            wrong = [t for t, h in _sum(back).items() if h != mine[t]] + ([] if links == inside else ["connections"]) + [f"files of {j}" for j in folders if _files(_runs(src) / j) != _files(_runs(dst) / j)]
            if wrong:
                _take_out(roi_id, rows, folders, dst)
                raise RuntimeError(f"The copy of {roi_id} differed from the original in {', '.join(wrong)} and was taken back.")
            for ev in event_store.list_change_events(roi_id=roi_id, with_history=True, limit=1_000_000):
                rag.index_event(ev)
            for r in event_store.list_runs(roi_id, limit=1_000_000):
                rag.index_run(r)
        if move:
            _take_out(roi_id, rows, folders, src)
        with event_store._connect() as c:
            c.execute("INSERT INTO gp_transfers(at, username, direction, other_project, doc_json) VALUES (?,?,?,?,?)", (_iso(_now()), by, "out", dst or projects.SHARED, json.dumps({"roi_id": roi_id, "moved": move})))
    return {"roi_id": roi_id, "moved": move, "analyses": len(rows["tm_runs"]), "events": len(ids), "history_entries": len(rows["tm_event_history"]), "reports": len(rows["gp_reports"]), "folders": len(folders)}


def _take_out(roi_id: str, rows: dict[str, list[dict]], folders: list[str], pid: str | None) -> None:
    with projects.use(pid):
        with event_store._connect() as c:
            c.begin_write()
            near = {x for e in rows["tm_events"] for r in c.execute("SELECT a, b FROM gp_relations WHERE a=? OR b=?", (e["event_id"],) * 2) for x in (r["a"], r["b"])} - {e["event_id"] for e in rows["tm_events"]}
            for e in rows["tm_events"]:
                c.execute("DELETE FROM tm_event_history WHERE event_id=?", (e["event_id"],))
                c.execute("DELETE FROM tm_events WHERE event_id=?", (e["event_id"],))         # its index, detections and connections go with it
                c.execute("DELETE FROM gp_documents WHERE kind='event' AND ref_id=?", (e["event_id"],))
            for r in rows["tm_runs"]:
                c.execute("DELETE FROM gp_documents WHERE kind='analysis' AND ref_id=?", (r["run_id"],))
                c.execute("DELETE FROM gp_run_events WHERE run_id=?", (r["run_id"],))
                c.execute("DELETE FROM tm_runs WHERE run_id=?", (r["run_id"],))
            for r in rows["gp_reports"]:
                c.execute("DELETE FROM gp_reports WHERE report_id=?", (r["report_id"],))
            for j in rows["tm_jobs"]:
                c.execute("DELETE FROM tm_jobs WHERE job_id=?", (j["job_id"],))
            c.execute("DELETE FROM tm_rois WHERE roi_id=?", (roi_id,))
            for eid in near:            # neighbours that stay choose their nearest events again
                r = c.execute("SELECT doc_json FROM tm_events WHERE event_id=?", (eid,)).fetchone()
                if r:
                    intelligence.relate_event(c, json.loads(r[0]))
            rag._changed(c)
            c.execute("INSERT INTO tm_meta(key, value) VALUES ('events_version', '1') ON CONFLICT(key) DO UPDATE SET value=CAST(tm_meta.value AS INTEGER)+1")
        for j in folders:
            shutil.rmtree(_runs(pid) / j, ignore_errors=True)


# ---------------------------------------------------------------- export

TABLES = ("tm_rois", "tm_runs", "tm_events", "tm_event_history", "gp_relations", "gp_monitors", "gp_monitor_runs", "gp_reports", "gp_documents")
NOTE = "One JSON object per line. events.geojson opens in QGIS and other map programs. Coordinates are WGS84 longitude and latitude."


def export(pid: str | None, target: Path, *, files: bool = True) -> dict[str, int]:
    """Writes everything a project stores into one ZIP file with open formats."""
    counts = {}
    with projects.use(pid), zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED, compresslevel=5) as z:
        for t in TABLES:
            n = 0
            with event_store._connect() as c, z.open(f"tables/{t.split('_', 1)[1]}.jsonl", "w") as out:
                for r in c.execute(f"SELECT * FROM {t}"):
                    out.write((json.dumps({k: v for k, v in dict(r).items() if k not in ("embedding", "geom", "search")}, default=str) + "\n").encode())
                    n += 1
            counts[t.split("_", 1)[1]] = n
        events, off = [], 0
        while batch := event_store.list_change_events(limit=500, offset=off):
            events += event_store.events_to_geojson(batch)["features"]
            off += 500
        z.writestr("events.geojson", json.dumps({"type": "FeatureCollection", "features": events}, default=str))
        n = 0
        for f in sorted(_runs(pid).rglob("*")) if files else ():
            if f.is_file() and not f.is_symlink():
                z.write(f, f"runs/{f.relative_to(_runs(pid))}", zipfile.ZIP_STORED if f.suffix in (".png", ".npz", ".pdf", ".gif", ".zip") else zipfile.ZIP_DEFLATED)
                n += 1
        counts["files"] = n
        z.writestr("README.json", json.dumps({"made_by": "GeoPulse", "at": _iso(_now()), "project": pid or projects.SHARED, "counts": counts, "note": NOTE}, indent=1))
    return counts
