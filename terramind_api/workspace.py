"""What the frame around every page needs: what is running, what is new, one search over everything, and the list of places that deserve a look."""
from __future__ import annotations

import json
import re
from typing import Any, Literal

from fastapi import APIRouter, Query, Request
from pydantic import BaseModel, Field
from shapely.geometry import mapping, shape

from terramind import __version__, accounts, analytics, event_store, gazetteer, insights, intelligence, memo, monitoring, projects
from terramind.geo import area_km2

from . import auth, register
from .errors import ApiError

router = APIRouter(prefix="/api")
KIND = {"investigation": "Analysis", "large_area": "Scan", "prediction": "Forecast", "monitor": "Regular check", "agent": "Investigation", "area_report": "Report", "explain": "Explanation", "event_forecast": "Forecast", "area_check": "Five-year check", "index": "Search index", "ask": "Question"}
_LINK = {"investigation": "/investigation/?id={}", "large_area": "/large-areas/?id={}", "prediction": "/predictions/?id={}", "agent": "/agent/", "monitor": "/monitoring/", "area_report": "/reports/"}


def _name(j) -> str:
    p = json.loads(j["params_json"])
    return str(p.get("roi_name") or p.get("question") or p.get("name") or "")[:120]


def running(limit: int = 12) -> list[dict[str, Any]]:
    """Work that waits or runs, with its parts counted. A scan of a large area has one part for each tile."""
    with event_store._connect() as c:
        jobs = c.execute("SELECT job_id, kind, status, progress, message, params_json, created_by, created_at, updated_at FROM tm_jobs WHERE parent_id IS NULL AND status IN ('queued','running') AND kind!='index' ORDER BY status DESC, created_at LIMIT ?", (limit,)).fetchall()
        parts: dict[str, dict[str, int]] = {}
        if ids := [j["job_id"] for j in jobs if j["kind"] == "large_area"]:
            for r in c.execute("SELECT parent_id, status, COUNT(*) n FROM tm_jobs WHERE parent_id IN (SELECT value FROM json_each(?)) GROUP BY 1, 2", (json.dumps(ids),)):
                parts.setdefault(r["parent_id"], {})[r["status"]] = r["n"]
    out = []
    for j in jobs:
        n = parts.get(j["job_id"])
        out.append({k: j[k] for k in ("job_id", "kind", "status", "progress", "message", "created_by", "created_at", "updated_at")} | {"what": KIND.get(j["kind"], j["kind"]), "name": _name(j), "link": _LINK.get(j["kind"], "").format(j["job_id"]) or None,
                   "tiles": {"total": sum(n.values()), "done": n.get("succeeded", 0), "failed": n.get("failed", 0) + n.get("interrupted", 0), "waiting": n.get("queued", 0), "running": n.get("running", 0)} if n else None})
    return out


@router.get("/activity", tags=["system"])
def activity(request: Request) -> dict[str, Any]:
    """One small answer for the frame of the app, asked again every few seconds: work in progress, news, and checks that wait for a person."""
    me = auth.current(request)["username"]
    news = monitoring.notifications(me, False, 8)
    with event_store._connect() as c:
        waiting = c.execute("SELECT COUNT(*) FROM gp_event_index WHERE review='pending' AND state!='resolved'").fetchone()[0]
        mine = c.execute("SELECT COUNT(*) FROM gp_event_flags f JOIN gp_event_index i ON i.event_id=f.event_id WHERE f.assigned_to=? AND f.dismissed_at IS NULL AND i.review IN ('pending', 'needs_more_evidence')", (me,)).fetchone()[0]
    return {"version": __version__, "running": running(), "unread": news["unread"], "news": news["items"], "waiting_for_review": waiting, "assigned_to_me": mine}


GROUP = {"active": ("queued", "running"), "finished": ("succeeded",), "stopped": ("failed", "cancelled", "interrupted")}
METHOD = {"index": "Vegetation, building and water index", "cnn": "Neural network", "sar": "Radar"}


def _asked(kind: str, p: dict) -> dict[str, Any]:
    """What one analysis was asked to do, in words that fit both a single analysis and a scan in parts."""
    a = {**p, **(p.get("analysis") or {})} if kind == "large_area" else p
    if a.get("analysis_type") == "landcover":
        return {"start": a.get("start"), "end": a.get("end"), "methods": ["Yearly land-cover maps"]}
    return {"start": a.get("start"), "end": a.get("end"), "methods": [METHOD.get(d, d) for d in a.get("detectors") or ["index"]]}


