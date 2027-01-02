"""Totals over the stored Change Events. Every number on the dashboard and in the answers to regional questions is counted here, by the
database, and never by a language model."""
from __future__ import annotations

from datetime import date, timedelta
import json
from typing import Any

from . import event_store, intelligence
from .intelligence import PLAIN, base_name, where_sql

OVERLAP_NOTE = "Areas are added up per event. Events of different kinds can lie on the same ground, so the sum can be larger than the changed ground."


def regions(**flt) -> list[dict[str, Any]]:
    """Analysed areas with their number of events and changed area. The tiles of a large area count as one; an area without a change is listed with 0."""
    sql, a = where_sql(**flt)
    with event_store._connect() as c:
        rows = c.execute("SELECT r.roi_id, r.name, r.geometry_geojson, x.n, x.ha, x.last FROM tm_rois r LEFT JOIN "
                         f"(SELECT i.roi_id, COUNT(*) n, SUM(i.area) ha, MAX(i.last) last FROM gp_event_index i WHERE {sql} GROUP BY 1) x ON x.roi_id=r.roi_id", a).fetchall()
        runs = dict(c.execute("SELECT roi_id, MAX(created_at) FROM tm_runs GROUP BY 1").fetchall())
    out: dict[str, dict] = {}
    for r in rows:
        if r["roi_id"] not in runs and not r["n"]:
            continue        # saved but never analysed: "0 changes" would be wrong
        xy = [p for ring in _rings(json.loads(r["geometry_geojson"])) for p in ring]
        box = [min(p[0] for p in xy), min(p[1] for p in xy), max(p[0] for p in xy), max(p[1] for p in xy)]
        g = out.setdefault(base_name(r["name"]), {"name": base_name(r["name"]), "events": 0, "area_ha": 0.0, "last_observed": None, "analysed_at": None, "bbox": box, "roi_ids": []})
        g["events"] += r["n"] or 0
        g["area_ha"] += r["ha"] or 0.0
        g["last_observed"] = max(filter(None, (g["last_observed"], r["last"])), default=None)
        g["analysed_at"] = max(filter(None, (g["analysed_at"], runs.get(r["roi_id"]))), default=None)
        g["bbox"] = [min(g["bbox"][0], box[0]), min(g["bbox"][1], box[1]), max(g["bbox"][2], box[2]), max(g["bbox"][3], box[3])]
        g["roi_ids"].append(r["roi_id"])
    for g in out.values():
        g["area_ha"] = round(g["area_ha"], 1)
    return sorted(out.values(), key=lambda g: (-g["events"], g["name"]))


def _rings(g: dict) -> list:
    return [g["coordinates"][0]] if g["type"] == "Polygon" else [p[0] for p in g["coordinates"]]


def categories(**flt) -> list[dict[str, Any]]:
    sql, a = where_sql(**flt)
    with event_store._connect() as c:
        rows = c.execute(f"SELECT i.category, i.family, COUNT(*) n, SUM(i.area) ha FROM gp_event_index i WHERE {sql} GROUP BY 1, 2 ORDER BY n DESC, 1", a).fetchall()
    return [{"category": r["category"], "family": r["family"], "name": PLAIN.get(r["category"], r["category"]), "events": r["n"], "area_ha": round(r["ha"], 1)} for r in rows]


def spots(**flt) -> list[dict[str, Any]]:
    """Where the changes lie, counted in squares, for a small map. About 26 squares fit across everything that is shown."""
    sql, a = where_sql(**flt)
    with event_store._connect() as c:
        x0, x1, y0, y1 = c.execute(f"SELECT MIN(i.mx), MAX(i.mx), MIN(i.my), MAX(i.my) FROM gp_event_index i WHERE {sql}", a).fetchone()
        if x0 is None:
            return []
        k = 26 / max(x1 - x0, y1 - y0, 1e-5)
        rows = c.execute(f"SELECT CAST((i.mx - ?) * ? AS INTEGER) gx, CAST((i.my - ?) * ? AS INTEGER) gy, i.family, COUNT(*) n, AVG(i.lon) lon, AVG(i.lat) lat FROM gp_event_index i WHERE {sql} GROUP BY 1, 2, 3", (x0, k, y0, k, *a)).fetchall()
    cells: dict[tuple, dict] = {}
    for r in sorted(rows, key=lambda r: -r["n"]):
        g = cells.setdefault((r["gx"], r["gy"]), {"n": 0, "family": r["family"], "lon": r["lon"], "lat": r["lat"]})
        g["n"] += r["n"]
    return [{"n": g["n"], "family": g["family"], "lon": round(g["lon"], 5), "lat": round(g["lat"], 5)} for g in sorted(cells.values(), key=lambda g: -g["n"])]


