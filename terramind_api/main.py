"""GeoPulse FastAPI application.

Run locally:   uvicorn terramind_api.main:app --reload --port 8000
OpenAPI docs:  http://localhost:8000/api/docs

All routes live under /api. If a built frontend exists in frontend/out (static export), it is also served at /, so the
complete application can run from one Python process on a laptop without Node.js.
"""
from __future__ import annotations

from contextlib import asynccontextmanager
from functools import wraps
from datetime import date
import json
import logging
import os
import threading
from pathlib import Path
import re
import sys
import time
import uuid

from fastapi import FastAPI, File, Query, Request, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from terramind import EVENT_SCHEMA_VERSION, __version__, accounts, event_engine, event_store, memo, projects, sites, vitals
from terramind import copernicus_service as cdse
from terramind.config import PROJECT_ROOT, get_settings
from terramind.event_engine import EventError
from terramind.geo import ROIError, area_km2, bbox_to_polygon, normalize_geometry, roi_bounds, roi_centroid, utm_epsg
from terramind.sensors import get_profile
from terramind.stac_service import coverage_gaps, select_observations
from terramind.workflow import discover, InvestigationParams, check_for_new_observations

from . import actions, assistant, auth, catalog, explore, platform, projects_api, register, schemas, storage, web, worker, workspace
from .errors import ApiError, classify_exception, error_body
from .jobs import RUNNER, new_investigation_id
from .results import compare_any, event_summary, history_any

log = logging.getLogger("terramind.api")
logging.getLogger("fontTools").setLevel(logging.WARNING)      # otherwise every PDF writes its letters to the log
logging.basicConfig(level=os.environ.get("TERRAMIND_LOG_LEVEL", "INFO"),
                    format='{"t":"%(asctime)s","level":"%(levelname)s","logger":"%(name)s","msg":%(message)r}')

SETTINGS = get_settings()


def _configure_db() -> None:
    event_store.DB_PATH = Path(os.environ.get("TERRAMIND_DB_PATH") or SETTINGS.db_path)
    event_store.init_db()


@asynccontextmanager
async def lifespan(app: FastAPI):
    _configure_db()
    n = 0
    for pid in projects.scopes():
        try:
            with projects.use(pid):
                n += event_store.mark_unfinished_jobs_interrupted()
        except Exception:       # a damaged project must not keep everybody else out
            log.exception("Project %s could not be opened", pid)
    if n:
        log.warning("Marked %s unfinished job(s) from a previous server process as interrupted", n)
    if auth.enabled():
        code = accounts.bootstrap(storage.base_dir())
        if code:
            log.warning("No account exists yet. Open the app and create the first admin with this setup code: %s", code)
    sys.setswitchinterval(0.0005)       # a request that reads many rows waits for the interpreter after every row; with the usual 5 ms, two such requests together took a minute instead of a second
    stop = threading.Event()
    if RUNNER.embedded:
        projects.for_busy(event_store.recover_stale_jobs)
        RUNNER.start()
        threading.Thread(target=worker.scheduler_loop, args=(stop, RUNNER._wake), name="geopulse-scheduler", daemon=True).start()
        threading.Thread(target=worker.index_loop, args=(stop,), name="geopulse-index", daemon=True).start()
    told = threading.Thread(target=vitals.loop, args=(stop, RUNNER.name, "both" if RUNNER.embedded else "server", lambda: len(RUNNER.active)), name="geopulse-vitals", daemon=True)
    told.start()
    yield
    stop.set()
    told.join(3)
    RUNNER.stop(wait=float(os.environ.get("GEOPULSE_STOP_SECONDS", "8")))


app = FastAPI(
    title="GeoPulse API", version=__version__, lifespan=lifespan,
    docs_url="/api/docs", openapi_url="/api/openapi.json", redoc_url=None,
    description="GeoPulse: worldwide change detection from satellite images. Areas, catalogue search, background analyses, "
                "results, Change Events and exports. Large rasters are never sent as JSON: results reference PNG layers and files.",
)

_origins = [o.strip() for o in os.environ.get("TERRAMIND_CORS_ORIGINS", "").split(",") if o.strip()]
app.add_middleware(CORSMiddleware, allow_origins=_origins, allow_methods=["*"], allow_headers=["*"], allow_credentials=False)


MAX_BODY = 32 * 1024 * 1024         # two pictures of 15 MB are the largest thing anybody may send


