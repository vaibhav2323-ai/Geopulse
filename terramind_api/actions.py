"""One-step actions on an area, with settings that suit most places. The map workspace and the assistant both use these."""
from __future__ import annotations

import json
import re
from datetime import date
from typing import Any, Literal

from fastapi import APIRouter, Request
from fastapi.responses import FileResponse
from pydantic import Field

from terramind import event_store, tiling
from terramind.config import get_settings
from terramind.geo import area_km2

from . import auth, platform, schemas, storage
from .errors import ApiError

router = APIRouter(prefix="/api")
Kind = Literal["building", "vegetation", "water", "radar"]
FIRST_YEAR = 2017


def analysis_settings(kinds: list[str], years: float) -> dict[str, Any]:
    """Index, detectors and number of images for the kinds of change asked for. One image per year, same season every year."""
    kinds = kinds or ["building", "vegetation", "radar"]
    index = "ndvi" if "vegetation" in kinds else "mndwi" if "water" in kinds else "ndbi" if "building" in kinds else "ndvi"
    detectors = [d for d, on in (("index", bool({"vegetation", "water"} & set(kinds))), ("cnn", "building" in kinds), ("sar", "radar" in kinds)) if on]
    return {"index": index, "extra_indices": [i for i in ("ndvi", "ndbi", "mndwi") if i != index], "detectors": detectors,
            "strategy": "best_per_year" if years > 1.6 else "best_per_quarter", "auto_season": years > 1.6, "max_observations": 10, "max_cloud": 30.0, "max_grid_dimension": tiling.FULL_DETAIL_CELLS}


class Changes(schemas.GeometryIn):
    name: str = Field(min_length=1, max_length=100)
    start: date
    end: date | None = None
    kinds: list[Kind] = Field(default=[], max_length=4)
    place: Literal["building", "site"] = "building"      # what one event stands for; see event_engine.DISTANCE_LIMITS


def start_changes(body: Changes, request: Request) -> dict[str, Any]:
    end = body.end or date.today()
    start = max(body.start, date(FIRST_YEAR, 1, 1))
    if (end - start).days < 60:
        raise ApiError(400, "invalid_input", "period", message="Choose a period of at least two months, starting in 2017 or later.")
    g = platform._geometry(body)
    km2 = area_km2(g)
    settings = analysis_settings(list(body.kinds), (end - start).days / 365.25) | {"start": start.isoformat(), "end": end.isoformat(), "association": {"place": body.place}}
    if tiling.width_km(g) > tiling.FULL_DETAIL_KM or km2 > get_settings().max_roi_km2:       # 10 m detail is kept by splitting into tiles
        j = platform.start_large(platform.LargeArea(name=body.name, geometry=g, tile_km=tiling.FULL_DETAIL_KM, analysis=settings), request)
        return {"job_id": j["job_id"], "kind": "large_area", "area_km2": round(km2, 1), "settings": settings, "url": f"/large-areas/?id={j['job_id']}"}
    from .main import create_investigation      # main includes this router, so it is only imported when needed

    j = create_investigation(schemas.InvestigationCreate(roi_name=body.name, geometry=g, **settings), request, False)
    i = j["investigation_id"]
    return {"job_id": i, "kind": "investigation", "area_km2": round(km2, 1), "settings": settings, "url": f"/investigation/?id={i}"}


@router.post("/actions/changes", status_code=202, tags=["actions"])
def changes(body: Changes, request: Request) -> dict[str, Any]:
    """Look for change in an area. Images, season, detectors and tiles are chosen automatically and returned in `settings`."""
    return start_changes(body, request)


# ------------------------------------------------------------------------------------------------------------ area report

class ReportIn(schemas.GeometryIn):
    name: str = Field(min_length=1, max_length=100)
    start: date | None = None
    end: date | None = None
    kinds: list[Kind] = Field(default=[], max_length=4)


@router.post("/actions/report", status_code=202, tags=["actions"])
def area_report(body: ReportIn, request: Request) -> dict[str, Any]:
    """A report on an area as a web page, PDF and data file, made from stored records and real pictures."""
    import uuid

    from . import handlers

    g, u, jid = platform._geometry(body), auth.current(request), "ARPT-" + uuid.uuid4().hex[:10].upper()
    rid = handlers.new_report("area", f"{body.name}: area report", f"Report on {body.name}", jid, u["username"])
    platform._submit("area_report", "ARPT", {"roi_name": body.name, "geometry": g, "start": body.start and body.start.isoformat(), "end": body.end and body.end.isoformat(), "families": list(body.kinds) or None, "report_id": rid}, u, jid)
    return {"job_id": jid, "report_id": rid, "url": f"/api/area-reports/{rid}/report.html"}


@router.get("/area-reports", tags=["actions"])
def area_reports(limit: int = 50) -> list[dict[str, Any]]:
    with event_store._connect() as c:
        rows = c.execute("SELECT report_id, title, status, job_id, created_by, created_at, doc_json FROM gp_reports WHERE kind='area' ORDER BY created_at DESC LIMIT ?", (max(1, min(200, limit)),)).fetchall()
    return [{**{k: r[k] for k in r.keys() if k != "doc_json"}, **{k: v for k, v in json.loads(r["doc_json"]).items() if k in ("summary", "files", "error")}} for r in rows]


@router.get("/area-reports/{report_id}/{name}", tags=["actions"], response_class=FileResponse)
def area_report_file(report_id: str, name: Literal["report.html", "report.pdf", "report.json"], download: bool = False):
    with event_store._connect() as c:
        r = c.execute("SELECT job_id, title FROM gp_reports WHERE report_id=? AND kind='area'", (report_id,)).fetchone()
    p = storage.run_dir(r["job_id"]) / "exports" / name if r else None
    if not p or not p.exists():
        raise ApiError(404, "not_found", report_id, message="This report file does not exist. It may still be in progress.")
    head = {"Content-Security-Policy": "default-src 'none'; img-src data:; style-src 'unsafe-inline'"} if name.endswith("html") else None
    return FileResponse(p, headers=head, filename=re.sub(r"[^\w\- ]+", "", r["title"]).strip().replace(" ", "_") + "." + name.split(".")[1] if download else None)
