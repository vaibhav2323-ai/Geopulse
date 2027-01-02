"""The event register: filtering, sorting and downloads in rows, GeoJSON or JSON. Also the numbers of the dashboard."""
from __future__ import annotations

import csv
import io
import json
from typing import Any, Iterator, Literal

from fastapi import APIRouter, Query, Request, Response
from fastapi.responses import StreamingResponse

from terramind import analytics, db, event_store, memo, projects, sites
from terramind.intelligence import FAMILY, LEVELS, PLAIN

from . import auth
from .results import SUMMARY_PARTS, summary_of_parts

router = APIRouter(prefix="/api")
Family = Literal["building", "vegetation", "water", "radar", "other"]
_DATE = r"^\d{4}-\d{2}-\d{2}$"
Sort = Literal["newest", "oldest", "largest", "smallest", "priority", "evidence", "updated", "important"]
ORDER = {"newest": "t.last_observed_at DESC", "oldest": "t.first_observed_at NULLS FIRST", "largest": "t.affected_area_ha DESC", "smallest": "t.affected_area_ha NULLS FIRST", "priority": "i.priority DESC",
         "important": "(CASE WHEN COALESCE(i.level, 0)>=1 THEN 1 ELSE 0 END) DESC, i.priority DESC, i.area DESC",        # supported changes first: a large patch with weak evidence is not important
         "evidence": "t.evidence_score DESC", "updated": "t.updated_at DESC"}
Level = Literal["low", "medium", "high", "sure"]
Show = Literal["assigned", "dismissed"]
Region = Query(None, max_length=120, description="Name of an analysed area. The tiles of a large area count as one.")


def _where(*, q=None, region=None, roi_id=None, state=None, category=None, review_status=None, run_id=None, include_resolved=True, start=None, end=None, min_area=None, max_area=None, bbox=None, family=None, level=None, include_rejected=True, show=None, person=None) -> tuple[str, list]:
    w, a = ["1=1"], []
    for sql, v in (("t.roi_id=?", roi_id), ("t.lifecycle_state=?", state), ("t.review_status=?", review_status), ("t.event_id IN (SELECT event_id FROM gp_run_events WHERE run_id=?)", run_id), ("t.last_observed_at>=?", start),
                   ("t.first_observed_at<=?", end), ("t.affected_area_ha>=?", min_area), ("t.affected_area_ha<=?", max_area)):
        if v is not None and v != "":
            w.append(sql)
            a.append(v)
    if category or family:
        names = [k for k in (category or "").split(",") if k] + [k for k, f in FAMILY.items() if f in (family or "").split(",")]
        names = names or ["-"]
        w.append(f"t.change_category IN ({','.join('?' * len(names))})")
        a += names
    if not include_resolved:
        w.append("t.lifecycle_state!='resolved'")
    if not include_rejected:
        w.append("t.review_status!='rejected'")
    if level:
        sites.settle()      # changes that are new or were edited are judged now, so that none is missing
        w.append("t.event_id IN (SELECT event_id FROM gp_event_index WHERE " + {"low": "level=0", "medium": "level=1", "high": "level=2", "sure": "level>=1"}[level] + ")")
    if show == "dismissed":
        w.append("t.event_id IN (SELECT event_id FROM gp_event_flags WHERE dismissed_at IS NOT NULL)")
    elif show == "assigned":
        w.append("t.event_id IN (SELECT event_id FROM gp_event_flags WHERE assigned_to=? AND dismissed_at IS NULL)")
        a.append(person or "")
    if region:
        w.append("t.roi_id IN (SELECT roi_id FROM tm_rois WHERE name=? OR substr(name, 1, ?)=?)")
        head = region + " · tile "
        a += [region, len(head), head]
    if bbox:
        sql, box = db.in_box("t.rowid", bbox)
        w.append(sql)
        a += box
    for word in (q or "").split()[:6]:      # every word must appear in the number, the area or the kind of change
        like = "%" + word.replace("\\", "\\\\").replace("%", r"\%").replace("_", r"\_") + "%"
        kinds = [k for k, v in PLAIN.items() if word.lower() in v.lower()]
        w.append(f"(t.event_id LIKE ? ESCAPE '\\' OR t.roi_name LIKE ? ESCAPE '\\'{' OR t.change_category IN (' + ','.join('?' * len(kinds)) + ')' if kinds else ''})")
        a += [like, like, *kinds]
    return " AND ".join(w), a