@router.get("/analyses", tags=["investigations"])
def analyses(state: Literal["active", "finished", "stopped"] | None = None, q: str | None = Query(None, max_length=100), page: int = Query(1, ge=1), page_size: int = Query(20, ge=1, le=100)) -> dict[str, Any]:
    """Single analyses and scans of large areas in one list: what was looked at, how, how long it took and what came out. The parts of a scan are counted, not listed."""
    where, args = "parent_id IS NULL AND kind IN ('investigation', 'large_area')", []
    if q and q.strip():
        like = "%" + q.strip().replace("\\", "\\\\").replace("%", r"\%").replace("_", r"\_") + "%"
        where, args = where + " AND (params_json LIKE ? ESCAPE '\\' OR job_id LIKE ? ESCAPE '\\')", [like, like]
    with event_store._connect() as c:
        by = {r["status"]: r["n"] for r in c.execute(f"SELECT status, COUNT(*) n FROM tm_jobs WHERE {where} GROUP BY status", args)}
        pick = where + (" AND status IN (SELECT value FROM json_each(?))" if state else "")
        rows = c.execute(f"SELECT * FROM tm_jobs WHERE {pick} ORDER BY created_at DESC, job_id LIMIT ? OFFSET ?", [*args, *([json.dumps(GROUP[state])] if state else []), page_size, (page - 1) * page_size]).fetchall()
        ids = json.dumps([r["job_id"] for r in rows])
        parts: dict[str, dict[str, int]] = {}
        for r in c.execute("SELECT parent_id, status, COUNT(*) n FROM tm_jobs WHERE parent_id IN (SELECT value FROM json_each(?)) GROUP BY 1, 2", (ids,)):
            parts.setdefault(r["parent_id"], {})[r["status"]] = r["n"]
        found = {r["id"]: r for r in c.execute(
            "SELECT x.id, COUNT(*) n, SUM(x.ha) ha FROM (SELECT DISTINCT COALESCE(j.parent_id, j.job_id) id, i.event_id, i.area ha FROM tm_jobs j JOIN gp_run_events re ON re.run_id=j.run_id JOIN gp_event_index i ON i.event_id=re.event_id "
            "WHERE j.job_id IN (SELECT value FROM json_each(?)) OR j.parent_id IN (SELECT value FROM json_each(?))) x GROUP BY x.id", (ids, ids))}
    items = []
    for r in rows:
        p = json.loads(r["params_json"])
        g, n, f = p.get("geometry"), parts.get(r["job_id"]), found.get(r["job_id"])
        err = auth.shown_error(json.loads(r["error_json"])) if r["error_json"] else None
        items.append({k: r[k] for k in ("job_id", "kind", "status", "progress", "message", "run_id", "created_by", "created_at", "started_at", "finished_at")} | _asked(r["kind"], p) | {
            "name": p.get("roi_name"), "area_km2": round(area_km2(g), 2) if g else None, "bbox": [round(v, 5) for v in shape(g).bounds] if g else None, "error": err, "link": _LINK[r["kind"]].format(r["job_id"]),
            "changes": f["n"] if f else 0, "changes_ha": round(f["ha"] or 0, 1) if f else 0,
            "tiles": {"total": sum(n.values()), "done": n.get("succeeded", 0), "failed": n.get("failed", 0) + n.get("interrupted", 0), "waiting": n.get("queued", 0), "running": n.get("running", 0)} if n else None})
    counts = {k: sum(by.get(s, 0) for s in v) for k, v in GROUP.items()}
    return {"items": items, "total": counts[state] if state else sum(by.values()), "page": page, "page_size": page_size, "counts": counts}