@app.middleware("http")
async def request_log_and_pna(request: Request, call_next):
    """Structured access log + Private Network Access header so a Vercel-hosted (https) frontend may call a backend
    running on the user's own machine (http://localhost:8000) in Chromium browsers."""
    t0 = time.perf_counter()
    rid = request.state.rid = uuid.uuid4().hex[:8]
    denied = await run_in_threadpool(auth.authorise, request)
    wait = await run_in_threadpool(web.too_many, request, request.state.user)
    length = request.headers.get("content-length", "")
    if length.isdigit() and int(length) > MAX_BODY:
        response = JSONResponse(error_body("invalid_input", "request too large", message="This request is too large."), status_code=413)
    elif wait:
        response = JSONResponse(error_body("rate_limited"), status_code=429, headers={"Retry-After": str(int(wait) + 1)})
    elif denied:
        response = JSONResponse(denied[1], status_code=denied[0])
    else:
        project = request.state.project
        pid = project["project_id"] if project and project["private"] else None
        if pid:
            await run_in_threadpool(projects.prepare, pid)
        role = auth.ROLE.set((request.state.user or {}).get("role") or "")
        active = event_store.PROJECT.set(pid)       # every query and file path of this request now belongs to this project
        try:
            response = await call_next(request)
        finally:
            event_store.PROJECT.reset(active)
            auth.ROLE.reset(role)
    if request.url.path.startswith("/api"):
        response.headers.setdefault("Cache-Control", "private, no-store")
        response.headers["X-API-Version"] = web.API_VERSION
        if response.headers.get("content-type", "").startswith("text/html") and request.url.path != "/api/docs":
            response.headers["Content-Security-Policy"] = web.REPORT_POLICY
    if denied and denied[0] in (403, 404) or wait:
        await run_in_threadpool(_note_denial, request, 429 if wait else denied[0])
    if auth.is_https(request):
        response.headers.setdefault("Strict-Transport-Security", "max-age=31536000")
    response.headers.setdefault("Cross-Origin-Opener-Policy", "same-origin")
    response.headers.setdefault("Cross-Origin-Resource-Policy", "cross-origin" if _origins else "same-origin")
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    response.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), payment=(), usb=(), geolocation=(self)")
    if request.headers.get("access-control-request-private-network"):
        response.headers["Access-Control-Allow-Private-Network"] = "true"
    response.headers["X-Request-ID"] = rid
    if request.url.path.startswith("/api"):
        platform.METRICS.add(response.status_code, 1000 * (time.perf_counter() - t0))
        vitals.note("request", 1000 * (time.perf_counter() - t0), response.status_code < 500)
        log.info(json.dumps({"rid": rid, "method": request.method, "path": request.url.path, "status": response.status_code,
                             "ms": round(1000 * (time.perf_counter() - t0), 1), "user": (request.state.user or {}).get("username"), "project": _project_of(request)}))
    return response


def _note_denial(request: Request, status: int) -> None:
    """Refused requests go to the audit log, at most one a minute for each person, path and reason: an attack must not fill the disk."""
    who = (request.state.user or {}).get("username") or web.client_address(request)
    if web.LIMITER.wait(("denied", who, status, request.url.path[:120]), 1, 60) or web.LIMITER.wait(("denied", who), 30, 60):
        return
    accounts.audit((request.state.user or {}).get("username"), "rate_limited" if status == 429 else "access_denied", request.url.path[:200], method=request.method, address=web.client_address(request))


def _project_of(request: Request) -> str | None:
    return (request.state.project or {}).get("project_id")


app.add_middleware(web.BodyLimit)
app.add_middleware(web.Compress, minimum_size=1500, compresslevel=5)
app.add_middleware(web.VersionAlias)


@app.exception_handler(StarletteHTTPException)
async def http_error(request: Request, exc: StarletteHTTPException):
    if isinstance(exc.detail, dict) and "error" in exc.detail:
        return JSONResponse(exc.detail, status_code=exc.status_code)
    code = {404: "not_found", 405: "method_not_allowed"}.get(exc.status_code, "invalid_input")
    return JSONResponse(error_body(code, str(exc.detail)), status_code=exc.status_code)


@app.exception_handler(RequestValidationError)
async def validation_error(request: Request, exc: RequestValidationError):
    problems = "; ".join(f"{'.'.join(str(p) for p in e['loc'][1:]) or 'body'}: {e['msg']}" for e in exc.errors())
    return JSONResponse(error_body("invalid_input", problems, message=f"Some settings are not valid: {problems}"), status_code=422)


@app.exception_handler(storage.BadName)
async def bad_name(request: Request, exc: storage.BadName):
    return JSONResponse(error_body("not_found", str(exc)), status_code=404)


@app.exception_handler(Exception)
async def unhandled(request: Request, exc: Exception):
    code = classify_exception(exc)
    log.exception("Unhandled error on %s", request.url.path)
    try:
        accounts.record_error(getattr(request.state, "rid", ""), request.method, request.url.path, exc, (getattr(request.state, "user", None) or {}).get("username"))
    except Exception:
        log.exception("The error could not be recorded")
    status = 400 if code == "invalid_input" else 502 if code in ("provider_unreachable", "authentication") else 503 if code == "database_away" else 500
    platform.METRICS.add(status, 0)
    vitals.note("request", 0, status < 500)
    user = getattr(request.state, "user", None) or {}
    # Paths, table names and addresses of other services are for the administrator only. Everybody else gets a number to name.
    detail = f"{type(exc).__name__}: {exc}" if user.get("role") == "admin" else f"Reference {getattr(request.state, 'rid', '')}"
    # This answer does not pass the middleware above, so it carries the common headers itself.
    return JSONResponse(error_body(code, detail), status_code=status, headers={"X-Request-ID": getattr(request.state, "rid", ""), "X-Content-Type-Options": "nosniff", "X-Frame-Options": "SAMEORIGIN", "Cache-Control": "private, no-store"})


def _geometry(body: schemas.GeometryIn) -> dict:
    try:
        return bbox_to_polygon(*body.bbox) if body.bbox else normalize_geometry(body.geometry)
    except ROIError as exc:
        raise ApiError(400, "invalid_input", str(exc), message=str(exc))


def _page(items: list, total: int, page: int, page_size: int) -> dict:
    return {"items": items, "total": total, "page": page, "page_size": page_size}


# ============================================================================ health & metadata

