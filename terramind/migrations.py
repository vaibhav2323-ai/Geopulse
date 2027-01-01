"""Ordered database migrations. `apply(conn)` runs every step newer than the stored schema version, one transaction per step;
a step is never edited after release, a new one is added. Version 2 is the v0.6.0 schema, created by `base`. The steps are written for SQLite;
`db.ddl` turns them into PostgreSQL and `db.EXTRA` adds what only PostgreSQL needs."""
from __future__ import annotations

from datetime import datetime, timezone
import sqlite3

from . import db

V2 = """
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
);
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
"""

V3 = """
CREATE TABLE gp_users (
    user_id TEXT PRIMARY KEY, username TEXT NOT NULL UNIQUE COLLATE NOCASE, password_hash TEXT NOT NULL,
    role TEXT NOT NULL CHECK (role IN ('admin','analyst','viewer')), email TEXT, disabled INTEGER NOT NULL DEFAULT 0,
    failed_logins INTEGER NOT NULL DEFAULT 0, locked_until TEXT, created_at TEXT NOT NULL, last_login_at TEXT);
CREATE TABLE gp_sessions (
    token_hash TEXT PRIMARY KEY, user_id TEXT NOT NULL REFERENCES gp_users(user_id) ON DELETE CASCADE,
    created_at TEXT NOT NULL, expires_at TEXT NOT NULL, user_agent TEXT);
CREATE INDEX idx_gp_sessions_user ON gp_sessions(user_id);
CREATE TABLE gp_audit (
    id INTEGER PRIMARY KEY AUTOINCREMENT, at TEXT NOT NULL, username TEXT, action TEXT NOT NULL, target TEXT, detail_json TEXT);
CREATE INDEX idx_gp_audit_at ON gp_audit(at);

CREATE TABLE gp_monitors (
    monitor_id TEXT PRIMARY KEY, name TEXT NOT NULL, geometry_geojson TEXT NOT NULL, params_json TEXT NOT NULL,
    interval_minutes INTEGER NOT NULL CHECK (interval_minutes >= 1), enabled INTEGER NOT NULL DEFAULT 1,
    notify_json TEXT NOT NULL DEFAULT '{}', next_run_at TEXT NOT NULL, last_run_at TEXT, last_status TEXT,
    last_acquisition TEXT, consecutive_failures INTEGER NOT NULL DEFAULT 0, created_by TEXT, created_at TEXT NOT NULL, updated_at TEXT NOT NULL);
CREATE INDEX idx_gp_monitors_due ON gp_monitors(enabled, next_run_at);
CREATE TABLE gp_monitor_runs (
    run_id TEXT PRIMARY KEY, monitor_id TEXT NOT NULL REFERENCES gp_monitors(monitor_id) ON DELETE CASCADE,
    trigger TEXT NOT NULL, status TEXT NOT NULL, scheduled_for TEXT, started_at TEXT, finished_at TEXT,
    checked_from TEXT, new_observations INTEGER, detections INTEGER, events_created INTEGER, events_updated INTEGER,
    investigation_id TEXT, message TEXT, log_json TEXT NOT NULL DEFAULT '[]', error_json TEXT);
CREATE INDEX idx_gp_monitor_runs ON gp_monitor_runs(monitor_id, started_at);
CREATE TABLE gp_notifications (
    id INTEGER PRIMARY KEY AUTOINCREMENT, created_at TEXT NOT NULL, username TEXT, kind TEXT NOT NULL, title TEXT NOT NULL,
    body TEXT NOT NULL, link TEXT, monitor_id TEXT, read_at TEXT, delivery_json TEXT NOT NULL DEFAULT '{}');
CREATE INDEX idx_gp_notifications_user ON gp_notifications(username, read_at);

CREATE TABLE gp_documents (
    doc_id TEXT PRIMARY KEY, kind TEXT NOT NULL, ref_id TEXT, title TEXT NOT NULL, text TEXT NOT NULL, source TEXT NOT NULL,
    url TEXT, min_lon REAL, min_lat REAL, max_lon REAL, max_lat REAL, date_start TEXT, date_end TEXT,
    content_hash TEXT NOT NULL, embed_model TEXT, embedding BLOB, added_by TEXT, created_at TEXT NOT NULL);
CREATE INDEX idx_gp_documents_ref ON gp_documents(kind, ref_id);
CREATE VIRTUAL TABLE gp_documents_fts USING fts5(title, text, content='gp_documents', content_rowid='rowid', tokenize='porter unicode61');
CREATE TRIGGER gp_documents_ai AFTER INSERT ON gp_documents BEGIN
    INSERT INTO gp_documents_fts(rowid, title, text) VALUES (new.rowid, new.title, new.text); END;
CREATE TRIGGER gp_documents_ad AFTER DELETE ON gp_documents BEGIN
    INSERT INTO gp_documents_fts(gp_documents_fts, rowid, title, text) VALUES ('delete', old.rowid, old.title, old.text); END;
CREATE TRIGGER gp_documents_au AFTER UPDATE OF title, text ON gp_documents BEGIN
    INSERT INTO gp_documents_fts(gp_documents_fts, rowid, title, text) VALUES ('delete', old.rowid, old.title, old.text);
    INSERT INTO gp_documents_fts(rowid, title, text) VALUES (new.rowid, new.title, new.text); END;

CREATE TABLE gp_reports (
    report_id TEXT PRIMARY KEY, kind TEXT NOT NULL, ref_id TEXT, title TEXT NOT NULL, status TEXT NOT NULL,
    question TEXT, doc_json TEXT NOT NULL DEFAULT '{}', job_id TEXT, created_by TEXT, created_at TEXT NOT NULL, updated_at TEXT NOT NULL);
CREATE INDEX idx_gp_reports_ref ON gp_reports(kind, ref_id);

ALTER TABLE tm_jobs ADD COLUMN parent_id TEXT;
ALTER TABLE tm_jobs ADD COLUMN worker TEXT;
ALTER TABLE tm_jobs ADD COLUMN heartbeat_at TEXT;
ALTER TABLE tm_jobs ADD COLUMN attempts INTEGER NOT NULL DEFAULT 0;
ALTER TABLE tm_jobs ADD COLUMN created_by TEXT;
CREATE INDEX idx_tm_jobs_queue ON tm_jobs(status, created_at);
CREATE INDEX idx_tm_jobs_parent ON tm_jobs(parent_id);

CREATE VIRTUAL TABLE tm_events_rtree USING rtree(id, min_lon, max_lon, min_lat, max_lat);
INSERT INTO tm_events_rtree SELECT rowid, min_lon, max_lon, min_lat, max_lat FROM tm_events WHERE min_lon IS NOT NULL;
CREATE TRIGGER tm_events_rt_ai AFTER INSERT ON tm_events WHEN new.min_lon IS NOT NULL BEGIN
    DELETE FROM tm_events_rtree WHERE id = new.rowid;
    INSERT INTO tm_events_rtree VALUES (new.rowid, new.min_lon, new.max_lon, new.min_lat, new.max_lat); END;
CREATE TRIGGER tm_events_rt_au AFTER UPDATE OF min_lon, max_lon, min_lat, max_lat ON tm_events WHEN new.min_lon IS NOT NULL BEGIN
    DELETE FROM tm_events_rtree WHERE id = new.rowid;
    INSERT INTO tm_events_rtree VALUES (new.rowid, new.min_lon, new.max_lon, new.min_lat, new.max_lat); END;
CREATE TRIGGER tm_events_rt_ad AFTER DELETE ON tm_events BEGIN DELETE FROM tm_events_rtree WHERE id = old.rowid; END;
"""

