"""Change Events, event history, saved areas (watchlist), analysis runs and jobs.

Runs on SQLite or on PostgreSQL with PostGIS: `db` hides the difference, `migrations` holds the tables. v0.2's `change_events` table and its
functions (`init_db`, `save_event`, `list_events`, `export_event_json`) are kept. An event is one versioned JSON document in `tm_events`, with
columns (state, category, dates, box) for filtering."""
from __future__ import annotations

from contextlib import contextmanager
from contextvars import ContextVar
from datetime import datetime, timedelta, timezone
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import uuid

from . import db, intelligence, migrations

DB_PATH = Path(__file__).resolve().parents[1] / "data" / "events.sqlite"
# The project whose data this request or job works on. None is the shared workspace. Every private project has its own database file, so
# no query can return another project's rows, whatever its WHERE clause says. Set with `projects.use()`.
PROJECT: ContextVar[str | None] = ContextVar("geopulse_project", default=None)


def db_path() -> Path:
    """Database of the active project."""
    pid = PROJECT.get()
    return DB_PATH if pid is None else project_dir(pid) / "events.sqlite"


def project_dir(pid: str) -> Path:
    if not pid.startswith("PRJ-") or not pid[4:].isalnum():
        raise ValueError("Invalid project id.")
    return DB_PATH.parent / "projects" / pid


def _connect_main():
    """The main database: accounts, sessions, the audit log and the list of projects, whatever project is active."""
    return db.connect(DB_PATH, None)


def _connect():
    """The database of the active project, in SQLite or PostgreSQL (see `db`)."""
    return db.connect(db_path(), PROJECT.get())


def _connect_side():
    """Counters about the running servers, shared by all of them (see `db.connect_side`)."""
    return db.connect_side(DB_PATH)


def lock(name: str, *, wait: bool = True):
    """`with lock("linking"):` runs in one place at a time within the active project, over all processes and servers."""
    return db.lock(name, db_path(), PROJECT.get(), wait=wait)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def init_db() -> None:
    """Creates or migrates the tables of the active project. Safe to repeat and to run in several processes at once."""
    if db.postgres():
        db.create_schema(PROJECT.get())
    with _connect() as conn:
        if conn.dialect == "sqlite":
            conn.execute("PRAGMA journal_mode = WAL")  # readers never block the writer (API and workers share the file)
        migrations.base(conn)
        if conn.dialect == "sqlite" and migrations.current_version(conn) < migrations.LATEST and conn.execute("SELECT EXISTS(SELECT 1 FROM tm_events) OR EXISTS(SELECT 1 FROM tm_jobs)").fetchone()[0]:
            conn.commit()
            copy = Path(f"{db_path()}.before_v{migrations.LATEST}")
            if not copy.exists():  # a filled database is copied once before its schema changes
                with sqlite3.connect(copy) as dst:
                    conn.backup(dst)
        migrations.apply(conn)
        ready = migrations.current_version(conn) >= 4
    if ready:
        intelligence.rebuild(only_missing=True)


# ---------------------------------------------------------------- v0.2 legacy API

def save_event(record: dict) -> str:
    event_id = "TM-" + uuid.uuid4().hex[:8].upper()
    values = {"event_id": event_id, "created_at": _now(), **record}
    columns = ", ".join(values.keys())
    placeholders = ", ".join(["?"] * len(values))
    with _connect() as conn:
        conn.execute(f"INSERT INTO change_events ({columns}) VALUES ({placeholders})", list(values.values()))
    return event_id


def list_events(limit: int = 100) -> list[dict]:
    with _connect() as conn:
        rows = conn.execute("SELECT * FROM change_events ORDER BY created_at DESC LIMIT ?", (limit,)).fetchall()
    return [dict(row) for row in rows]


def export_event_json(record: dict) -> str:
    return json.dumps(record, indent=2, default=str)


# ---------------------------------------------------------------- v0.3 event documents

BATCH = 100         # events saved in one transaction. Others wait at most a fraction of a second to write


def upsert_change_event(event: dict) -> None:
    """Insert or update a versioned event document and append any new history entries."""
    upsert_change_events([event])