@app.get("/api/health", tags=["system"])
def health(request: Request):
    """Public liveness check; paths and job ids are only shown to signed-in users."""
    base = {"status": "ok", "version": __version__, "event_schema": EVENT_SCHEMA_VERSION}
    if request.state.user is None:
        return base
    if auth.ROLE.get() != "admin":          # paths of the server are nobody else's business
        return base
    return base | {"database": str(event_store.DB_PATH), "data_dir": str(storage.data_dir()),
            "job_workers": RUNNER.workers, "active_jobs": len(RUNNER.active)}


@app.get("/api/health/ready", tags=["system"])
def ready():
    """Readiness: the database takes writes and the data folder can be written. 503 when one of them fails."""
    checks = {}
    try:
        with event_store._connect_main() as c:
            c.begin_write()
            c.rollback()
        checks["database"] = "ok"
    except Exception as exc:
        checks["database"] = type(exc).__name__
    try:
        p = storage.base_dir() / f".ready_{uuid.uuid4().hex[:8]}"
        p.write_bytes(b"1")
        p.unlink()
        checks["storage"] = "ok"
    except OSError as exc:
        checks["storage"] = type(exc).__name__
    ok = set(checks.values()) == {"ok"}
    return JSONResponse({"status": "ready" if ok else "not_ready", "checks": checks}, status_code=200 if ok else 503)


@app.get("/api/meta", tags=["system"])
def meta():
    """Everything the frontend needs to build forms: presets, analysis types, data sources, indices, defaults, enums."""
    return catalog.meta() | {"context_available": {"ohsome": bool(SETTINGS.ohsome_enabled)}}


@app.get("/api/providers/status", tags=["system"])
def providers_status(check: bool = Query(False, description="Also probe each catalogue over the network (≈5 s timeout each).")):
    import requests

    s = cdse.credential_status()
    out = {
        "planetary_computer": {"label": "Microsoft Planetary Computer (Sentinel-2 L2A, Landsat C2 L2, land cover)",
                               "auth": "none", "configured": True},
        "copernicus_dataspace": {"label": "Copernicus Data Space Ecosystem", "catalogue": "public",
                                 "s3_keys_configured": s["s3_keys"], "account_configured": s["account"],
                                 "pixel_reads": "ready" if s["s3_keys"] else "needs CDSE_S3_ACCESS_KEY / CDSE_S3_SECRET_KEY in the backend .env",
                                 "product_download": "ready" if s["account"] else "needs CDSE_USERNAME / CDSE_PASSWORD"},
        "ohsome": {"label": "OpenStreetMap history (ohsome API v2)", "configured": SETTINGS.ohsome_enabled,
                   "note": None if SETTINGS.ohsome_enabled else "needs a free OHSOME_API_KEY in the backend .env"},
        "checked": check,
    }
    if check:
        for key, url in (("planetary_computer", SETTINGS.stac_url), ("copernicus_dataspace", cdse.STAC_URL)):
            t0 = time.perf_counter()
            try:
                r = requests.get(url, timeout=5)
                out[key]["reachable"] = r.ok
                out[key]["http_status"] = r.status_code
            except Exception as exc:  # report, never raise
                out[key]["reachable"] = False
                out[key]["probe_error"] = f"{type(exc).__name__}: {str(exc)[:160]}"
            out[key]["probe_ms"] = round(1000 * (time.perf_counter() - t0))
    return out


@app.post("/api/geometry/validate", response_model=schemas.GeometryInfo, tags=["rois"])
def validate_geometry(body: schemas.GeometryIn):
    """Normalise a GeoJSON upload or bounding box into one WGS84 Polygon/MultiPolygon and describe it."""
    g = _geometry(body)
    a = area_km2(g)
    lon, lat = roi_centroid(g)
    warnings = []
    if a > SETTINGS.max_roi_km2:
        warnings.append(f"Area {a:.0f} km² exceeds the limit of {SETTINGS.max_roi_km2:.0f} km² for one analysis. Use a large-area analysis, which splits it into tiles.")
    elif a > 400:
        warnings.append("Large area: the analysis grid will be coarsened so each cell is larger than the sensor's native pixel.")
    if a < 0.05:
        warnings.append("Very small area: only a few satellite pixels fall inside it.")
    return {"geometry": g, "area_km2": round(a, 4), "bbox": list(roi_bounds(g)), "centroid": [lon, lat],
            "utm_epsg": utm_epsg(lon, lat), "warnings": warnings}


# ============================================================================ ROIs

def _roi_out(r: dict) -> dict:
    try:
        r = r | {"area_km2": round(area_km2(r["geometry"]), 4)}
    except Exception:
        pass
    return r


@app.get("/api/rois", tags=["rois"])
def list_rois(watch_only: bool = False):
    return [_roi_out(r) for r in event_store.list_rois(watch_only=watch_only)]


@app.post("/api/rois", status_code=201, tags=["rois"])
def create_roi(body: schemas.RoiCreate):
    g = _geometry(body)
    existing = event_store.find_roi_by_geometry(g)
    roi_id = event_store.save_roi(body.name, g, watch=body.watch, collection=body.sensor, max_cloud=body.max_cloud,
                                  roi_id=existing["roi_id"] if existing else None)
    return _roi_out(event_store.get_roi(roi_id))