# Version 4: small rows for the map, for exact questions and for ranking, so that nothing has to read the large event documents.
# gp_event_index.id is the rowid of tm_events, the same key as in the R-tree. `intelligence.rebuild` fills the tables for old events.
V4 = """
CREATE TABLE gp_event_index (
    id INTEGER PRIMARY KEY, event_id TEXT NOT NULL UNIQUE, category TEXT NOT NULL, family TEXT NOT NULL, roi_id TEXT, state TEXT NOT NULL, review TEXT NOT NULL,
    lon REAL NOT NULL, lat REAL NOT NULL, mx REAL NOT NULL, my REAL NOT NULL, first TEXT, last TEXT, area REAL NOT NULL, evidence REAL NOT NULL,
    dates INTEGER NOT NULL, span_days INTEGER NOT NULL, detectors INTEGER NOT NULL, episodes INTEGER NOT NULL, open_water INTEGER NOT NULL DEFAULT 0, priority REAL NOT NULL);
CREATE INDEX idx_gp_event_index_priority ON gp_event_index(priority DESC);
CREATE INDEX idx_gp_event_index_last ON gp_event_index(last);
CREATE TABLE gp_run_events (run_id TEXT NOT NULL, event_id TEXT NOT NULL, PRIMARY KEY (run_id, event_id)) WITHOUT ROWID;
CREATE TABLE gp_detections (
    event_id TEXT NOT NULL, detection_id TEXT NOT NULL, detector TEXT NOT NULL, category TEXT NOT NULL, before TEXT NOT NULL, after TEXT NOT NULL, area REAL NOT NULL, delta REAL,
    PRIMARY KEY (event_id, detection_id)) WITHOUT ROWID;
CREATE TABLE gp_relations (
    a TEXT NOT NULL, b TEXT NOT NULL, kind TEXT NOT NULL, distance_m REAL, days INTEGER, overlap REAL, PRIMARY KEY (a, kind, b)) WITHOUT ROWID;
CREATE INDEX idx_gp_relations_b ON gp_relations(b);
CREATE TRIGGER gp_event_index_ad AFTER DELETE ON tm_events BEGIN
    DELETE FROM gp_event_index WHERE id = old.rowid; DELETE FROM gp_run_events WHERE event_id = old.event_id;
    DELETE FROM gp_detections WHERE event_id = old.event_id; DELETE FROM gp_relations WHERE a = old.event_id OR b = old.event_id; END;
ALTER TABLE gp_documents ADD COLUMN rev INTEGER NOT NULL DEFAULT 0;
CREATE INDEX idx_gp_documents_rev ON gp_documents(rev);
CREATE INDEX idx_gp_documents_unembedded ON gp_documents(kind) WHERE embedding IS NULL;
CREATE INDEX idx_tm_events_last ON tm_events(last_observed_at DESC, event_id);
"""