def upsert_change_events(events: list[dict]) -> None:
    """The same for many events. One transaction for each holds many of them, because closing a transaction takes longer than saving an event."""
    for i in range(0, len(events), BATCH):
        with _connect() as conn:
            conn.begin_write()      # the index and the relations of neighbours are read and written below, so events are saved one after the other
            indexed = migrations.current_version(conn) >= 4
            w = intelligence.weights(conn) if indexed else None
            for ev in events[i:i + BATCH]:
                _save_event(conn, ev, indexed, w)


def _save_event(conn, event: dict, indexed: bool, w: dict | None) -> None:
    bbox = event.get("bbox") or [None, None, None, None]
    doc = {k: v for k, v in event.items() if k != "history"}
    conn.execute(
        """INSERT INTO tm_events(event_id, schema_version, roi_id, roi_name, lifecycle_state, review_status,
               change_category, first_observed_at, last_observed_at, affected_area_ha, evidence_score,
               min_lon, min_lat, max_lon, max_lat, geometry_geojson, doc_json, created_at, updated_at)
           VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
           ON CONFLICT(event_id) DO UPDATE SET
               schema_version=excluded.schema_version, roi_id=excluded.roi_id, roi_name=excluded.roi_name,
               lifecycle_state=excluded.lifecycle_state, review_status=excluded.review_status,
               change_category=excluded.change_category, first_observed_at=excluded.first_observed_at,
               last_observed_at=excluded.last_observed_at, affected_area_ha=excluded.affected_area_ha,
               evidence_score=excluded.evidence_score, min_lon=excluded.min_lon, min_lat=excluded.min_lat,
               max_lon=excluded.max_lon, max_lat=excluded.max_lat, geometry_geojson=excluded.geometry_geojson,
               doc_json=excluded.doc_json, updated_at=excluded.updated_at""",
        (
            event["event_id"], event["schema_version"], event.get("roi_id"), event.get("roi_name"),
            event["lifecycle_state"], event["review_status"], event["change_category"],
            event.get("first_observed_at"), event.get("last_observed_at"), event.get("affected_area_ha"),
            (event.get("confidence") or {}).get("evidence_score"),
            bbox[0], bbox[1], bbox[2], bbox[3],
            json.dumps(event.get("geometry")), json.dumps(doc, default=str),
            event.get("created_at") or _now(), event.get("updated_at") or _now(),
        ),
    )
    for entry in event.get("history", []):
        conn.execute(
            "INSERT OR IGNORE INTO tm_event_history(event_id, at, action, actor, details_json) VALUES (?,?,?,?,?)",
            (event["event_id"], entry["at"], entry["action"], entry.get("actor", "system"),
             json.dumps(entry.get("details", {}), sort_keys=True, default=str)),
        )
    if indexed:
        intelligence.index_event(conn, event, w)


def get_event_history(event_id: str) -> list[dict]:
    with _connect() as conn:
        rows = conn.execute("SELECT at, action, actor, details_json FROM tm_event_history WHERE event_id=? ORDER BY id",
                            (event_id,)).fetchall()
    return [{"at": r["at"], "action": r["action"], "actor": r["actor"], "details": json.loads(r["details_json"])} for r in rows]


def _histories(ids: list[str]) -> dict[str, list[dict]]:
    """The history of many events in one query."""
    out: dict[str, list[dict]] = {}
    with _connect() as conn:
        for r in conn.execute("SELECT event_id, at, action, actor, details_json FROM tm_event_history WHERE event_id IN (SELECT value FROM json_each(?)) ORDER BY id", (json.dumps(ids),)):
            out.setdefault(r["event_id"], []).append({"at": r["at"], "action": r["action"], "actor": r["actor"], "details": json.loads(r["details_json"])})
    return out


def get_change_event(event_id: str, with_history: bool = True) -> dict | None:
    with _connect() as conn:
        row = conn.execute("SELECT doc_json FROM tm_events WHERE event_id=?", (event_id,)).fetchone()
    if not row:
        return None
    doc = json.loads(row["doc_json"])
    doc["history"] = get_event_history(event_id) if with_history else []
    return doc


