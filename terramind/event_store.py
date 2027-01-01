"""SQLite persistence for Change Events, event history, saved ROIs (watchlist) and analysis runs.

v0.2's `change_events` table and its functions (`init_db`, `save_event`, `list_events`,
`export_event_json`) are preserved. v0.3 adds versioned JSON event documents in `tm_events`
with indexed columns (state, category, dates, bbox) for filtering.

PostGIS migration path: `tm_events.geometry_geojson` -> `geometry(MultiPolygon, 4326)` with a
GiST index; bbox columns become unnecessary; `doc_json` -> JSONB. See docs/architecture/DATABASE.md.
"""
from __future__ import annotations

from contextvars import ContextVar
from datetime import datetime, timezone
import json
from pathlib import Path
import sqlite3
import uuid

from . import intelligence, migrations

DB_PATH = Path(__file__).resolve().parents[1] / "data" / "events.sqlite"
# The project whose data this request or job works on. None is the shared workspace. Every private project has its own database file, so
# no query can return another project's rows, whatever its WHERE clause says. Set with `projects.use()`.
PROJECT: ContextVar[str | None] = ContextVar("geopulse_project", default=None)


class _Connection(sqlite3.Connection):
    """`with conn:` commits or rolls back (as in sqlite3) and also closes, so worker processes do not collect open files."""

    def __exit__(self, *exc):
        try:
            return super().__exit__(*exc)
        finally:
            self.close()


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
    return _connect(DB_PATH)