@app.get("/api/rois/{roi_id}", tags=["rois"])
def get_roi(roi_id: str):
    r = event_store.get_roi(roi_id)
    if not r:
        raise ApiError(404, "not_found", f"ROI {roi_id} not found")
    return _roi_out(r) | {"runs": [{k: v for k, v in run.items() if k != "observations"} for run in event_store.list_runs(roi_id)],
                          "event_count": event_store.count_change_events(roi_id=roi_id)}


@app.post("/api/rois/{roi_id}/check", tags=["rois"])
def check_roi(roi_id: str):
    """Watchlist: ask the catalogue for acquisitions newer than the last one seen (one manual look; scheduled checks are under /api/monitors)."""
    r = event_store.get_roi(roi_id)
    if not r:
        raise ApiError(404, "not_found", f"ROI {roi_id} not found")
    res = check_for_new_observations(r)
    return {"roi_id": roi_id, "checked_from": res["checked_from"], "new_observations": [o.summary() for o in res["new_observations"]]}


# ============================================================================ catalogue search

@app.post("/api/observations/search", tags=["observations"])
def search(body: schemas.SearchRequest):
    """Catalogue search (synchronous, typically 2–20 s). Returns every unique observation, removed duplicates, quarters
    without data and the automatic selection for the chosen strategy. The result is cached under `search_id` so an
    investigation can reuse exactly these observations."""
    g = _geometry(body)
    if body.end <= body.start:
        raise ApiError(400, "invalid_input", "end <= start", message="The end date must be after the start date.")
    if body.end > date.today():
        raise ApiError(400, "invalid_input", "end in future", message="The end date cannot be in the future.")
    params = InvestigationParams("search", g, body.start, body.end, sensor=body.sensor, max_cloud=body.max_cloud, season_months=body.season_months or [])
    found = discover(params, max_items=body.max_items)
    obs = found["observations"]
    if not obs:
        raise ApiError(404, "no_observations", f"0 items for {body.sensor} {body.start}..{body.end} cloud<={body.max_cloud}")
    auto = select_observations(obs, body.strategy, body.max_observations, body.season_months or None)
    search_id = "SRCH-" + uuid.uuid4().hex[:10].upper()
    storage.save_search(search_id, found, body.model_dump(mode="json") | {"geometry": g})
    return {
        "search_id": search_id, "sensor": found["sensor"], "provider": found["provider"],
        "catalogue_count": found["catalogue_count"], "unique_count": len(obs), "truncated": found["truncated"],
        "removed": found["removed"], "gaps_quarter": found["gaps_quarter"],
        "gaps_month": coverage_gaps(obs, body.start, body.end, "month", body.season_months or None),
        "observations": [o.summary() for o in obs],
        "auto_selected": [o.item_id for o in auto],
        "note": "Dates are acquisition dates (when the satellite imaged the area), not catalogue publication or processing dates.",
    }


# ============================================================================ investigations (async jobs)

def _job_out(j: dict) -> dict:
    rd = storage.run_dir(j["job_id"])
    return {"investigation_id": j["job_id"], "status": j["status"], "progress": j["progress"], "message": j["message"],
            "run_id": j["run_id"], "roi_id": j["roi_id"], "roi_name": j["params"].get("roi_name"),
            "created_at": j["created_at"], "updated_at": j["updated_at"], "finished_at": j["finished_at"], "error": auth.shown_error(j["error"]), "attempts": j["attempts"], "next_try_at": j["not_before"],
            "params": {k: v for k, v in j["params"].items() if k != "geometry"},
            "results_available": (rd / "manifest.json").exists()}


@app.post("/api/investigations", status_code=202, response_model=schemas.Job, tags=["investigations"])
def create_investigation(body: schemas.InvestigationCreate, request: Request, sync: bool = Query(False, include_in_schema=False)):
    """Start an asynchronous investigation. Poll GET /api/investigations/{id} until status is succeeded or failed."""
    g = _geometry(body)
    if body.analysis_type == "osm_context":
        raise ApiError(400, "invalid_input", "osm_context", message="OpenStreetMap context is a lookup, not an investigation: use Advanced › Context.")
    profile = get_profile(body.sensor)
    if body.index not in profile.supported_indices:
        raise ApiError(400, "invalid_input", f"{body.index} not in {profile.supported_indices}",
                       message=f"{body.index.upper()} cannot be computed from {profile.display_name}.")
    if body.end <= body.start or body.end > date.today():
        raise ApiError(400, "invalid_input", "dates", message="Choose an end date after the start date and not in the future.")
    a = area_km2(g)
    if a > SETTINGS.max_roi_km2:
        raise ApiError(400, "invalid_input", f"{a:.0f} km²", message=f"The area ({a:.0f} km²) exceeds the limit of {SETTINGS.max_roi_km2:.0f} km² for one analysis. Use a large-area analysis, which splits it into tiles.")
    platform.check_quota(auth.current(request))
    req = body.model_dump(mode="json", exclude={"geometry", "bbox"}) | {"geometry": g}
    req["extra_indices"] = [i for i in req["extra_indices"] if i in profile.supported_indices]
    inv_id = event_store.create_job(new_investigation_id(), "investigation", req, created_by=(request.state.user or {}).get("username"))["job_id"]     # an equal request that still runs is joined
    RUNNER.submit(inv_id, req, sync=sync)
    return _job_out(event_store.get_job(inv_id))


@app.get("/api/investigations", tags=["investigations"])
def list_investigations(page: int = Query(1, ge=1), page_size: int = Query(20, ge=1, le=100)):
    jobs = event_store.list_jobs("investigation", limit=page_size, offset=(page - 1) * page_size)
    return _page([_job_out(j) for j in jobs], event_store.count_jobs("investigation"), page, page_size)