def get_change_events(ids: list[str]) -> dict[str, dict]:
    """Many events in one query, without their history."""
    with _connect() as conn:
        rows = conn.execute("SELECT event_id, doc_json FROM tm_events WHERE event_id IN (SELECT value FROM json_each(?))", (json.dumps(ids),)).fetchall()
    return {r["event_id"]: json.loads(r["doc_json"]) | {"history": []} for r in rows}


def _event_filters(roi_id, state, include_resolved, bbox, category=None, review_status=None, run_id=None):
    sql = " WHERE 1=1"
    args: list = []
    if category:
        sql += " AND change_category=?"
        args.append(category)
    if review_status:
        sql += " AND review_status=?"
        args.append(review_status)
    if run_id:
        sql += " AND event_id IN (SELECT event_id FROM gp_run_events WHERE run_id=?)"  # events touched by a run
        args.append(run_id)
    if roi_id:
        sql += " AND roi_id=?"
        args.append(roi_id)
    if state:
        sql += " AND lifecycle_state=?"
        args.append(state)
    if not include_resolved:
        sql += " AND lifecycle_state != 'resolved'"
    if bbox:
        q, a = db.in_box("rowid", bbox)      # stays fast with events from many countries in one database
        sql += " AND " + q
        args += a
    return sql, args


def count_change_events(roi_id: str | None = None, state: str | None = None, *, include_resolved: bool = True,
                        bbox: tuple[float, float, float, float] | None = None, category: str | None = None,
                        review_status: str | None = None, run_id: str | None = None) -> int:
    """v0.5.0: number of events matching the same filters as `list_change_events` (for API pagination)."""
    where, args = _event_filters(roi_id, state, include_resolved, bbox, category, review_status, run_id)
    with _connect() as conn:
        return int(conn.execute("SELECT COUNT(*) FROM tm_events" + where, args).fetchone()[0])


def list_change_events(roi_id: str | None = None, state: str | None = None, *, include_resolved: bool = True,
                       bbox: tuple[float, float, float, float] | None = None, with_history: bool = False,
                       limit: int = 1000, offset: int = 0, category: str | None = None,
                       review_status: str | None = None, run_id: str | None = None) -> list[dict]:
    where, args = _event_filters(roi_id, state, include_resolved, bbox, category, review_status, run_id)
    sql = "SELECT event_id, doc_json FROM tm_events" + where
    sql += " ORDER BY last_observed_at DESC, event_id LIMIT ? OFFSET ?"
    args += [limit, max(0, offset)]
    with _connect() as conn:
        rows = conn.execute(sql, args).fetchall()
    past = _histories([r["event_id"] for r in rows]) if with_history else {}
    return [json.loads(r["doc_json"]) | {"history": past.get(r["event_id"], [])} for r in rows]


def load_events_for_association(roi_id: str | None, bbox: tuple[float, float, float, float] | None) -> list[dict]:
    """Events eligible for association: same ROI (or overlapping bbox), not resolved, with history."""
    events = list_change_events(roi_id=roi_id, include_resolved=False, with_history=True) if roi_id else []
    if bbox:
        seen = {e["event_id"] for e in events}
        for e in list_change_events(bbox=bbox, include_resolved=False, with_history=True):
            if e["event_id"] not in seen:
                events.append(e)
    return events


# ---------------------------------------------------------------- ROIs / watchlist

def save_roi(name: str, geometry: dict, *, watch: bool = False, collection: str | None = None,
             max_cloud: float | None = None, roi_id: str | None = None) -> str:
    roi_id = roi_id or "ROI-" + uuid.uuid4().hex[:8].upper()
    with _connect() as conn:
        conn.execute(
            """INSERT INTO tm_rois(roi_id, name, geometry_geojson, created_at, watch, collection, max_cloud)
               VALUES (?,?,?,?,?,?,?)
               ON CONFLICT(roi_id) DO UPDATE SET name=excluded.name, geometry_geojson=excluded.geometry_geojson,
                   watch=excluded.watch, collection=excluded.collection, max_cloud=excluded.max_cloud""",
            (roi_id, name, json.dumps(geometry), _now(), int(watch), collection, max_cloud),
        )
    return roi_id