V5 = """
CREATE TABLE gp_threads (
    thread_id TEXT PRIMARY KEY, username TEXT NOT NULL, title TEXT NOT NULL, context_json TEXT NOT NULL DEFAULT '{}', created_at TEXT NOT NULL, updated_at TEXT NOT NULL);
CREATE INDEX idx_gp_threads_user ON gp_threads(username, updated_at DESC);
CREATE TABLE gp_messages (
    id INTEGER PRIMARY KEY AUTOINCREMENT, thread_id TEXT NOT NULL REFERENCES gp_threads(thread_id) ON DELETE CASCADE, role TEXT NOT NULL,
    text TEXT NOT NULL, status TEXT NOT NULL, doc_json TEXT NOT NULL DEFAULT '{}', created_at TEXT NOT NULL);
CREATE INDEX idx_gp_messages_thread ON gp_messages(thread_id, id);
"""

V6 = """
CREATE TABLE gp_suggestions (
    id TEXT PRIMARY KEY, kind TEXT NOT NULL, score REAL NOT NULL, doc_json TEXT NOT NULL, state TEXT NOT NULL DEFAULT 'open', first_seen TEXT NOT NULL, last_seen TEXT NOT NULL);
CREATE INDEX idx_gp_suggestions_open ON gp_suggestions(state, score DESC);
"""