def _job_or_404(inv_id: str) -> dict:
    try:
        storage.safe_name(inv_id)
    except ValueError:
        raise ApiError(400, "invalid_input", "bad id")
    j = event_store.get_job(inv_id)
    if not j:
        raise ApiError(404, "not_found", f"Investigation {inv_id} not found")
    return j


def _manifest(inv_id: str) -> dict:
    j = _job_or_404(inv_id)
    p = storage.run_dir(inv_id) / "manifest.json"
    if not p.exists():
        status = j["status"]
        msg = "Results are not ready yet." if status in ("queued", "running") else "This investigation has no results."
        raise ApiError(409 if status in ("queued", "running") else 404, "not_found", status, message=msg)
    m = storage.read_json(p)
    if m.get("kind") == "scan_part":
        raise ApiError(409, "scan_part", inv_id, message="This is one part of a town scan. It stores its changes only, which are on the map. Draw a small area and use “Detailed analysis” to get all maps and files.")
    return m


def _spectral(inv_id: str) -> dict:
    m = _manifest(inv_id)
    if m.get("kind") == "radar":
        raise ApiError(400, "invalid_input", "radar", message="This tool needs optical images; this analysis used radar only.")
    if m.get("kind") == "landcover":
        raise ApiError(400, "invalid_input", "landcover",
                       message="This tool works on satellite-index investigations; a land-cover comparison has its own results page.")
    return m


@app.get("/api/investigations/{inv_id}", response_model=schemas.Job, tags=["investigations"])
def get_investigation(inv_id: str):
    return _job_out(_job_or_404(inv_id))


@app.get("/api/investigations/{inv_id}/observations", tags=["investigations"])
def investigation_observations(inv_id: str):
    m = _manifest(inv_id)
    if m.get("kind") == "landcover":
        raise ApiError(404, "not_found", "landcover", message="A land-cover comparison uses annual maps, not individual satellite observations.")
    return {"scenes": m["scenes"], "observation_timeline": m["observation_timeline"], "processing_log": m["processing_log"],
            "time_series": m["time_series"], "gaps_quarter": m["overview"]["gaps_quarter"]}


@app.get("/api/investigations/{inv_id}/results", tags=["investigations"])
def investigation_results(inv_id: str):
    """Full results manifest: overview, data quality, headline (first vs last) comparison with classes, sectors,
    histogram and change outlines, change history, time series, pairs, events of this run, layer URLs and exports."""
    m = _manifest(inv_id)
    base = f"/api/investigations/{inv_id}"
    m["layer_base_url"] = f"{base}/layers/"
    m["export_base_url"] = f"{base}/exports/"
    if m.get("kind") in ("landcover", "prediction"):
        return m
    now = event_store.get_change_events([x["event_id"] for x in m["events"]])
    m["events"] = [event_summary(now[x["event_id"]]) for x in m["events"] if x["event_id"] in now] or m["events"]
    return m


@app.get("/api/investigations/{inv_id}/compare", tags=["investigations"])
def investigation_compare(inv_id: str, before: str, after: str, index: str | None = None,
                          threshold: float | None = Query(None, gt=0, le=2), moderate_threshold: float | None = Query(None, gt=0, le=2),
                          sectors: int = Query(3, ge=2, le=5), palette: str | None = None):
    """Advanced: compare any two processed dates (labels from `scenes[].label`) with any index/threshold."""
    m = _spectral(inv_id)
    if moderate_threshold is not None and moderate_threshold >= (threshold or m["threshold"]):
        raise ApiError(400, "invalid_input", "moderate >= threshold", message="The moderate level must be smaller than the threshold.")
    try:
        out = compare_any(inv_id, m, before, after, index=index, threshold=threshold, moderate_threshold=moderate_threshold,
                          sectors=sectors, palette=palette)
    except KeyError as exc:
        raise ApiError(400, "invalid_input", str(exc), message="Unknown date. Choose one of the processed observation dates.")
    out["layer_base_url"] = f"/api/investigations/{inv_id}/layers/"
    return out


@app.get("/api/investigations/{inv_id}/history", tags=["investigations"])
def investigation_history(inv_id: str, index: str | None = None, threshold: float | None = Query(None, gt=0, le=2),
                          sectors: int = Query(3, ge=2, le=5)):
    """Advanced: 'when did each place change?' recomputed for any index/threshold/sector grid."""
    m = _spectral(inv_id)
    out = history_any(inv_id, m, index=index, threshold=threshold, sectors=sectors)
    out["layer_base_url"] = f"/api/investigations/{inv_id}/layers/"
    return out


@app.get("/api/investigations/{inv_id}/inspect", tags=["investigations"])
def investigation_inspect(inv_id: str, lat: float = Query(ge=-90, le=90), lon: float = Query(ge=-180, le=180),
                          before: str | None = None, after: str | None = None, index: str | None = None,
                          threshold: float | None = None, moderate_threshold: float | None = None):
    """Pixel inspection: every index on every processed date at one location (from the run's own rasters)."""
    from terramind.comparison import inspect_point

    m = _spectral(inv_id)
    grid = storage.grid_from_dict(storage.read_json(storage.run_dir(inv_id) / "grid.json"))
    scenes = storage.SCENES.get(inv_id, m)
    return inspect_point(lat, lon, scenes, grid, index=index or m["index"], threshold=threshold or m["threshold"],
                         moderate_threshold=moderate_threshold if moderate_threshold is not None else m.get("moderate_threshold"),
                         before_label=before, after_label=after, sectors=m["overall"]["sectors"])