def list_rois(watch_only: bool = False) -> list[dict]:
    sql = "SELECT * FROM tm_rois" + (" WHERE watch=1" if watch_only else "") + " ORDER BY created_at DESC"
    with _connect() as conn:
        rows = conn.execute(sql).fetchall()
    return [_roi_row(r) for r in rows]


def _roi_row(r) -> dict:
    d = dict(r)
    d["geometry"] = json.loads(d.pop("geometry_geojson"))
    d["watch"] = bool(d["watch"])
    return d


def find_roi_by_geometry(geometry: dict) -> dict | None:
    with _connect() as conn:
        r = conn.execute("SELECT * FROM tm_rois WHERE geometry_geojson=? ORDER BY created_at DESC LIMIT 1", (json.dumps(geometry),)).fetchone()
    return _roi_row(r) if r else None


def mark_roi_checked(roi_id: str, last_seen_acquisition: str | None) -> None:
    with _connect() as conn:
        conn.execute("UPDATE tm_rois SET last_checked_at=?, last_seen_acquisition=COALESCE(?, last_seen_acquisition) WHERE roi_id=?",
                     (_now(), last_seen_acquisition, roi_id))


# ---------------------------------------------------------------- analysis runs (provenance)

def save_run(run_id: str, roi_id: str | None, params: dict, observations: list[dict], summary: dict) -> None:
    with _connect() as conn:
        conn.execute("INSERT INTO tm_runs(run_id, roi_id, created_at, params_json, observations_json, summary_json) VALUES (?,?,?,?,?,?) ON CONFLICT(run_id) DO UPDATE SET "
                     "roi_id=excluded.roi_id, created_at=excluded.created_at, params_json=excluded.params_json, observations_json=excluded.observations_json, summary_json=excluded.summary_json",
                     (run_id, roi_id, _now(), json.dumps(params, default=str), json.dumps(observations, default=str), json.dumps(summary, default=str)))


def list_runs(roi_id: str | None = None, limit: int = 50) -> list[dict]:
    sql = "SELECT * FROM tm_runs" + (" WHERE roi_id=?" if roi_id else "") + " ORDER BY created_at DESC LIMIT ?"
    args = ([roi_id] if roi_id else []) + [limit]
    with _connect() as conn:
        rows = conn.execute(sql, args).fetchall()
    out = []
    for r in rows:
        d = dict(r)
        for k in ("params_json", "observations_json", "summary_json"):
            d[k.replace("_json", "")] = json.loads(d.pop(k))
        out.append(d)
    return out


def events_to_geojson(events: list[dict]) -> dict:
    """FeatureCollection export (one feature per event, properties flattened)."""
    feats = []
    for e in events:
        if not e.get("geometry"):
            continue
        feats.append({
            "type": "Feature",
            "id": e["event_id"],
            "geometry": e["geometry"],
            "properties": {
                "event_id": e["event_id"], "schema_version": e["schema_version"], "roi_name": e.get("roi_name"),
                "change_category": e["change_category"], "category_label": e.get("category_label"),
                "lifecycle_state": e["lifecycle_state"], "review_status": e["review_status"],
                "first_observed_at": e.get("first_observed_at"), "last_observed_at": e.get("last_observed_at"),
                "onset_after": (e.get("onset_window") or {}).get("after"), "onset_before": (e.get("onset_window") or {}).get("before"),
                "affected_area_ha": e.get("affected_area_ha"),
                "evidence_score": (e.get("confidence") or {}).get("evidence_score"),
                "supporting_detections": (e.get("confidence") or {}).get("supporting_detections"),
                "uncertainty_flags": ";".join((e.get("uncertainty") or {}).get("flags", [])),
            },
        })
    return {"type": "FeatureCollection", "features": feats}


# ---------------------------------------------------------------- v0.5.0 asynchronous jobs (FastAPI service layer)

JOB_STATUSES = ["queued", "running", "succeeded", "failed", "interrupted", "cancelled"]


def _job_row(r) -> dict:
    d = dict(r)
    d["params"] = json.loads(d.pop("params_json"))
    err = d.pop("error_json")
    d["error"] = json.loads(err) if err else None
    return d


