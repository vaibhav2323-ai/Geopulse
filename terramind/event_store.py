"""SQLite persistence for Change Events, event history, saved ROIs (watchlist) and analysis runs.

v0.2's `change_events` table and its functions (`init_db`, `save_event`, `list_events`,
`export_event_json`) are preserved. v0.3 adds versioned JSON event documents in `tm_events`
with indexed columns (state, category, dates, bbox) for filtering.

PostGIS migration path: `tm_events.geometry_geojson` -> `geometry(MultiPolygon, 4326)` with a
GiST index; bbox columns become unnecessary; `doc_json` -> JSONB. See docs/ARCHITECTURE.md.
"""
from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path
import sqlite3
import uuid

DB_PATH = Path(__file__).resolve().parents[1] / "data" / "events.sqlite"


def _connect():
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def init_db() -> None:
    with _connect() as conn:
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
        """)
        conn.execute("INSERT OR IGNORE INTO tm_meta(key, value) VALUES ('db_schema_version', '2')")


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


def list_change_events(roi_id: str | None = None, state: str | None = None, *, include_resolved: bool = True,
                       bbox: tuple[float, float, float, float] | None = None, with_history: bool = False,
                       limit: int = 1000) -> list[dict]:
    sql = "SELECT event_id, doc_json FROM tm_events WHERE 1=1"
    args: list = []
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
        sql += " AND max_lon >= ? AND min_lon <= ? AND max_lat >= ? AND min_lat <= ?"
        args += [west, east, south, north]
    sql += " ORDER BY last_observed_at DESC, event_id LIMIT ?"
    args.append(limit)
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
    out = []
    for r in rows:
        d = dict(r)
        d["geometry"] = json.loads(d.pop("geometry_geojson"))
        d["watch"] = bool(d["watch"])
        out.append(d)
    return out


def find_roi_by_geometry(geometry: dict) -> dict | None:
    target = json.dumps(geometry)
    for roi in list_rois():
        if json.dumps(roi["geometry"]) == target:
            return roi
    return None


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