def _file(inv_id: str, sub: str, name: str) -> Path:
    _job_or_404(inv_id)
    try:
        storage.safe_name(name)
    except ValueError:
        raise ApiError(400, "invalid_input", "bad file name")
    p = storage.run_dir(inv_id) / sub / name
    if not p.is_file():
        raise ApiError(404, "not_found", f"{sub}/{name} not found")
    return p


@app.get("/api/investigations/{inv_id}/layers/{name}", tags=["investigations"])
def layer(inv_id: str, name: str):
    return FileResponse(_file(inv_id, "layers", name), media_type="image/png", headers={"Cache-Control": "private, max-age=86400"})


EXPORT_TYPES = {".html": "text/html", ".json": "application/json", ".geojson": "application/geo+json", ".csv": "text/csv",
                ".tif": "image/tiff", ".gif": "image/gif"}


@app.get("/api/investigations/{inv_id}/exports/{name}", tags=["reports"])
def export_file(inv_id: str, name: str, download: bool = True):
    p = _file(inv_id, "exports", name)
    media = EXPORT_TYPES.get(p.suffix, "application/octet-stream")
    fname = f"geopulse_{inv_id}_{name}"
    if not download and p.suffix == ".html":
        return HTMLResponse(p.read_text(encoding="utf-8"))
    return FileResponse(p, media_type=media, filename=fname)


@app.get("/api/reports/{inv_id}", tags=["reports"])
def report(inv_id: str):
    """Self-contained HTML report of an investigation (images embedded). Print → Save as PDF for a PDF copy."""
    rd = storage.run_dir(inv_id)
    if (rd / "exports" / "landcover_report.html").exists():
        return HTMLResponse(_file(inv_id, "exports", "landcover_report.html").read_text(encoding="utf-8"))
    try:  # v0.6.0 layout, rendered from the stored manifest so older investigations get it too
        from .report_v2 import build_report
        return HTMLResponse(build_report(rd, _manifest(inv_id)))
    except ApiError:
        raise
    except Exception:
        log.exception("Report re-rendering failed for %s; serving the stored file", inv_id)
        return HTMLResponse(_file(inv_id, "exports", "report.html").read_text(encoding="utf-8"))


def _run_card(j: dict, m: dict) -> dict:
    """Compact, comparable facts of one finished investigation (used by the region dashboard)."""
    base = {"investigation_id": j["job_id"], "created_at": j["created_at"], "data_origin": m.get("data_origin"),
            "analysis_type": (m.get("params") or {}).get("analysis_type")}
    if m.get("kind") == "landcover":
        r = m["result"]
        return base | {"kind": "landcover", "analysis_type": "landcover", "source": "io-lulc-annual-v02", "resolution_m": 10,
                       "period": [str(m["year_before"]), str(m["year_after"])], "observations": 2,
                       "comparable_pct": r["comparable_pct_of_roi"], "changed_pct": r["changed_pct_of_comparable"],
                       "changed_ha": r["changed_area_ha"],
                       "to_built_ha": next((g["area_ha"] for g in r["groups"] if g["key"] == "to_built"), None),
                       "area_ha": r["roi_area_ha"]}
    s, o = m["overall"]["summary"], m["overview"]
    return base | {"kind": "spectral", "analysis_type": base["analysis_type"] or {"ndvi": "vegetation", "mndwi": "water", "ndbi": "builtup"}.get(m["index"]),
                   "source": m["sensor"]["key"], "resolution_m": m["grid"].get("cell_size_m"), "index": m["index"],
                   "period": [o["first_date"], o["last_date"]], "observations": o["processed_observations"],
                   "comparable_pct": s["comparable_pct_of_roi"], "changed_pct": s["changed_pct"],
                   "decrease_ha": s["decrease_ha"], "increase_ha": s["increase_ha"], "net_change_ha": s["net_change_ha"],
                   "median_before": s["median_before"], "median_after": s["median_after"], "data_quality": o["data_quality"]["level"],
                   "events_created": o["events_created"], "area_ha": s["roi_area_ha"]}


_cards: dict[tuple, dict] = {}


def _card_of(j: dict) -> dict | None:
    """Result files are large and never change after the analysis, so each one is read once."""
    p = storage.run_dir(j["job_id"]) / "manifest.json"
    try:
        key = (str(p), p.stat().st_mtime_ns)
        if key not in _cards:
            if len(_cards) > 5000:
                _cards.clear()
            _cards[key] = _run_card(j, storage.read_json(p))
        return _cards[key]
    except FileNotFoundError:
        return None
    except Exception:
        log.exception("The results of %s cannot be read and are missing from the region summary", j["job_id"])
        return None


def _regions(limit: int) -> list[dict]:
    regions: dict[str, dict] = {}
    for j in event_store.list_jobs("investigation", limit=limit):
        if j["status"] != "succeeded":
            continue
        card = _card_of(j)
        if card is None:
            continue
        name = j["params"].get("roi_name") or "Unnamed area"
        reg = regions.setdefault(name, {"name": name, "latest": {}, "investigations": 0,
                                        "bbox": list(roi_bounds(j["params"]["geometry"])) if j["params"].get("geometry") else None})
        reg["investigations"] += 1
        key = f"{card['analysis_type']}|{card['source']}"
        if key not in reg["latest"]:  # list_jobs is newest first
            reg["latest"][key] = card
    return [r | {"latest": list(r["latest"].values())} for r in regions.values()]