def _connect(path: Path | None = None):
    path = path or db_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, timeout=30, factory=_Connection)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA synchronous = NORMAL")
    return conn


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def init_db() -> None:
    with _connect() as conn:
        conn.execute("PRAGMA journal_mode = WAL")  # readers never block the writer (API and workers share the file)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS change_events (
                event_id TEXT PRIMARY KEY,
                created_at TEXT NOT NULL,
                roi_name TEXT NOT NULL,
                roi_geometry TEXT NOT NULL,
                period_start TEXT NOT NULL,
                period_end TEXT NOT NULL,
                before_item_id TEXT NOT NULL,
                after_item_id TEXT NOT NULL,
                before_observation_date TEXT NOT NULL,
                after_observation_date TEXT NOT NULL,
                before_cloud_pct REAL,
                after_cloud_pct REAL,
                signal_threshold REAL,
                analysis_mode TEXT NOT NULL,
                changed_pixel_pct REAL,
                estimated_area_ha REAL,
                mean_abs_ndvi_change REAL,
                assessment_note TEXT NOT NULL,
                status TEXT NOT NULL
            )
        """)
        conn.executescript("""
            CREATE TABLE IF NOT EXISTS tm_rois (
                roi_id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                geometry_geojson TEXT NOT NULL,
                created_at TEXT NOT NULL,
                watch INTEGER NOT NULL DEFAULT 0,
                collection TEXT,
                max_cloud REAL,
                last_checked_at TEXT,
                last_seen_acquisition TEXT,
                notes TEXT
            );
            CREATE TABLE IF NOT EXISTS tm_events (
                event_id TEXT PRIMARY KEY,
                schema_version TEXT NOT NULL,
                roi_id TEXT,
                roi_name TEXT,
                lifecycle_state TEXT NOT NULL,
                review_status TEXT NOT NULL,
                change_category TEXT NOT NULL,
                first_observed_at TEXT,
                last_observed_at TEXT,
                affected_area_ha REAL,
                evidence_score REAL,
                min_lon REAL, min_lat REAL, max_lon REAL, max_lat REAL,
                geometry_geojson TEXT,
                doc_json TEXT NOT NULL,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_tm_events_roi ON tm_events(roi_id);
            CREATE INDEX IF NOT EXISTS idx_tm_events_state ON tm_events(lifecycle_state);
            CREATE INDEX IF NOT EXISTS idx_tm_events_bbox ON tm_events(min_lon, max_lon, min_lat, max_lat);
            CREATE TABLE IF NOT EXISTS tm_event_history (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                event_id TEXT NOT NULL,
                at TEXT NOT NULL,
                action TEXT NOT NULL,
                actor TEXT NOT NULL,
                details_json TEXT NOT NULL,
                UNIQUE(event_id, at, action, details_json)
            );
            CREATE TABLE IF NOT EXISTS tm_runs (
                run_id TEXT PRIMARY KEY,
                roi_id TEXT,
                created_at TEXT NOT NULL,
                params_json TEXT NOT NULL,
                observations_json TEXT NOT NULL,
                summary_json TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS tm_meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS tm_jobs (
                job_id TEXT PRIMARY KEY,
                kind TEXT NOT NULL,
                status TEXT NOT NULL,
                progress REAL NOT NULL DEFAULT 0,
                message TEXT,
                params_json TEXT NOT NULL,
                run_id TEXT,
                roi_id TEXT,
                error_json TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                finished_at TEXT
            );
            CREATE INDEX IF NOT EXISTS idx_tm_jobs_created ON tm_jobs(created_at);
        """)
        conn.execute("INSERT OR IGNORE INTO tm_meta(key, value) VALUES ('db_schema_version', '2')")
        if migrations.MIGRATIONS and migrations.current_version(conn) < migrations.LATEST and conn.execute("SELECT EXISTS(SELECT 1 FROM tm_events) OR EXISTS(SELECT 1 FROM tm_jobs)").fetchone()[0]:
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

def upsert_change_event(event: dict) -> None:
    """Insert or update a versioned event document and append any new history entries."""
    bbox = event.get("bbox") or [None, None, None, None]
    doc = {k: v for k, v in event.items() if k != "history"}
    with _connect() as conn:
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
        if migrations.current_version(conn) >= 4:
            intelligence.index_event(conn, event)


def get_event_history(event_id: str) -> list[dict]:
    with _connect() as conn:
        rows = conn.execute("SELECT at, action, actor, details_json FROM tm_event_history WHERE event_id=? ORDER BY id",
                            (event_id,)).fetchall()
    return [{"at": r["at"], "action": r["action"], "actor": r["actor"], "details": json.loads(r["details_json"])} for r in rows]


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
        west, south, east, north = bbox
        # R-tree lookup: stays fast with events from many countries in one database. Boxes are stored in 32 bit and rounded outwards.
        sql += " AND rowid IN (SELECT id FROM tm_events_rtree WHERE max_lon >= ? AND min_lon <= ? AND max_lat >= ? AND min_lat <= ?)"
        args += [west, east, south, north]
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
    out = []
    for r in rows:
        doc = json.loads(r["doc_json"])
        doc["history"] = get_event_history(r["event_id"]) if with_history else []
        out.append(doc)
    return out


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
        conn.execute("INSERT OR REPLACE INTO tm_runs(run_id, roi_id, created_at, params_json, observations_json, summary_json) VALUES (?,?,?,?,?,?)",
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


def create_job(job_id: str, kind: str, params: dict, *, parent_id: str | None = None, created_by: str | None = None) -> dict:
    now = _now()
    with _connect() as conn:
        conn.execute("INSERT INTO tm_jobs(job_id, kind, status, progress, message, params_json, created_at, updated_at, parent_id, created_by) "
                     "VALUES (?,?,?,?,?,?,?,?,?,?)", (job_id, kind, "queued", 0.0, "Waiting to start", json.dumps(params, default=str), now, now, parent_id, created_by))
    _has_work()
    return get_job(job_id)


def _has_work() -> None:
    """Tells the workers, which watch the main database, that this project has jobs."""
    if PROJECT.get() is not None:
        with _connect_main() as conn:
            conn.execute("INSERT OR IGNORE INTO gp_busy_projects(project_id) VALUES (?)", (PROJECT.get(),))


def claim_job(worker: str, kinds: list[str] | None = None) -> dict | None:
    """Take the oldest queued job. The status check inside the UPDATE makes the claim atomic across threads and processes."""
    flt = f" AND kind IN ({','.join('?' * len(kinds))})" if kinds else ""
    with _connect() as conn:
        row = conn.execute(
            f"""UPDATE tm_jobs SET status='running', worker=?, heartbeat_at=?, updated_at=?, attempts=attempts+1, message='Starting'
                WHERE job_id=(SELECT job_id FROM tm_jobs WHERE status='queued'{flt} ORDER BY parent_id IS NOT NULL, created_at, rowid LIMIT 1)
                  AND status='queued' RETURNING *""", (worker, _now(), _now(), *(kinds or []))).fetchone()
    return _job_row(row) if row else None


def heartbeat(worker: str) -> None:
    with _connect() as conn:
        conn.execute("UPDATE tm_jobs SET heartbeat_at=? WHERE worker=? AND status='running'", (_now(), worker))


def recover_stale_jobs(stale_seconds: int = 180, max_attempts: int = 2) -> tuple[int, int]:
    """Jobs whose worker stopped sending heartbeats go back to the queue once, then count as interrupted."""
    limit = datetime.fromtimestamp(datetime.now(timezone.utc).timestamp() - stale_seconds, timezone.utc).isoformat(timespec="seconds")
    with _connect() as conn:
        where = "status='running' AND COALESCE(worker, '')!='children' AND COALESCE(heartbeat_at, updated_at) < ?"
        lost = conn.execute(f"UPDATE tm_jobs SET status='interrupted', finished_at=?, updated_at=?, message='The worker stopped before this job finished. Run it again.' "
                            f"WHERE {where} AND attempts >= ?", (_now(), _now(), limit, max_attempts)).rowcount
        again = conn.execute(f"UPDATE tm_jobs SET status='queued', worker=NULL, updated_at=?, message='The worker stopped; the job was queued again' "
                             f"WHERE {where}", (_now(), limit)).rowcount
        conn.execute("UPDATE gp_reports SET status='failed', updated_at=? WHERE status='running' AND job_id IN (SELECT job_id FROM tm_jobs WHERE status='interrupted')", (_now(),))
    return again, lost


def child_jobs(parent_id: str) -> list[dict]:
    with _connect() as conn:
        return [_job_row(r) for r in conn.execute("SELECT * FROM tm_jobs WHERE parent_id=? ORDER BY created_at, rowid", (parent_id,)).fetchall()]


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
    with _connect() as conn:
        conn.execute(f"UPDATE tm_jobs SET {', '.join(sets)} WHERE job_id=?", args)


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