@router.get("/search", tags=["system"])
def search(q: str = Query(min_length=1, max_length=100), limit: int = Query(5, ge=1, le=20)) -> dict[str, Any]:
    """Looks in the open project for changes, areas, analyses and reports, and in the offline list for places."""
    q = q.strip()
    if not q:
        return {"query": q, "groups": []}
    low, like = q.lower(), "%" + q.replace("\\", "\\\\").replace("%", r"\%").replace("_", r"\_") + "%"
    w, a = register._where(q=q)
    with event_store._connect() as c:
        ev = c.execute(f"SELECT i.* FROM tm_events t JOIN gp_event_index i ON i.id=t.rowid WHERE {w} ORDER BY i.priority DESC, i.event_id LIMIT ?", (*a, limit)).fetchall()
        n = c.execute(f"SELECT COUNT(*) FROM tm_events t WHERE {w}", a).fetchone()[0] if len(ev) == limit else len(ev)
        ev = intelligence.places_of(c, [intelligence.row_out(r) for r in ev])
        jobs = c.execute("SELECT job_id, kind, status, params_json, created_at FROM tm_jobs WHERE parent_id IS NULL AND kind IN ('investigation','large_area','prediction') AND (params_json LIKE ? ESCAPE '\\' OR job_id LIKE ? ESCAPE '\\') ORDER BY created_at DESC LIMIT 60", (like, like)).fetchall()
        reps = c.execute("SELECT report_id, kind, title, created_at FROM gp_reports WHERE kind!='ask' AND title LIKE ? ESCAPE '\\' ORDER BY created_at DESC LIMIT ?", (like, limit)).fetchall()
    areas = [r for r in memo.remember("search areas", (), analytics.regions) if low in r["name"].lower()][:limit]
    jobs = [j for j in jobs if low in _name(j).lower() or low in j["job_id"].lower()][:limit]
    places = gazetteer.search(q, limit, online=False)["items"] if len(q) > 1 and not re.match(r"[A-Za-z]{2,4}-\w", q) else []      # the number of a change is no place
    groups = [{"key": "areas", "name": "Scanned areas", "items": [{"title": r["name"], "sub": f"{r['events']:,} changes", "link": "/", "area": {"name": r["name"], "bbox": r["bbox"]}} for r in areas]},
              {"key": "changes", "name": "Changes", "total": n, "items": [{"title": e["name"], "sub": " · ".join(x for x in (e.get("place") or e.get("area_name"), f"{e['area_ha']:.2f} ha", e["last"]) if x), "link": f"/event/?id={e['event_id']}", "id": e["event_id"]} for e in ev]},
              {"key": "analyses", "name": "Analyses", "items": [{"title": _name(j) or j["job_id"], "sub": f"{KIND.get(j['kind'])}, {j['created_at'][:10]}", "link": _LINK[j["kind"]].format(j["job_id"])} for j in jobs]},
              {"key": "reports", "name": "Reports", "items": [{"title": r["title"], "sub": r["created_at"][:10], "link": "/reports/" if r["kind"] != "agent" else f"/agent/?id={r['report_id']}"} for r in reps]},
              {"key": "places", "name": "Places on the map", "items": [{"title": p["name"], "sub": p["label"], "link": "/", "place": {"id": p.get("id"), "name": p["name"], "label": p["label"], "bbox": p["bbox"], "lon": p["lon"], "lat": p["lat"]}} for p in places]}]
    return {"query": q, "groups": [g for g in groups if g["items"]]}


@router.get("/areas", tags=["places"])
def areas(name: str | None = Query(default=None, max_length=200)) -> dict[str, Any]:
    """Names of the scanned areas, for lists to choose from. The tiles of a large area count as one. With `name`, that area with its exact outline."""
    if name:
        with event_store._connect() as c:
            a = next((a for a in intelligence.areas(c) if a["name"] == name), None)
        if not a:
            raise ApiError(404, "not_found", name, message="There is no scanned area with this name.")
        return {"name": a["name"], "geometry": a["geometry"]}
    return {"items": [{k: r[k] for k in ("name", "events", "bbox")} for r in memo.remember("search areas", (), analytics.regions)]}