@app.get("/api/regions/summary", tags=["reports"])
def regions_summary(limit: int = Query(500, ge=1, le=5000)):
    """Region dashboard: for every area name, the latest succeeded investigation of each analysis type and data source."""
    out = memo.remember("region summary", (limit,), lambda: _regions(limit))
    return {"regions": sorted(out, key=lambda r: r["name"]),
            "comparison_rules": [
                "Only results with the same analysis type and the same data source (same pixel size) are placed side by side.",
                "Regions differ in size, climate, season of the images and number of images, so a larger changed share does not mean 'more development'.",
                "Shares use each region's own compared area as the denominator; hectares depend on region size.",
                "Land-cover results come from a third-party annual map and are never mixed with spectral-index results.",
            ]}


@app.get("/api/runs", tags=["reports"])
def runs(limit: int = Query(50, ge=1, le=500)):
    return [{k: v for k, v in r.items() if k != "observations"} for r in event_store.list_runs(limit=limit)]


# ============================================================================ Change Events

@app.get("/api/events/legacy", tags=["events"])
def legacy_events(limit: int = Query(500, ge=1, le=5000)):
    """v0.2 change register (table `change_events`), kept readable for backward compatibility."""
    return event_store.list_events(limit)


app.include_router(workspace.router)
app.include_router(register.router)      # before /api/events/{event_id}


def _event_or_404(event_id: str) -> dict:
    ev = event_store.get_change_event(event_id)
    if not ev:
        raise ApiError(404, "not_found", f"Event {event_id} not found")
    return ev


def _one_at_a_time(fn):
    """Reading an event, changing and saving it is one step: two people, or a person and an analysis, cannot overwrite each other's change."""
    @wraps(fn)
    def run(*a, **k):
        with event_store.lock("linking"):
            try:
                return fn(*a, **k)
            finally:
                sites.settle()
    return run


@app.get("/api/events/{event_id}", tags=["events"])
def get_event(event_id: str):
    ev = _event_or_404(event_id)
    ev["allowed_transitions"] = sorted(event_engine.ALLOWED_TRANSITIONS.get(ev["lifecycle_state"], []))
    return ev


@app.patch("/api/events/{event_id}", tags=["events"])
@_one_at_a_time
def patch_event(event_id: str, body: schemas.EventPatch, request: Request):
    """Lifecycle transition, review status, note and/or hypothesis, applied through `event_engine` (logged in history)."""
    ev, body.actor = _event_or_404(event_id), auth.name_of(request, body.actor)
    try:
        if body.lifecycle_state:
            event_engine.transition(ev, body.lifecycle_state, body.actor, body.note or "")
        if body.review_status:
            event_engine.review(ev, body.review_status, body.actor, body.note or "")
        if body.note and not (body.lifecycle_state or body.review_status):
            event_engine.add_note(ev, body.note, body.actor)
        if body.hypothesis and body.hypothesis.strip():
            event_engine.add_hypothesis(ev, body.hypothesis.strip(), body.actor)
    except EventError as exc:
        raise ApiError(409, "conflict", str(exc), message=str(exc))
    event_store.upsert_change_event(ev)
    return get_event(event_id)


@app.post("/api/events/{event_id}/merge", tags=["events"])
@_one_at_a_time
def merge_event(event_id: str, body: schemas.MergeRequest, request: Request):
    body.actor = auth.name_of(request, body.actor)
    primary, secondary = _event_or_404(event_id), _event_or_404(body.other_event_id)
    try:
        primary, secondary = event_engine.merge_events(primary, secondary, body.actor, body.note)
    except EventError as exc:
        raise ApiError(409, "conflict", str(exc), message=str(exc))
    event_store.upsert_change_event(primary)
    event_store.upsert_change_event(secondary)
    return {"primary": get_event(event_id), "secondary_event_id": secondary["event_id"]}


@app.post("/api/events/{event_id}/split", tags=["events"])
@_one_at_a_time
def split_event(event_id: str, body: schemas.SplitRequest, request: Request):
    body.actor = auth.name_of(request, body.actor)
    ev = _event_or_404(event_id)
    try:
        parent, child = event_engine.split_event(ev, body.detection_ids, body.actor, body.note)
    except EventError as exc:
        raise ApiError(409, "conflict", str(exc), message=str(exc))
    event_store.upsert_change_event(parent)
    event_store.upsert_change_event(child)
    return {"parent": get_event(event_id), "child_event_id": child["event_id"]}


@app.post("/api/events/{event_id}/evidence/landcover", tags=["events"])
def event_landcover(event_id: str, request: Request, actor: str = "analyst"):
    """Attach Impact Observatory land-cover composition (context, not ground truth) for the event's first and last year."""
    from terramind.landcover_service import class_composition, find_item, landcover_evidence, open_landcover_catalog, read_landcover
    from terramind.raster_analysis import make_grid, roi_mask

    actor = auth.name_of(request, actor)
    ev = _event_or_404(event_id)
    cat = open_landcover_catalog()
    g = make_grid(ev["geometry"], 10.0, 600)
    msk = roi_mask(ev["geometry"], g)
    done, found = set(), []
    ow = ev.get("onset_window") or {}
    for when in (ow.get("after") or ev["first_observed_at"], ev["last_observed_at"]):
        item, yr = find_item(cat, ev["geometry"], int(when[:4]))
        if item is None or yr in done:
            continue
        done.add(yr)
        comp = class_composition(read_landcover(item, g), msk, g.pixel_area_m2)
        found.append(landcover_evidence(comp, yr, item.id, f"event polygon {ev['event_id']}"))
    with event_store.lock("linking"):
        ev = _event_or_404(event_id)        # read again: reading the maps took a while
        for e in found:
            event_engine.add_evidence(ev, e, actor)
        event_store.upsert_change_event(ev)
    return get_event(event_id)