PRIORITY = {"investigation": 5, "prediction": 5, "area_report": 5, "event_forecast": 6, "explain": 6, "agent": 5, "monitor": 4, "large_area": 7, "index": 1, "area_check": 1, "ask": 8}
TILE_PRIORITY = 2                       # the many parts of a large area let single analyses pass
HEAD_START = timedelta(minutes=10)      # per step of priority: an urgent job overtakes jobs that wait up to this long, older ones still go first
RETRY_AFTER = (60, 300, 900)            # seconds before the next try after a fault that usually passes
ONCE = {"investigation", "prediction", "large_area", "explain", "event_forecast", "index", "area_check"}     # the same request twice gives the same result, so one job is enough
_CLAIM: ContextVar[tuple[str, str] | None] = ContextVar("geopulse_claim", default=None)


class JobLost(RuntimeError):
    """This worker no longer owns the job: it was cancelled, or another worker took it over. Nothing may be written for it any more."""


def _dedupe(kind: str, params: dict, parent_id: str | None) -> str | None:
    if kind not in ONCE or parent_id:
        return None
    p = {k: v for k, v in params.items() if k != "report_id"}
    return hashlib.sha256(json.dumps([kind, p], sort_keys=True, default=str).encode()).hexdigest()


def active_twin(kind: str, params: dict) -> dict | None:
    """A waiting or running job with exactly the same request."""
    key = _dedupe(kind, params, None)
    if key is None:
        return None
    with _connect() as conn:
        r = conn.execute("SELECT * FROM tm_jobs WHERE dedupe=? AND status IN ('queued','running')", (key,)).fetchone()
    return _job_row(r) if r else None