@router.get("/events", tags=["events"])
def list_events(request: Request, q: str | None = Query(None, max_length=100), region: str | None = Region, roi_id: str | None = None, state: str | None = None, category: str | None = Query(None, max_length=300, description="One or more, separated by commas"),
                family: str | None = Query(None, max_length=60, description="building, vegetation, water or radar; one or more, separated by commas"), review_status: str | None = None, run_id: str | None = None, include_resolved: bool = True, include_rejected: bool = True, level: Level | None = None, show: Show | None = None, start: str | None = Query(None, pattern=_DATE), end: str | None = Query(None, pattern=_DATE),
                min_area: float | None = Query(None, ge=0), max_area: float | None = Query(None, ge=0), sort: Sort = "newest", page: int = Query(1, ge=1, le=1_000_000), page_size: int = Query(25, ge=1, le=500)) -> dict[str, Any]:
    w, a = _where(q=q, region=region, roi_id=roi_id, state=state, category=category, family=family, review_status=review_status, run_id=run_id, include_resolved=include_resolved, include_rejected=include_rejected, level=level, show=show, person=auth.current(request)["username"], start=start, end=end, min_area=min_area, max_area=max_area)
    with event_store._connect() as c:
        join = " LEFT JOIN gp_event_index i ON i.id=t.rowid" if sort in ("priority", "important") else ""
        rows = c.execute(f"SELECT {db.json_parts("t.doc_json", SUMMARY_PARTS)} parts, t.event_id FROM tm_events t{join} WHERE {w} ORDER BY {ORDER[sort]}, t.event_id LIMIT ? OFFSET ?", (*a, page_size, (page - 1) * page_size)).fetchall()
        n, ha = c.execute(f"SELECT COUNT(*), COALESCE(SUM(t.affected_area_ha), 0) FROM tm_events t WHERE {w}", a).fetchone()
        ids = [r["event_id"] for r in rows]
        judged = {r["event_id"]: r["level"] for r in c.execute("SELECT event_id, level FROM gp_event_index WHERE event_id IN (SELECT value FROM json_each(?))", (json.dumps(ids),))}
        flags = {r["event_id"]: r for r in c.execute("SELECT event_id, assigned_to, dismissed_at FROM gp_event_flags WHERE event_id IN (SELECT value FROM json_each(?))", (json.dumps(ids),))}
    more = lambda i, e: {"name": PLAIN.get(e["change_category"], e["category_label"]), "level": None if judged.get(i) is None else LEVELS[judged[i]], "assigned_to": flags[i]["assigned_to"] if i in flags else None, "dismissed": bool(i in flags and flags[i]["dismissed_at"])}
    return {"items": [(e := summary_of_parts(r["parts"])) | more(r["event_id"], e) for r in rows], "total": n, "page": page, "page_size": page_size, "area_ha": round(ha, 2)}


def _docs(w: str, a: list, history: bool = False) -> Iterator[dict]:
    """The order is noted first and the documents are then read in steps, so that a download of any size needs little memory and no step sorts again."""
    with event_store._connect() as c:
        ids = [r[0] for r in c.execute(f"SELECT t.event_id FROM tm_events t WHERE {w} ORDER BY COALESCE(t.last_observed_at, '') DESC, t.event_id DESC", a).fetchall()]
    for i in range(0, len(ids), 250):
        with event_store._connect() as c:
            got = {r["event_id"]: r for r in c.execute("SELECT event_id, doc_json FROM tm_events WHERE event_id IN (SELECT value FROM json_each(?))", (json.dumps(ids[i:i + 250]),)).fetchall()}
        rows = [got[x] for x in ids[i:i + 250] if x in got]     # one that was removed meanwhile is left out
        past: dict[str, list] = {}
        if history and rows:
            with event_store._connect() as c:
                for h in c.execute("SELECT event_id, at, action, actor, details_json FROM tm_event_history WHERE event_id IN (SELECT value FROM json_each(?)) ORDER BY id", (json.dumps([r["event_id"] for r in rows]),)):
                    past.setdefault(h["event_id"], []).append({"at": h["at"], "action": h["action"], "actor": h["actor"], "details": json.loads(h["details_json"])})
        for r in rows:
            d = json.loads(r["doc_json"])
            if history:
                d["history"] = past.get(r["event_id"], [])
            yield d