V7 = """
CREATE TABLE gp_projects (
    project_id TEXT PRIMARY KEY, name TEXT NOT NULL, description TEXT NOT NULL DEFAULT '', owner_id TEXT NOT NULL REFERENCES gp_users(user_id),
    created_at TEXT NOT NULL, archived_at TEXT);
CREATE TABLE gp_project_members (
    project_id TEXT NOT NULL REFERENCES gp_projects(project_id) ON DELETE CASCADE, user_id TEXT NOT NULL REFERENCES gp_users(user_id) ON DELETE CASCADE,
    role TEXT NOT NULL CHECK (role IN ('owner','editor','viewer')), added_by TEXT, added_at TEXT NOT NULL, PRIMARY KEY (project_id, user_id));
CREATE INDEX idx_gp_project_members_user ON gp_project_members(user_id);
CREATE TABLE gp_busy_projects (project_id TEXT PRIMARY KEY);
CREATE TABLE gp_invites (
    token_hash TEXT PRIMARY KEY, role TEXT NOT NULL CHECK (role IN ('admin','analyst','viewer')), shared_access INTEGER NOT NULL DEFAULT 1,
    created_by TEXT NOT NULL, created_at TEXT NOT NULL, expires_at TEXT NOT NULL, used_by TEXT, used_at TEXT);
CREATE TABLE gp_errors (
    id INTEGER PRIMARY KEY AUTOINCREMENT, at TEXT NOT NULL, request_id TEXT, method TEXT, path TEXT, kind TEXT NOT NULL, detail TEXT NOT NULL, username TEXT);
ALTER TABLE gp_sessions ADD COLUMN project_id TEXT;
ALTER TABLE gp_users ADD COLUMN shared_access INTEGER NOT NULL DEFAULT 1;
CREATE INDEX idx_tm_events_area ON tm_events(affected_area_ha DESC, event_id);
"""

# Version 8: a queue that survives restarts without doing work twice, a recycle bin for projects, and the record of moved analyses.
# sort_at is the creation time moved forward by the urgency of the job, so urgent work goes first and nothing waits for ever.
V8 = """
ALTER TABLE tm_jobs ADD COLUMN priority INTEGER NOT NULL DEFAULT 5;
ALTER TABLE tm_jobs ADD COLUMN sort_at TEXT;
ALTER TABLE tm_jobs ADD COLUMN not_before TEXT;
ALTER TABLE tm_jobs ADD COLUMN started_at TEXT;
ALTER TABLE tm_jobs ADD COLUMN dedupe TEXT;
UPDATE tm_jobs SET sort_at=created_at;
CREATE INDEX idx_tm_jobs_next ON tm_jobs(status, sort_at);
CREATE UNIQUE INDEX idx_tm_jobs_dedupe ON tm_jobs(dedupe) WHERE dedupe IS NOT NULL AND status IN ('queued','running');
ALTER TABLE gp_projects ADD COLUMN deleted_at TEXT;
ALTER TABLE gp_projects ADD COLUMN deleted_by TEXT;
CREATE TABLE gp_transfers (
    id INTEGER PRIMARY KEY AUTOINCREMENT, at TEXT NOT NULL, username TEXT, direction TEXT NOT NULL, other_project TEXT NOT NULL, doc_json TEXT NOT NULL);
"""

# Version 9: whether a change stayed, came back or belongs to the yearly cycle, when the image series of the place is long enough (terramind.persistence).
V9 = """
ALTER TABLE gp_event_index ADD COLUMN stays TEXT;
"""

# Version 10: the strength of the evidence (0 weak, 1 some, 2 strong) as sites.confidence counts it, so that the map can show weak changes as possible ones.
# Empty means "not judged yet": sites.settle fills it after every change of an event or of a change on the same ground.
V10 = """
ALTER TABLE gp_event_index ADD COLUMN level INTEGER;
CREATE INDEX idx_gp_event_index_unjudged ON gp_event_index(id) WHERE level IS NULL;
"""