@router.get("/map/outlines", tags=["map"])
def outlines(bbox: str = Query(max_length=80), start: str | None = Query(None, pattern=register._DATE), end: str | None = Query(None, pattern=register._DATE), limit: int = Query(200, ge=1, le=400)) -> dict[str, Any]:
    """Outlines of the most important changes in a view, to draw over a picture. `total` says how many there are."""
    try:
        w, s, e, n = (float(v) for v in bbox.split(","))
    except ValueError:
        raise ApiError(422, "invalid_input", "bbox must be west,south,east,north")
    if not (-180 <= w < e <= 180 and -90 <= s < n <= 90):
        raise ApiError(422, "invalid_input", "bbox is outside the map")
    sql, a = intelligence.where_sql(bbox=(w, s, e, n), start=start, end=end)
    with event_store._connect() as c:
        total = c.execute(f"SELECT COUNT(*) FROM gp_event_index i WHERE {sql}", a).fetchone()[0]
        rows = c.execute(f"SELECT i.event_id, i.family, i.category, i.area, i.level, i.first, i.last, t.geometry_geojson g FROM gp_event_index i JOIN tm_events t ON t.rowid=i.id WHERE {sql} ORDER BY {intelligence.SORT['supported']}, i.id LIMIT ?", (*a, limit)).fetchall()
    return {"total": total, "items": [{"event_id": r["event_id"], "family": r["family"], "name": intelligence.PLAIN.get(r["category"], r["category"]), "area_ha": r["area"], "level": None if r["level"] is None else intelligence.LEVELS[r["level"]], "first": r["first"], "last": r["last"],
                                       "geometry": mapping(shape(json.loads(r["g"])).simplify(0.00011))} for r in rows]}


Show = Literal["open", "assigned", "dismissed", "all"]


@router.get("/insights", tags=["events"])
def feed(request: Request, show: Show = "open", region: str | None = register.Region, family: list[register.Family] | None = Query(None), start: str | None = Query(None, pattern=register._DATE), end: str | None = Query(None, pattern=register._DATE),
         limit: int = Query(5, ge=1, le=25), offset: int = Query(0, ge=0, le=5000)) -> dict[str, Any]:
    """The places that deserve a look, most important first, each with its evidence, its reliability, other explanations and the reasons for its rank."""
    roi = next((r["roi_ids"] for r in analytics.regions() if r["name"] == region), []) if region else None
    return insights.feed(show=show, person=auth.current(request)["username"], limit=limit, offset=offset, roi_ids=roi, families=sorted(set(family)) if family else None, start=start, end=end)


@router.get("/events/{event_id}/insight", tags=["events"])
def insight(event_id: str) -> dict[str, Any]:
    d = insights.of_event(event_id)
    if d is None:
        raise ApiError(404, "not_found", event_id)
    return d


class Decision(BaseModel, extra="forbid"):
    dismissed: bool | None = None
    reason: str = Field(default="", max_length=500)
    assign_to: str | None = Field(default=None, max_length=60, description="User name, or an empty text to take the task away")


def _people(request: Request) -> list[str]:
    """Who can be asked to look at a change: everybody who can open the active project."""
    p = request.state.project or {}
    me = auth.current(request)["username"]
    if auth.current(request)["user_id"] == "local":
        return [me]
    if p.get("private"):
        return [m["username"] for m in projects.members(p["project_id"])]
    return [u["username"] for u in accounts.list_users() if not u["disabled"] and u.get("shared_access", True)]


@router.get("/people", tags=["events"])
def people(request: Request) -> dict[str, Any]:
    auth.require_edit(request)          # names of accounts are for those who can hand out work
    return {"items": sorted(_people(request), key=str.lower)}


@router.put("/events/{event_id}/decision", tags=["events"])
def decide(event_id: str, body: Decision, request: Request) -> dict[str, Any]:
    """Puts a change aside, takes that back, or asks a person to look at it. The review of the change itself is not touched."""
    user = auth.require_edit(request)
    if body.dismissed is None and body.assign_to is None:
        raise ApiError(400, "invalid_input", "empty", message="Say what should happen with this change.")
    ev = event_store.get_change_event(event_id, with_history=False)
    if not ev:
        raise ApiError(404, "not_found", event_id)
    to = None
    if body.assign_to:
        to = next((n for n in _people(request) if n.lower() == body.assign_to.strip().lower()), None)
        if to is None:
            raise ApiError(400, "invalid_input", "assign_to", message="This person cannot open the project, so the change cannot be given to them.")
    insights.decide(event_id, user["username"], dismissed=body.dismissed, reason=body.reason.strip(), assign=to, unassign=body.assign_to == "")
    d = insights.of_event(event_id) or {}
    if to and to != user["username"]:
        with event_store._connect() as c:
            c.execute("INSERT INTO gp_notifications(created_at, username, kind, title, body, link) VALUES (?,?,?,?,?,?)", (event_store._now(), to, "assigned", f"{user['username']} asks you to check a change", f"{d.get('headline', 'A change')}, {d.get('where') or d.get('area') or ''}".strip(", "), f"/event/?id={event_id}"))
    return d