def create_job(job_id: str, kind: str, params: dict, *, parent_id: str | None = None, created_by: str | None = None, status: str = "queued") -> dict:
    """Adds a job. When the same request is already waiting or running, that job is returned instead and nothing is added."""
    now, prio = datetime.now(timezone.utc), TILE_PRIORITY if parent_id else PRIORITY.get(kind, 5)
    sort_at = (now - (prio - 5) * HEAD_START).isoformat(timespec="microseconds")
    now = now.isoformat(timespec="seconds")
    with _connect() as conn:
        added = conn.execute("INSERT OR IGNORE INTO tm_jobs(job_id, kind, status, progress, message, params_json, created_at, updated_at, parent_id, created_by, priority, sort_at, dedupe) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                             (job_id, kind, status, 0.0, "Waiting to start", json.dumps(params, default=str), now, now, parent_id, created_by, prio, sort_at, _dedupe(kind, params, parent_id) if status == "queued" else None)).rowcount
    if not added:
        twin = active_twin(kind, params)
        if twin:
            return twin
        if get_job(job_id):
            raise ValueError(f"The job {job_id} exists already.")
        return create_job(job_id, kind, params, parent_id=parent_id, created_by=created_by, status=status)      # the twin ended in this moment
    _has_work()
    return get_job(job_id)


def _has_work() -> None:
    """Tells the workers, which watch the main database, that this project has jobs."""
    if PROJECT.get() is not None:
        with _connect_main() as conn:
            conn.execute("INSERT OR IGNORE INTO gp_busy_projects(project_id) VALUES (?)", (PROJECT.get(),))


def claim_job(worker: str, kinds: list[str] | None = None) -> dict | None:
    """Take the next queued job. The status check inside the UPDATE makes the claim atomic across threads, processes and servers."""
    flt, now = f" AND kind IN ({','.join('?' * len(kinds))})" if kinds else "", _now()
    with _connect() as conn:
        row = conn.execute(
            f"""UPDATE tm_jobs SET status='running', worker=?, heartbeat_at=?, updated_at=?, started_at=?, not_before=NULL, attempts=attempts+1, message='Starting'
                WHERE job_id=(SELECT job_id FROM tm_jobs WHERE status='queued' AND (not_before IS NULL OR not_before<=?){flt} ORDER BY sort_at, rowid LIMIT 1{db.skip_locked()})
                  AND status='queued' RETURNING *""", (worker, now, now, now, now, *(kinds or []))).fetchone()
    return _job_row(row) if row else None


@contextmanager
def owning(job: dict):
    """Inside, every update of this job only works while this worker still owns it. Otherwise JobLost is raised."""
    t = _CLAIM.set((job["job_id"], job.get("worker")))
    try:
        yield
    finally:
        _CLAIM.reset(t)


def still_mine() -> None:
    """Called before results are stored: a worker that was away for long must not store them a second time."""
    c = _CLAIM.get()
    if c is None:
        return
    with _connect() as conn:
        r = conn.execute("SELECT status, worker FROM tm_jobs WHERE job_id=?", (c[0],)).fetchone()
    if r is None or r["status"] != "running" or r["worker"] != c[1]:
        raise JobLost(c[0])


def give_back(job_id: str, worker: str, message: str, *, seconds: float = 0, used: bool = False) -> bool:
    """A running job returns to the queue, at once or later. `used` counts this try."""
    later = datetime.fromtimestamp(datetime.now(timezone.utc).timestamp() + seconds, timezone.utc).isoformat(timespec="seconds") if seconds else None
    with _connect() as conn:
        n = conn.execute("UPDATE tm_jobs SET status='queued', worker=NULL, heartbeat_at=NULL, not_before=?, updated_at=?, progress=0, message=?, attempts=attempts-? WHERE job_id=? AND worker=? AND status='running'",
                         (later, _now(), message, 0 if used else 1, job_id, worker)).rowcount
    _has_work()
    return n > 0


def heartbeat(worker: str) -> None:
    with _connect() as conn:
        conn.execute("UPDATE tm_jobs SET heartbeat_at=? WHERE worker=? AND status='running'", (_now(), worker))


MAX_ATTEMPTS = 3
STALE_SECONDS = float(os.environ.get("GEOPULSE_STALE_SECONDS", "180"))       # silence after which a worker counts as dead


def recover_stale_jobs(stale_seconds: float | None = None, max_attempts: int = MAX_ATTEMPTS) -> tuple[int, int]:
    """Jobs whose worker stopped sending heartbeats go back to the queue. After `max_attempts` tries they count as interrupted, so that a job that
    brings its worker down cannot do so for ever."""
    limit = datetime.fromtimestamp(datetime.now(timezone.utc).timestamp() - (STALE_SECONDS if stale_seconds is None else stale_seconds), timezone.utc).isoformat(timespec="seconds")
    with _connect() as conn:
        where = "status='running' AND COALESCE(worker, '')!='children' AND COALESCE(heartbeat_at, updated_at) < ?"
        lost = conn.execute(f"UPDATE tm_jobs SET status='interrupted', finished_at=?, updated_at=?, message='The worker stopped during this job {max_attempts} times. Run it again, perhaps with a smaller area.' "
                            f"WHERE {where} AND attempts >= ?", (_now(), _now(), limit, max_attempts)).rowcount
        again = conn.execute(f"UPDATE tm_jobs SET status='queued', worker=NULL, progress=0, updated_at=?, message='The worker stopped; the job was queued again' "
                             f"WHERE {where}", (_now(), limit)).rowcount
        conn.execute("UPDATE gp_reports SET status='failed', updated_at=? WHERE status='running' AND job_id IN (SELECT job_id FROM tm_jobs WHERE status='interrupted')", (_now(),))
    return again, lost


def child_jobs(parent_id: str) -> list[dict]:
    with _connect() as conn:
        return [_job_row(r) for r in conn.execute("SELECT * FROM tm_jobs WHERE parent_id=? ORDER BY created_at, rowid", (parent_id,)).fetchall()]


def retry_children(parent_id: str) -> int:
    """Puts the parts of a large area that ended without a result back into the queue. The finished parts stay as they are."""
    now = _now()
    with _connect() as conn:
        n = conn.execute("UPDATE tm_jobs SET status='queued', progress=0, attempts=0, not_before=NULL, worker=NULL, heartbeat_at=NULL, started_at=NULL, finished_at=NULL, error_json=NULL, message='Waiting for another try', updated_at=? "
                         "WHERE parent_id=? AND status IN ('failed','interrupted','cancelled')", (now, parent_id)).rowcount
        if n:
            conn.execute("UPDATE tm_jobs SET status='running', worker='children', finished_at=NULL, error_json=NULL, message='Trying the missing parts again', updated_at=? WHERE job_id=?", (now, parent_id))
    if n:
        _has_work()
    return n


def active_jobs(username: str | None = None) -> int:
    """Jobs that wait or run; the parts of a large area count as one."""
    with _connect() as conn:
        return int(conn.execute("SELECT COUNT(*) FROM tm_jobs WHERE status IN ('queued','running') AND parent_id IS NULL" + (" AND created_by=?" if username else ""), ([username] if username else [])).fetchone()[0])


def job_counts() -> dict[str, int]:
    with _connect() as conn:
        return {r["status"]: r["n"] for r in conn.execute("SELECT status, COUNT(*) AS n FROM tm_jobs GROUP BY status")}


def cancel_job(job_id: str) -> bool:
    """Queued jobs (and queued children) are cancelled; a running step finishes its current read and then stops."""
    with _connect() as conn:
        n = conn.execute("UPDATE tm_jobs SET status='cancelled', message='Cancelled by the user', finished_at=?, updated_at=? "
                         "WHERE (job_id=? OR parent_id=?) AND status IN ('queued','running')", (_now(), _now(), job_id, job_id)).rowcount
    return n > 0


def update_job(job_id: str, **fields) -> None:
    allowed = {"worker", "status", "progress", "message", "run_id", "roi_id", "error", "finished_at"}
    sets, args = [], []
    for k, v in fields.items():
        if k not in allowed:
            raise ValueError(f"Unknown job field {k}")
        if k == "error":
            sets.append("error_json=?")
            args.append(json.dumps(v, default=str) if v is not None else None)
        else:
            sets.append(f"{k}=?")
            args.append(v)
    sets.append("updated_at=?")
    args.append(_now())
    args.append(job_id)
    claim = _CLAIM.get()
    mine = claim is not None and claim[0] == job_id
    with _connect() as conn:
        n = conn.execute(f"UPDATE tm_jobs SET {', '.join(sets)} WHERE job_id=?" + (" AND worker=? AND status='running'" if mine else ""), args + ([claim[1]] if mine else [])).rowcount
    if mine and not n:
        raise JobLost(job_id)


def get_job(job_id: str) -> dict | None:
    with _connect() as conn:
        row = conn.execute("SELECT * FROM tm_jobs WHERE job_id=?", (job_id,)).fetchone()
    return _job_row(row) if row else None


def list_jobs(kind: str | None = None, limit: int = 50, offset: int = 0) -> list[dict]:
    sql = "SELECT * FROM tm_jobs" + (" WHERE kind=?" if kind else "") + " ORDER BY created_at DESC, job_id LIMIT ? OFFSET ?"
    args = ([kind] if kind else []) + [limit, max(0, offset)]
    with _connect() as conn:
        return [_job_row(r) for r in conn.execute(sql, args).fetchall()]


def count_jobs(kind: str | None = None) -> int:
    with _connect() as conn:
        return int(conn.execute("SELECT COUNT(*) FROM tm_jobs" + (" WHERE kind=?" if kind else ""), ([kind] if kind else [])).fetchone()[0])


def mark_unfinished_jobs_interrupted() -> int:
    """Running jobs without a worker heartbeat (started by v0.6 or synchronously) can never finish: mark them interrupted.
    Queued jobs simply stay queued, and `recover_stale_jobs` handles jobs of workers that died."""
    with _connect() as conn:
        cur = conn.execute("UPDATE tm_jobs SET status='interrupted', message='The server restarted before this job finished. Run it again.', "
                           "updated_at=? WHERE status='running' AND heartbeat_at IS NULL AND COALESCE(worker, '')!='children'", (_now(),))
        return cur.rowcount


def get_run(run_id: str) -> dict | None:
    with _connect() as conn:
        r = conn.execute("SELECT * FROM tm_runs WHERE run_id=?", (run_id,)).fetchone()
    if not r:
        return None
    d = dict(r)
    for k in ("params_json", "observations_json", "summary_json"):
        d[k.replace("_json", "")] = json.loads(d.pop(k))
    return d


def get_roi(roi_id: str) -> dict | None:
    with _connect() as conn:
        r = conn.execute("SELECT * FROM tm_rois WHERE roi_id=?", (roi_id,)).fetchone()
    return _roi_row(r) if r else None