COLUMNS = ["event_id", "area", "kind", "category", "first_observed", "last_observed", "changed_after", "changed_before", "area_ha", "evidence_score", "dates_seen", "review", "state", "longitude", "latitude"]


def _row(e: dict) -> list:
    conf, onset = e.get("confidence") or {}, e.get("onset_window") or {}
    lon, lat = (e.get("centroid") or {}).get("coordinates") or (None, None)
    row = [e["event_id"], e.get("roi_name"), PLAIN.get(e["change_category"], e["change_category"]), e["change_category"], e.get("first_observed_at"), e.get("last_observed_at"), onset.get("after"), onset.get("before"),
           e.get("affected_area_ha"), conf.get("evidence_score"), conf.get("supporting_observation_dates"), e["review_status"], e["lifecycle_state"], lon, lat]
    return ["'" + v if isinstance(v, str) and v[:1] in "=+-@\t\r" else v for v in row]      # a name must not run as a spreadsheet formula


@router.get("/events/export/{kind}", tags=["events"], response_class=Response)
def export_events(kind: Literal["csv", "geojson", "json"], request: Request, q: str | None = Query(None, max_length=100), region: str | None = Region, roi_id: str | None = None, state: str | None = None, category: str | None = Query(None, max_length=300),
                  family: str | None = Query(None, max_length=60), review_status: str | None = None, include_resolved: bool = True, include_rejected: bool = True, level: Level | None = None, show: Show | None = None, start: str | None = Query(None, pattern=_DATE), end: str | None = Query(None, pattern=_DATE), min_area: float | None = Query(None, ge=0), max_area: float | None = Query(None, ge=0)):
    """The same filters as the list. JSON includes the full history of every event."""
    w, a = _where(q=q, region=region, roi_id=roi_id, state=state, category=category, family=family, review_status=review_status, include_resolved=include_resolved, include_rejected=include_rejected, level=level, show=show, person=auth.current(request)["username"], start=start, end=end, min_area=min_area, max_area=max_area)

    def as_csv():
        yield "\ufeff"      # lets spreadsheet programs read names in every script
        buf = io.StringIO()
        out = csv.writer(buf)
        out.writerow(COLUMNS)
        for i, e in enumerate(_docs(w, a)):
            out.writerow(_row(e))
            if i % 200 == 199:
                yield buf.getvalue()
                buf.seek(0)
                buf.truncate()
        yield buf.getvalue()

    def as_geojson():
        yield '{"type": "FeatureCollection", "features": ['
        first = True
        for e in _docs(w, a):
            for f in event_store.events_to_geojson([e])["features"]:
                yield ("" if first else ",\n") + json.dumps(f, default=str)
                first = False
        yield "]}"

    def as_json():
        yield "["
        for i, e in enumerate(_docs(w, a, history=True)):
            yield (",\n" if i else "") + json.dumps(e, default=str)
        yield "]"
    body, media, name = {"csv": (as_csv, "text/csv; charset=utf-8", "geopulse_events.csv"), "geojson": (as_geojson, "application/geo+json", "geopulse_events.geojson"),
                         "json": (as_json, "application/json", "geopulse_events_with_history.json")}[kind]
    return StreamingResponse(_in_project(body()), media_type=media, headers={"Content-Disposition": f"attachment; filename={name}"})


def _in_project(chunks: Iterator[str]) -> Iterator[str]:
    """The download runs after the request has returned, so the project is noted now and set again for every piece."""
    pid = event_store.PROJECT.get()

    def pieces():
        while True:
            with projects.use(pid):     # many small pieces are sent together
                got, size = [], 0
                for piece in chunks:
                    got.append(piece)
                    size += len(piece)
                    if size > 200_000:
                        break
            if not got:
                return
            yield "".join(got)
    return pieces()


@router.get("/overview", tags=["events"])
def overview(region: str | None = Region, family: list[Family] | None = Query(None), start: str | None = Query(None, pattern=_DATE), end: str | None = Query(None, pattern=_DATE)) -> dict[str, Any]:
    """Totals, kinds, years, areas, recent changes, checks, analyses and predictions of the active project, counted now."""
    flt = {"region": region or None, "families": tuple(sorted(set(family or ()))), "start": start, "end": end}
    return memo.remember("overview", tuple(flt.values()), lambda: analytics.overview(**flt))