def totals(**flt) -> dict[str, Any]:
    sql, a = where_sql(**flt)
    with event_store._connect() as c:
        r = c.execute("SELECT COUNT(*) n, COALESCE(SUM(i.area), 0) ha, MIN(i.first) first, MAX(i.last) last, COUNT(*) FILTER (WHERE i.review='pending') pending, COUNT(*) FILTER (WHERE i.review='confirmed') confirmed, COUNT(*) FILTER (WHERE i.episodes>1) repeated, COUNT(*) FILTER (WHERE i.category='new_construction_signal' AND i.level>=1) likely, COUNT(*) FILTER (WHERE i.category='new_construction_signal' AND COALESCE(i.level, 0)=0) possible, "
                      f"COUNT(*) FILTER (WHERE i.dates>1) lasting, MAX(i.area) largest FROM gp_event_index i WHERE {sql}", a).fetchone()
    return {"events": r["n"], "area_ha": round(r["ha"], 1), "first": r["first"], "last": r["last"], "waiting_for_review": r["pending"] or 0, "confirmed": r["confirmed"] or 0, "repeated": r["repeated"] or 0, "likely_construction": r["likely"] or 0, "possible_construction": r["possible"] or 0,
            "seen_more_than_once": r["lasting"] or 0, "largest_ha": round(r["largest"] or 0, 2)}


def overview(*, region: str | None = None, families: tuple[str, ...] = (), start: str | None = None, end: str | None = None) -> dict[str, Any]:
    """Everything the dashboard shows, in one answer. The choices narrow the changes; checks, analyses, predictions and reports are always those of the whole project."""
    from . import sites

    sites.settle()          # the counts of likely and possible changes need every change judged
    areas = regions()
    flt: dict[str, Any] = {"families": list(families) or None, "start": start, "end": end}
    if region:
        flt["roi_ids"] = next((a["roi_ids"] for a in areas if a["name"] == region), [])
    shown = regions(**flt) if any(flt.values()) or region else areas
    if region:
        shown = [a for a in shown if a["name"] == region]
    t = totals(**flt)
    year_ago = (date.fromisoformat(t["last"][:10]) - timedelta(days=365)).isoformat() if t["last"] else None
    with event_store._connect() as c:
        sql, a = where_sql(**flt)
        new = c.execute(f"SELECT COUNT(*) FROM gp_event_index i WHERE {sql} AND i.first>?", (*a, year_ago)).fetchone()[0] if year_ago else 0
        m = c.execute("SELECT COUNT(*) n, COUNT(*) FILTER (WHERE enabled=1) active, COUNT(*) FILTER (WHERE enabled=1 AND consecutive_failures>0) failing, MIN(CASE WHEN enabled=1 THEN next_run_at END) next, MAX(last_run_at) last FROM gp_monitors").fetchone()
        alerts = [dict(r) for r in c.execute("SELECT id, created_at, kind, title, body, link FROM gp_notifications ORDER BY id DESC LIMIT 4")]
        jobs = c.execute("SELECT job_id, kind, status, progress, message, params_json, created_at, finished_at, created_by FROM tm_jobs WHERE parent_id IS NULL AND kind IN ('investigation','large_area','prediction') ORDER BY created_at DESC LIMIT 60").fetchall()
        reports = [dict(r) for r in c.execute("SELECT report_id, kind, title, status, created_at FROM gp_reports WHERE kind!='ask' ORDER BY created_at DESC LIMIT 5")]
        n_reports = c.execute("SELECT COUNT(*) FROM gp_reports WHERE kind!='ask'").fetchone()[0]
        n_jobs = dict(c.execute("SELECT CASE WHEN status IN ('queued','running') THEN 'open' ELSE status END s, COUNT(*) FROM tm_jobs WHERE parent_id IS NULL AND kind IN ('investigation','large_area') GROUP BY 1").fetchall())
        n_pred = c.execute("SELECT COUNT(*) FROM tm_jobs WHERE kind='prediction' AND status='succeeded'").fetchone()[0]

    def job(r):
        return {k: r[k] for k in ("job_id", "kind", "status", "progress", "message", "created_at", "finished_at", "created_by")} | {"name": json.loads(r["params_json"]).get("roi_name")}
    return {"totals": t | {"new_in_last_year": new, "year_from": year_ago, "areas": len(shown)}, "categories": categories(**flt), "spots": spots(**flt), "years": intelligence.timeline(**{k: v for k, v in flt.items() if k not in ("start", "end")}), "regions": shown[:12],
            "areas": [{"name": a["name"], "events": a["events"], "bbox": a["bbox"]} for a in areas],
            "recent": intelligence.find(sort="newest", limit=8, min_priority=20, **flt)["events"] or intelligence.find(sort="newest", limit=8, **flt)["events"],
            "important": ((best := intelligence.find(sort="priority", limit=5, **{**flt, "sure": True})["events"]) + [e for e in intelligence.find(sort="priority", limit=10, **flt)["events"] if e["event_id"] not in {b["event_id"] for b in best}])[:5],        # a large patch with weak evidence does not come first
            "monitoring": {"areas": m["n"], "active": m["active"] or 0, "failing": m["failing"] or 0, "next_check_at": m["next"], "last_check_at": m["last"], "alerts": alerts},
            "analyses": {"finished": n_jobs.get("succeeded", 0), "open": n_jobs.get("open", 0), "failed": n_jobs.get("failed", 0), "latest": [job(r) for r in jobs if r["kind"] != "prediction"][:6]},
            "predictions": {"finished": n_pred, "latest": [job(r) for r in jobs if r["kind"] == "prediction"][:4]}, "reports": {"total": n_reports, "latest": reports}, "note": OVERLAP_NOTE}