# Version 11: what people decided about a change beside the review: put aside (real or not, it does not matter here) and who should look at it.
V11 = """
CREATE TABLE gp_event_flags (
    event_id TEXT PRIMARY KEY REFERENCES tm_events(event_id) ON DELETE CASCADE, dismissed_at TEXT, dismissed_by TEXT, reason TEXT,
    assigned_to TEXT, assigned_by TEXT, assigned_at TEXT);
CREATE INDEX idx_gp_event_flags_assigned ON gp_event_flags(assigned_to) WHERE assigned_to IS NOT NULL;
"""

# Version 12: when a sign-in was used last, so that one that nobody uses can end.
V12 = """
ALTER TABLE gp_sessions ADD COLUMN last_seen_at TEXT;
"""

MIGRATIONS: list[tuple[int, str]] = [(3, V3), (4, V4), (5, V5), (6, V6), (7, V7), (8, V8), (9, V9), (10, V10), (11, V11), (12, V12)]
LATEST = MIGRATIONS[-1][0]


def _run(conn, version: int, script: str) -> None:
    for stmt in _statements(script):
        stmt = db.ddl(stmt) if conn.dialect == "postgres" else stmt
        if stmt:
            conn.raw.execute(stmt) if conn.dialect == "postgres" else conn.execute(stmt)
    if conn.dialect == "postgres":
        for stmt in db.EXTRA.get(version, ()):
            conn.raw.execute(stmt)


def base(conn) -> None:
    """The tables of version 2. Does nothing when they exist."""
    if conn.dialect == "postgres":
        conn.begin_write()
        if conn.execute("SELECT to_regclass('tm_meta')").fetchone()[0]:
            conn.commit()
            return
    _run(conn, 2, V2)
    conn.execute("INSERT OR IGNORE INTO tm_meta(key, value) VALUES ('db_schema_version', '2')")
    conn.commit()


def current_version(conn) -> int:
    row = conn.execute("SELECT value FROM tm_meta WHERE key='db_schema_version'").fetchone()
    return int(row[0]) if row else 2


# Numbers about the running servers: request limits, live workers, load per minute. They live beside the data (SQLite: a file of their own), because they
# change all the time and must neither slow down nor invalidate the results that are kept for the data.
SIDE = """
CREATE TABLE IF NOT EXISTS gp_limits (key TEXT NOT NULL, slot INTEGER NOT NULL, n INTEGER NOT NULL, PRIMARY KEY (key, slot));
CREATE TABLE IF NOT EXISTS gp_workers (name TEXT PRIMARY KEY, role TEXT NOT NULL, started_at TEXT NOT NULL, heartbeat_at TEXT NOT NULL, doc_json TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS gp_load (minute TEXT NOT NULL, server TEXT NOT NULL, kind TEXT NOT NULL, n INTEGER NOT NULL, errors INTEGER NOT NULL, ms_sum REAL NOT NULL, ms_p95 REAL NOT NULL, PRIMARY KEY (minute, server, kind));
"""


def side(conn) -> None:
    _run(conn, 0, SIDE)
    conn.commit()


def _statements(script: str) -> list[str]:
    out, buf = [], ""
    for line in script.splitlines():
        buf += line + "\n"
        if sqlite3.complete_statement(buf):
            out.append(buf.strip())
            buf = ""
    return out


def apply(conn) -> list[int]:
    done = []
    for version, script in MIGRATIONS:
        if current_version(conn) >= version:
            continue
        conn.commit()
        conn.begin_write()
        try:
            if current_version(conn) < version:  # another process may have migrated while this one waited for the lock
                _run(conn, version, script)
                conn.execute("UPDATE tm_meta SET value=? WHERE key='db_schema_version'", (str(version),))
                conn.execute("INSERT INTO tm_meta(key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                             (f"migrated_to_{version}", datetime.now(timezone.utc).isoformat(timespec="seconds")))
                done.append(version)
            conn.commit()
        except Exception:
            conn.rollback()
            raise
    return done