# ============================================================================ context, Copernicus, tools

@app.post("/api/context/landcover", tags=["context"])
def context_landcover(body: schemas.LandcoverRequest):
    from terramind.landcover_service import class_composition, find_item, open_landcover_catalog, read_landcover
    from terramind.raster_analysis import make_grid, roi_mask

    g = _geometry(body)
    cat = open_landcover_catalog()
    grid = make_grid(g, 10.0, 800)
    msk = roi_mask(g, grid)
    out = []
    for yr in dict.fromkeys(body.years):
        item, y = find_item(cat, g, yr)
        if item is None:
            out.append({"year": y, "available": False})
            continue
        out.append({"year": y, "available": True, "item_id": item.id,
                    "composition": class_composition(read_landcover(item, grid), msk, grid.pixel_area_m2)})
    return {"source": "Impact Observatory / Esri 10 m Annual LULC (io-lulc-annual-v02), CC-BY-4.0", "years": out,
            "caveat": "Land cover is a model output with its own errors; use it as context, not ground truth."}


@app.post("/api/context/osm-roads", tags=["context"])
def context_osm(body: schemas.OsmRequest):
    from terramind.ohsome_service import feature_length_series

    if not SETTINGS.ohsome_enabled:
        raise ApiError(400, "authentication", "OHSOME_API_KEY missing", message="The ohsome API v2 needs a free API key in the backend .env (OHSOME_API_KEY).")
    g = _geometry(body)
    res = feature_length_series(g, body.start.replace(month=1, day=1), body.end, api_key=SETTINGS.ohsome_api_key, base_url=SETTINGS.ohsome_api_url)
    return res | {"caveat": "Mapped length reflects OpenStreetMap editing history, not construction dates. © OpenStreetMap contributors (ODbL)."}


@app.get("/api/copernicus/status", tags=["copernicus"])
def copernicus_status():
    return cdse.provider_status()


@app.post("/api/copernicus/sentinel1/search", tags=["copernicus"])
def copernicus_s1(body: schemas.S1SearchRequest):
    """Sentinel-1 GRD radar catalogue search (catalogue listing)."""
    g = _geometry(body)
    items = cdse.search_sentinel1(cdse.open_catalog(), g, body.start, body.end, max_items=body.max_items)
    return {"items": items, "count": len(items), "note": "Copernicus catalogue listing. Radar change analysis runs from an investigation with the detector 'sar' (AWS open data)."}


@app.post("/api/tools/compare-images", tags=["tools"])
def compare_images(before: UploadFile = File(...), after: UploadFile = File(...), threshold: float = Query(0.18, ge=0.05, le=0.5)):
    """Non-geospatial fallback: pixel difference of two ordinary images. No georeferencing, index or area."""
    import base64

    from terramind.raster_analysis import compare_uploaded_images
    from terramind.visualization import png_bytes

    if (before.size or 0) > 15e6 or (after.size or 0) > 15e6:
        raise ApiError(413, "invalid_input", "file too large", message="Each image must be smaller than 15 MB.")
    try:
        r = compare_uploaded_images(before.file, after.file, threshold)
    except ValueError as e:
        raise ApiError(422, "invalid_input", "picture", message=str(e)) from None

    def b64(a):
        return "data:image/png;base64," + base64.b64encode(png_bytes(a)).decode()
    return {"changed_pct": r["changed_pct"], "note": r["note"], "before": b64(r["before_rgb"]), "after": b64(r["after_rgb"]),
            "difference": b64(r["heatmap"])}


app.include_router(projects_api.router)
app.include_router(platform.router)
app.include_router(explore.router)
app.include_router(actions.router)
app.include_router(assistant.router)


@app.api_route("/api/{rest:path}", methods=["GET", "POST", "PUT", "PATCH", "DELETE"], include_in_schema=False)
def unknown_address(rest: str, request: Request):
    """Without this an unknown API address would return the web page for "not found"."""
    path = request.url.path.rstrip("/")
    allowed = {m.upper() for p, methods in app.openapi()["paths"].items() if re.fullmatch(re.sub(r"\\\{[^}]*\\\}", "[^/]+", re.escape(p)), path) for m in methods}
    if allowed:
        raise ApiError(405, "method_not_allowed", f"{request.method} not in {', '.join(sorted(allowed))}")
    raise ApiError(404, "not_found", f"/api/{rest}", message="There is no such API address. See /api/docs.")


# ============================================================================ optional static frontend

_FRONTEND = Path(os.environ.get("TERRAMIND_FRONTEND_DIR") or PROJECT_ROOT / "frontend" / "out")
if _FRONTEND.is_dir() and os.environ.get("TERRAMIND_SERVE_FRONTEND", "1") != "0":
    app.mount("/", web.Pages(directory=_FRONTEND, html=True), name="frontend")
