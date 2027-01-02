"""API routes added in GeoPulse 1.0: sign-in, place search, large areas, predictions, monitoring, AI, reports, system health."""
from __future__ import annotations

from datetime import datetime, timezone
import json
import math
import os
import shutil
import threading
import time
from typing import Any, Literal

from fastapi import APIRouter, Query, Request, Response
from pydantic import BaseModel, Field, field_validator

from terramind import __version__, accounts, automation, db, event_store, gazetteer, llm, memo, monitoring, projects, questions, rag, tiling, vitals
from terramind.detectors import CNN_MAX_CELL_M
from terramind.geo import ROIError, area_km2, bbox_to_polygon, normalize_geometry
from terramind.sensors import get_profile

from . import auth, handlers, schemas, storage, web
from .errors import ApiError
from .jobs import RUNNER

router = APIRouter(prefix="/api")
STARTED = time.time()


def _geometry(body: schemas.GeometryIn) -> dict:
    try:
        return bbox_to_polygon(*body.bbox) if body.bbox else normalize_geometry(body.geometry)
    except ROIError as exc:
        raise ApiError(400, "invalid_input", str(exc), message=str(exc))


def check_quota(user: dict) -> None:
    """A full queue, or one person with too many unfinished jobs, gets a clear answer instead of a job that never starts."""
    if event_store.job_counts().get("queued", 0) >= int(os.environ.get("GEOPULSE_MAX_QUEUE", "500")):
        raise ApiError(429, "busy")
    if user["role"] == "admin":
        return
    most = int(os.environ.get("GEOPULSE_JOBS_PER_USER", "20" if user["role"] == "analyst" else "4"))
    if projects.active_jobs_of(user["username"]) >= most:
        raise ApiError(429, "busy", f"{most} unfinished jobs", message=f"You already have {most} unfinished jobs. Wait for one to finish or cancel one.")


def _submit(kind: str, prefix: str, params: dict, user: dict, job_id: str | None = None) -> str:
    import uuid

    check_quota(user)
    jid = job_id or f"{prefix}-" + uuid.uuid4().hex[:10].upper()
    jid = event_store.create_job(jid, kind, params, created_by=user["username"])["job_id"]       # the number of an equal job when one still waits or runs
    RUNNER.submit(jid, params)
    return jid


def job_out(j: dict) -> dict:
    return {k: j[k] for k in ("job_id", "kind", "status", "progress", "message", "error", "created_at", "updated_at", "finished_at", "created_by", "parent_id", "attempts", "priority")} | {"error": auth.shown_error(j["error"]), "next_try_at": j["not_before"], "name": j["params"].get("roi_name") or j["params"].get("question")}


def _job(job_id: str, kind: str | None = None) -> dict:
    j = event_store.get_job(job_id)
    if not j or (kind and j["kind"] != kind):
        raise ApiError(404, "not_found", f"{job_id} not found")
    return j


# ============================================================================ sign-in and users

class Login(BaseModel):
    username: str = Field(max_length=60)
    password: str = Field(max_length=200)


class Setup(Login):
    code: str = Field(max_length=40)


class UserIn(BaseModel):
    username: str = Field(max_length=60)
    password: str = Field(max_length=200)
    role: Literal["viewer", "analyst", "admin"] = "viewer"
    email: str | None = Field(default=None, max_length=200)


class UserPatch(BaseModel):
    role: Literal["viewer", "analyst", "admin"] | None = None
    disabled: bool | None = None
    shared_access: bool | None = None
    password: str | None = Field(default=None, max_length=200)
    email: str | None = Field(default=None, max_length=200)


class PasswordChange(BaseModel):
    current: str = Field(max_length=200)
    new: str = Field(max_length=200)


def _guard(fn, *a, **k):
    try:
        return fn(*a, **k)
    except accounts.AccountError as exc:
        raise ApiError(400, "invalid_input", str(exc), message=str(exc))


def _signed_in(request: Request, response: Response, username: str, password: str) -> dict:
    try:
        token, user = accounts.login(username, password, request.headers.get("user-agent", ""))
    except accounts.AccountError as exc:
        accounts.audit(username[:60], "login_failed", web.client_address(request))
        raise ApiError(401, "sign_in_failed", str(exc), message=str(exc))
    secure = request.url.scheme == "https" or request.headers.get("x-forwarded-proto") == "https"
    response.set_cookie(auth.COOKIE, token, max_age=accounts.SESSION_DAYS * 86400, httponly=True, samesite="lax", secure=secure, path="/")
    accounts.audit(user["username"], "login", web.client_address(request))
    # A page gets the cookie only, which its scripts cannot read. Scripts outside of a browser get the token.
    browser = request.headers.get("origin") or request.headers.get("sec-fetch-site")
    return {"user": user} if browser else {"user": user, "token": token}


@router.get("/auth/state", tags=["accounts"])
def auth_state(request: Request):
    return {"auth_enabled": auth.enabled(), "user": request.state.user, "setup_needed": auth.enabled() and accounts.count_users() == 0, "registration": accounts.registration()}


@router.post("/auth/setup", tags=["accounts"])
def auth_setup(body: Setup, request: Request, response: Response):
    """Create the first admin. The one-time code is in the server log and in <data folder>/setup_code.txt."""
    import hmac

    if accounts.count_users():
        raise ApiError(409, "conflict", "setup done", message="The first account already exists. Sign in instead.")
    if not hmac.compare_digest(body.code.strip(), accounts.setup_code(storage.base_dir())):
        time.sleep(1)
        raise ApiError(403, "forbidden", "wrong code", message="The setup code is wrong. It is shown in the server log.")
    _guard(accounts.create_user, body.username, body.password, "admin", only_if_first=True)
    (storage.base_dir() / "setup_code.txt").unlink(missing_ok=True)
    accounts.audit(body.username, "first_admin_created")
    return _signed_in(request, response, body.username, body.password)


@router.post("/auth/login", tags=["accounts"])
def auth_login(body: Login, request: Request, response: Response):
    return _signed_in(request, response, body.username, body.password)


@router.post("/auth/logout", tags=["accounts"])
def auth_logout(request: Request, response: Response):
    tok = auth.token_of(request)
    if tok:
        accounts.logout(tok)
    response.delete_cookie(auth.COOKIE, path="/")
    return {"signed_out": True}


@router.post("/auth/password", tags=["accounts"])
def change_password(body: PasswordChange, request: Request, response: Response):
    u = auth.current(request)
    if u["user_id"] == "local":
        raise ApiError(400, "invalid_input", "auth off", message="Sign-in is switched off on this server.")
    _guard(accounts.login, u["username"], body.current)
    _guard(accounts.update_user, u["user_id"], password=body.new)
    accounts.audit(u["username"], "password_changed")
    return _signed_in(request, response, u["username"], body.new)


@router.get("/auth/sessions", tags=["accounts"])
def my_sessions(request: Request):
    """Where this account is signed in."""
    return accounts.sessions(auth.current(request)["user_id"], auth.token_of(request))


@router.delete("/auth/sessions/{session_id}", tags=["accounts"])
def end_my_session(session_id: str, request: Request):
    u = auth.current(request)
    if not accounts.end_session(u["user_id"], session_id):
        raise ApiError(404, "not_found", "session")
    accounts.audit(u["username"], "session_ended")
    return {"ended": 1}


@router.post("/admin/users/{user_id}/sign-out", tags=["accounts"])
def sign_out_user(user_id: str, request: Request):
    """Ends every sign-in of an account, for example after a lost laptop."""
    u = accounts.get_user(user_id)
    if not u:
        raise ApiError(404, "not_found", user_id)
    n = accounts.end_other_sessions(user_id, None)
    accounts.audit(auth.current(request)["username"], "signed_out_everywhere", u["username"])
    return {"ended": n}


@router.get("/admin/users", tags=["accounts"])
def users():
    return accounts.list_users()


@router.post("/admin/users", status_code=201, tags=["accounts"])
def add_user(body: UserIn, request: Request):
    u = _guard(accounts.create_user, body.username, body.password, body.role, body.email)
    accounts.audit(auth.current(request)["username"], "user_created", u["username"], role=u["role"])
    return u


@router.patch("/admin/users/{user_id}", tags=["accounts"])
def patch_user(user_id: str, body: UserPatch, request: Request):
    u = _guard(accounts.update_user, user_id, **body.model_dump(exclude_none=True))
    accounts.audit(auth.current(request)["username"], "user_changed", u["username"], fields=[k for k in body.model_dump(exclude_none=True)])
    return u


@router.get("/admin/audit", tags=["accounts"])
def audit(limit: int = Query(100, ge=1, le=1000), offset: int = Query(0, ge=0), group: Literal["sign_in", "refused", "people", "work"] | None = None, username: str | None = Query(None, max_length=60)):
    return accounts.audit_log(limit, offset, group, username)


# ============================================================================ places and large areas

@router.get("/places/search", tags=["places"])
def places(q: str = Query(min_length=1, max_length=200), limit: int = Query(8, ge=1, le=30)):
    return gazetteer.search(q, limit)


@router.get("/places/reverse", tags=["places"])
def place_reverse(lat: float = Query(ge=-90, le=90), lon: float = Query(ge=-180, le=180)):
    return {"place": gazetteer.reverse(round(lat, 4), round(lon, 4))}


@router.get("/places/{place_id}", tags=["places"])
def place(place_id: str):
    p = gazetteer.get(place_id)
    if not p:
        raise ApiError(404, "not_found", place_id)
    return p


class TilePlan(schemas.GeometryIn):
    tile_km: float = Field(default=20.0, ge=5, le=45)


class LargeArea(TilePlan):
    name: str = Field(min_length=1, max_length=100)
    analysis: dict[str, Any]
    keep: Literal["all", "changes"] = "all"     # "changes": the parts store their changes only, without maps, pictures and reports of their own
    only_missing: bool = False      # leave out the parts that were scanned before for the same period and methods


@router.post("/large-areas/plan", tags=["places"])
def plan(body: TilePlan):
    """How many tiles an area needs, before anything is started."""
    p = tiling.plan_tiles(_geometry(body), body.tile_km)
    return p | {"count": len(p["tiles"])}


@router.post("/large-areas", status_code=202, tags=["places"])
def start_large(body: LargeArea, request: Request):
    g = _geometry(body)
    plan = tiling.plan_tiles(g, body.tile_km)
    if not plan["tiles"]:
        raise ApiError(400, "invalid_input", "no land", message="This area has no land inside it.")
    # The same validation as a normal investigation, checked once against the first tile.
    a = schemas.InvestigationCreate(**(body.analysis | {"geometry": plan["tiles"][0]["geometry"], "roi_name": body.name}))
    if a.index not in get_profile(a.sensor).supported_indices:
        raise ApiError(400, "invalid_input", "index", message=f"{a.index.upper()} cannot be computed from this data source.")
    if "cnn" in a.detectors and body.tile_km * 1000 / a.max_grid_dimension > CNN_MAX_CELL_M - 1:       # coarser cells would switch the building detector off
        a.max_grid_dimension = math.ceil(body.tile_km * 1000 / (CNN_MAX_CELL_M - 1))
        if a.max_grid_dimension > 2000:
            raise ApiError(400, "invalid_input", "tile_km", message="Building detection needs tiles of 28 km or less. Choose smaller tiles.")
    analysis = a.model_dump(mode="json", exclude={"geometry", "bbox", "search_id", "selected_ids"})
    jid = _submit("large_area", "AREA", {"roi_name": body.name, "geometry": g, "tile_km": body.tile_km, "analysis": analysis} | ({"keep": body.keep} if body.keep != "all" else {}) | ({"only_missing": True} if body.only_missing else {}), auth.current(request))
    return job_out(_job(jid))


@router.get("/large-areas", tags=["places"])
def list_large(limit: int = Query(50, ge=1, le=200)):
    return [job_out(j) for j in event_store.list_jobs("large_area", limit=limit)]


@router.get("/large-areas/{job_id}", tags=["places"])
def get_large(job_id: str):
    j = _job(job_id, "large_area")
    ready = (storage.run_dir(job_id) / "large_area.json").exists()
    return job_out(j) | {"geometry": j["params"]["geometry"], "scan": handlers.scan_progress(j), "detail": handlers.large_area_summary(job_id) if ready else None}


@router.post("/large-areas/{job_id}/retry", status_code=202, tags=["places"])
def retry_large(job_id: str, request: Request):
    """Runs only the parts that ended without a result. Finished parts and their pictures on disk are used again."""
    j, me = _job(job_id, "large_area"), auth.current(request)
    if j["status"] in ("queued", "running"):
        raise ApiError(409, "conflict", j["status"], message="This scan is still at work. Failed parts can be tried again when it has ended.")
    check_quota(me)
    n = event_store.retry_children(job_id)
    if not n:
        raise ApiError(409, "conflict", "nothing to retry", message="Every part of this scan already has a result.")
    accounts.audit(me["username"], "scan_retried", job_id)
    RUNNER.submit(job_id, {})
    j = _job(job_id)
    return job_out(j) | {"scan": handlers.scan_progress(j), "retried": n}


# ============================================================================ prediction for upcoming years

class PredictionIn(schemas.GeometryIn):
    name: str = Field(min_length=1, max_length=120)
    horizons: list[int] = Field(default=[1, 3, 5], min_length=1, max_length=5)

    @field_validator("horizons")
    @classmethod
    def years(cls, v):
        if any(h < 1 or h > 10 for h in v):
            raise ValueError("Choose between 1 and 10 years ahead.")
        return sorted(set(v))


@router.post("/predictions", status_code=202, tags=["prediction"])
def start_prediction(body: PredictionIn, request: Request):
    g = _geometry(body)
    if area_km2(g) > 5000:
        raise ApiError(400, "invalid_input", "area", message="One prediction can cover up to 5,000 km². Choose a smaller area.")
    return job_out(_job(_submit("prediction", "PRED", {"roi_name": body.name, "geometry": g, "horizons": body.horizons}, auth.current(request))))


@router.get("/predictions", tags=["prediction"])
def list_predictions(limit: int = Query(50, ge=1, le=200)):
    return [job_out(j) | {"outlook": _outlook(j["job_id"])} for j in event_store.list_jobs("prediction", limit=limit)]


def _outlook(job_id: str) -> dict | None:
    """The main figures of a finished forecast for the list, read from its result file."""
    p = storage.run_dir(job_id) / "manifest.json"
    if not p.exists():
        return None
    r = storage.read_json(p)
    if r.get("status") != "ok" or not r.get("horizons"):
        return {"reason": r.get("reason"), "bbox": r["roi"]["bbox"], "area_km2": r["roi"]["area_km2"]}
    now, last = r["history"][-1], r["horizons"][-1]
    return {"bbox": r["roi"]["bbox"], "area_km2": r["roi"]["area_km2"], "from_year": now["year"], "from_ha": now["built_ha"], "to_year": last["year"], "to_ha": last["built_ha"], "low_ha": last["low_ha"], "high_ha": last["high_ha"], "tested": last["tested_horizon"]}


@router.get("/predictions/{job_id}", tags=["prediction"])
def get_prediction(job_id: str):
    j = _job(job_id, "prediction")
    p = storage.run_dir(job_id) / "manifest.json"
    base = f"/api/investigations/{job_id}"  # layers and exports share the file routes of the investigations
    return job_out(j) | {"layer_base_url": f"{base}/layers/", "export_base_url": f"{base}/exports/", "result": storage.read_json(p) if p.exists() else None}


# ============================================================================ monitoring

class Rules(BaseModel):
    """When a check sends an alert and what else it starts. Priority runs from 0 to 100."""
    min_priority: float = Field(default=20, ge=0, le=100)
    investigate_from: float | None = Field(default=None, ge=0, le=100)
    report: bool = False


class MonitorParams(BaseModel):
    rules: Rules = Rules()
    sensor: str = "sentinel-2-l2a-aws"
    index: Literal["ndvi", "ndbi", "mndwi", "ndwi"] = "ndvi"
    threshold: float = Field(default=0.2, gt=0, le=2)
    max_cloud: float = Field(default=40, ge=0, le=100)
    min_pixels: int = Field(default=6, ge=1, le=10000)
    min_clear_fraction: float = Field(default=0.3, ge=0, le=1)
    max_grid_dimension: int = Field(default=1000, ge=100, le=2000)
    resolution_m: float | None = Field(default=None, ge=5, le=1000)
    detectors: list[Literal["index", "cnn", "sar"]] = Field(default=["index"], min_length=1)

    @field_validator("sensor")
    @classmethod
    def known(cls, v):
        get_profile(v)
        return v


def _check_webhook(n: "Notify | None") -> None:
    if n and n.webhook and not monitoring._safe_webhook(n.webhook):
        raise ApiError(400, "invalid_input", "webhook", message="This web address cannot be used. It must begin with https and lead to a public server, not to one inside this network.")


class Notify(BaseModel):
    email: str | None = Field(default=None, max_length=200, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
    webhook: str | None = Field(default=None, max_length=500, pattern=r"^https://")


class MonitorIn(schemas.GeometryIn):
    name: str = Field(min_length=1, max_length=120)
    interval_minutes: int = Field(default=1440, ge=15, le=525600)
    params: MonitorParams = MonitorParams()
    notify: Notify = Notify()


class MonitorPatch(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    interval_minutes: int | None = Field(default=None, ge=15, le=525600)
    enabled: bool | None = None
    params: MonitorParams | None = None
    notify: Notify | None = None


def _monitor(mid: str) -> dict:
    m = monitoring.get(mid)
    if not m:
        raise ApiError(404, "not_found", mid)
    return m


@router.get("/monitors", tags=["monitoring"])
def list_monitors():
    return {"items": monitoring.list_all(), "scheduler": _scheduler()}


@router.post("/monitors", status_code=201, tags=["monitoring"])
def create_monitor(body: MonitorIn, request: Request):
    g = _geometry(body)
    if area_km2(g) > 2500:
        raise ApiError(400, "invalid_input", "area", message="One monitor can cover up to 2,500 km². Create several for a larger region.")
    if "cnn" in body.params.detectors:
        body.params.max_grid_dimension = max(body.params.max_grid_dimension, math.ceil(tiling.width_km(g) * 1000 / (CNN_MAX_CELL_M - 1)))
        if body.params.max_grid_dimension > 2000:
            raise ApiError(400, "invalid_input", "area", message="Building detection in a regular check works for areas up to 28 km wide. Choose a smaller area or switch it off.")
    _check_webhook(body.notify)
    u = auth.current(request)
    m = monitoring.create(body.name, g, body.interval_minutes, body.params.model_dump(), body.notify.model_dump(exclude_none=True), u["username"])
    accounts.audit(u["username"], "monitor_created", m["monitor_id"])
    return m


@router.get("/monitors/runs", tags=["monitoring"])
def monitor_runs(limit: int = Query(50, ge=1, le=500)):
    return monitoring.runs(limit=limit)


@router.get("/monitors/{mid}", tags=["monitoring"])
def get_monitor(mid: str):
    return _monitor(mid) | {"history": monitoring.runs(mid, 100)}


@router.patch("/monitors/{mid}", tags=["monitoring"])
def patch_monitor(mid: str, body: MonitorPatch, request: Request):
    _monitor(mid)
    _check_webhook(body.notify)
    d = body.model_dump(exclude_none=True)
    accounts.audit(auth.current(request)["username"], "monitor_changed", mid, fields=list(d))
    return monitoring.update(mid, **d)


@router.delete("/monitors/{mid}", tags=["monitoring"])
def delete_monitor(mid: str, request: Request):
    _monitor(mid)
    accounts.audit(auth.current(request)["username"], "monitor_deleted", mid)
    return {"deleted": monitoring.delete(mid)}


@router.post("/monitors/{mid}/run", status_code=202, tags=["monitoring"])
def run_monitor(mid: str, request: Request):
    m = _monitor(mid)
    if any(r["status"] in ("queued", "running") for r in monitoring.runs(mid, 5)):
        raise ApiError(409, "conflict", "busy", message="A check of this area is already running.")
    rid = monitoring.enqueue(m, "manual", user=auth.current(request)["username"])
    RUNNER.submit("JOB-" + rid[5:], {})
    return {"run_id": rid}


@router.get("/suggestions", tags=["monitoring"])
def suggestions(limit: int = Query(20, ge=1, le=100)):
    """Areas and changes that deserve attention, with the numbers behind each one. Kept up to date by the scheduler."""
    return automation.suggestions(limit)


@router.post("/suggestions/{sid}/dismiss", tags=["monitoring"])
def dismiss_suggestion(sid: str):
    if not automation.dismiss(sid):
        raise ApiError(404, "not_found", sid)
    return {"dismissed": True}


@router.get("/notifications", tags=["monitoring"])
def notifications(request: Request, unread: bool = False, limit: int = Query(50, ge=1, le=200)):
    return monitoring.notifications(auth.current(request)["username"], unread, limit)


class ReadIn(BaseModel):
    ids: list[int] | None = None


@router.post("/notifications/read", tags=["monitoring"])
def notifications_read(body: ReadIn, request: Request):
    return {"marked": monitoring.mark_read(auth.current(request)["username"], body.ids)}


# ============================================================================ AI: explanations, questions, agent

@router.post("/events/{event_id}/explain", status_code=202, tags=["ai"])
def explain(event_id: str, request: Request):
    """Queue an explanation; it is stored on the event (`explanation`)."""
    if not event_store.get_change_event(event_id, with_history=False):
        raise ApiError(404, "not_found", event_id)
    _need_llm()
    return job_out(_job(_submit("explain", "EXPL", {"event_id": event_id, "roi_name": f"Explain {event_id}"}, auth.current(request))))


@router.get("/ai/status", tags=["ai"])
def ai_status() -> dict[str, Any]:
    """Whether a language model answers, and whether it runs here or at an outside service. Says nothing about keys."""
    s = llm.status()["language"]
    return {"language": {"ready": s["ready"], "model": s["model"], "hosted": {"provider": s["hosted"]["provider"], "may_learn_from_data": s["hosted"]["may_learn_from_data"]} if (s.get("hosted") or {}).get("ready") else None}}


@router.post("/events/{event_id}/forecast", status_code=202, tags=["prediction"])
def event_forecast(event_id: str, request: Request):
    """Read the monthly images of the last four years for this event and calculate its forecast again."""
    if not event_store.get_change_event(event_id, with_history=False):
        raise ApiError(404, "not_found", event_id)
    return job_out(_job(_submit("event_forecast", "FCST", {"event_id": event_id, "roi_name": f"Forecast {event_id}"}, auth.current(request))))


def _need_llm() -> None:
    if not llm.status()["language"]["ready"]:
        raise ApiError(503, "ai_offline")


class Ask(BaseModel):
    question: str = Field(min_length=3, max_length=500)
    bbox: list[float] | None = Field(default=None, min_length=4, max_length=4)
    start: str | None = Field(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$")
    end: str | None = Field(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$")


@router.post("/ask", tags=["ai"])
def ask(body: Ask):
    """Answer a question from stored evidence, with sources (retrieval-augmented generation)."""
    try:
        return rag.ask(body.question, bbox=body.bbox, start=body.start, end=body.end)
    except llm.ModelOffline as exc:
        raise ApiError(503, "ai_offline", str(exc), message=str(exc))


@router.get("/ask/search", tags=["ai"])
def ask_search(q: str = Query(min_length=2, max_length=500), k: int = Query(10, ge=1, le=50)):
    """Only the retrieval step: which stored records match."""
    return rag.retrieve(q, k)


class DocumentIn(BaseModel):
    title: str = Field(min_length=3, max_length=200)
    text: str = Field(min_length=20, max_length=20000)
    source: str = Field(min_length=3, max_length=300)
    url: str | None = Field(default=None, max_length=500, pattern=r"^https?://")
    bbox: list[float] | None = Field(default=None, min_length=4, max_length=4)
    start: str | None = Field(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$")
    end: str | None = Field(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$")


@router.post("/documents", status_code=201, tags=["ai"])
def add_document(body: DocumentIn, request: Request):
    """Add an outside document (news, plan, report) so that questions and the agent can cite it."""
    import hashlib

    ref = hashlib.sha256((body.title + body.source).encode()).hexdigest()[:16]
    rag.put("document", ref, body.title, body.text, body.source, bbox=body.bbox, start=body.start, end=body.end, url=body.url, user=auth.current(request)["username"])
    return {"stored": True, **rag.stats()}


@router.get("/documents", tags=["ai"])
def list_documents(kind: str = "document", limit: int = Query(100, ge=1, le=500)):
    with event_store._connect() as c:
        rows = c.execute("SELECT doc_id, kind, title, text, source, url, date_start, date_end, added_by, created_at FROM gp_documents WHERE kind=? ORDER BY created_at DESC LIMIT ?", (kind, limit)).fetchall()
    return {"items": [dict(r) for r in rows], **rag.stats()}


@router.delete("/documents/{doc_id}", tags=["ai"])
def delete_document(doc_id: str):
    if not rag.delete(doc_id):
        raise ApiError(404, "not_found", doc_id)
    return {"deleted": True}


class AgentIn(BaseModel):
    question: str = Field(min_length=5, max_length=500)
    geometry: dict | None = None
    bbox: list[float] | None = Field(default=None, min_length=4, max_length=4)
    event_id: str | None = None
    name: str | None = Field(default=None, max_length=100)      # what the area is called in the report
    max_steps: int = Field(default=8, ge=2, le=12)


@router.post("/agent/investigations", status_code=202, tags=["ai"])
def start_agent(body: AgentIn, request: Request):
    if not (body.geometry or body.bbox or body.event_id):
        raise ApiError(400, "invalid_input", "scope", message="Choose an area or an event to investigate.")
    if body.event_id and not event_store.get_change_event(body.event_id, with_history=False):
        raise ApiError(404, "not_found", body.event_id)
    import uuid             # without the AI model the report holds everything that is counted, and says that the explanations are missing

    g = _geometry(schemas.GeometryIn(geometry=body.geometry, bbox=body.bbox)) if body.geometry or body.bbox else None
    u, jid = auth.current(request), "AGNT-" + uuid.uuid4().hex[:10].upper()
    rid = handlers.new_report("agent", body.question[:120], body.question, jid, u["username"], body.event_id)
    _submit("agent", "AGNT", {"question": body.question, "geometry": g, "event_id": body.event_id, "name": body.name, "max_steps": body.max_steps, "report_id": rid}, u, jid)
    return {"report_id": rid} | job_out(_job(jid))


def _report(r) -> dict:
    import json

    d = dict(r)
    d["doc"] = json.loads(d.pop("doc_json"))
    d["job"] = job_out(j) if d["job_id"] and (j := event_store.get_job(d["job_id"])) else None
    return d


@router.get("/agent/investigations", tags=["ai"])
def list_agent(limit: int = Query(50, ge=1, le=200)):
    with event_store._connect() as c:
        rows = c.execute("SELECT report_id, kind, ref_id, title, status, question, job_id, created_by, created_at, updated_at FROM gp_reports WHERE kind!='ask' ORDER BY created_at DESC LIMIT ?", (limit,)).fetchall()
    return [dict(r) for r in rows]


@router.get("/agent/investigations/{report_id}", tags=["ai"])
def get_agent(report_id: str):
    with event_store._connect() as c:
        r = c.execute("SELECT * FROM gp_reports WHERE report_id=? AND kind!='ask'", (report_id,)).fetchone()
    if not r:
        raise ApiError(404, "not_found", report_id)
    return _report(r)


def _own_report(report_id: str, request: Request):
    """The report, when this person started it or manages the project."""
    with event_store._connect() as c:
        r = c.execute("SELECT * FROM gp_reports WHERE report_id=? AND kind='agent'", (report_id,)).fetchone()
    if not r:
        raise ApiError(404, "not_found", report_id)
    u = auth.current(request)
    if r["created_by"] != u["username"] and auth.ROLE.get() != "admin":
        raise ApiError(403, "forbidden", message="Only the person who started this investigation or an owner of the project can do this.")
    return r


@router.post("/agent/investigations/{report_id}/again", status_code=202, tags=["ai"])
def again(report_id: str, request: Request):
    """The same question with the evidence of today. The old report stays."""
    with event_store._connect() as c:
        r = c.execute("SELECT job_id FROM gp_reports WHERE report_id=? AND kind='agent'", (report_id,)).fetchone()
    j = event_store.get_job(r["job_id"]) if r and r["job_id"] else None
    if not j:
        raise ApiError(404, "not_found", report_id)
    q = j["params"]
    return start_agent(AgentIn(question=q["question"], geometry=q.get("geometry"), event_id=q.get("event_id"), name=q.get("name"), max_steps=q.get("max_steps", 8)), request)


@router.delete("/agent/investigations/{report_id}", tags=["ai"])
def delete_agent(report_id: str, request: Request):
    r = _own_report(report_id, request)
    if r["status"] == "running":
        raise ApiError(409, "busy", message="Cancel the investigation first.")
    with event_store._connect() as c:
        c.execute("DELETE FROM gp_reports WHERE report_id=?", (report_id,))
    accounts.audit(auth.current(request)["username"], "investigation_deleted", report_id)
    return {"deleted": report_id}


# ---------------------------------------------------------------- questions that take a minute: answered in the background, kept for the person who asked

def _question(ask_id: str, request: Request):
    with event_store._connect() as c:
        r = c.execute("SELECT * FROM gp_reports WHERE report_id=? AND kind='ask' AND created_by=?", (ask_id, auth.current(request)["username"])).fetchone()
    if not r:
        raise ApiError(404, "not_found", ask_id)
    return r


@router.post("/ask/start", status_code=202, tags=["ai"])
def ask_start(body: Ask, request: Request):
    """Counted answers are complete at once. For all others the reply names the question, and its state is read with GET /api/ask/{id}."""
    import uuid

    u, jid = auth.current(request), "ASK-" + uuid.uuid4().hex[:10].upper()
    counted = questions.answer(body.question, bbox=body.bbox, start=body.start, end=body.end)
    rid = handlers.new_report("ask", body.question[:120], body.question, jid, u["username"])
    if counted is not None:
        handlers.save_report(rid, status="succeeded", doc=rag.counted_answer(body.question, counted, bbox=body.bbox, start=body.start, end=body.end))
    else:
        told = rag.area_overview(body.question, rag.understand(body.question, body.bbox, body.start, body.end))      # can be read while the AI model works
        told = {"question": body.question, "overview": told} if told and told["look_first"] else None
        if told:
            handlers.save_report(rid, doc=told | {"partial": True})
        try:
            _need_llm()
            _submit("ask", "ASK", {"report_id": rid, "roi_name": "Question", **body.model_dump()}, u, jid)       # the name is what others see in the list of jobs
        except ApiError as exc:
            if told:
                handlers.save_report(rid, status="succeeded", doc=told | {"answered": True, "message": "The AI model is not running on this server, so there is no further explanation."})
                return _report(_question(rid, request))
            handlers.save_report(rid, status="failed", doc={"error": exc.detail["error"]["message"] if isinstance(exc.detail, dict) else str(exc.detail)})
            raise
    return _report(_question(rid, request))


@router.get("/ask/history", tags=["ai"])
def ask_history(request: Request, limit: int = Query(20, ge=1, le=100)):
    """Your own earlier questions, the newest first."""
    with event_store._connect() as c:
        rows = c.execute("SELECT report_id, question, status, created_at FROM gp_reports WHERE kind='ask' AND created_by=? ORDER BY created_at DESC, report_id LIMIT ?", (auth.current(request)["username"], limit)).fetchall()
    return {"items": [dict(r) for r in rows]}


@router.get("/ask/{ask_id}", tags=["ai"])
def ask_state(ask_id: str, request: Request):
    return _report(_question(ask_id, request))


@router.post("/ask/{ask_id}/cancel", tags=["ai"])
def ask_cancel(ask_id: str, request: Request):
    r = _question(ask_id, request)
    if not event_store.cancel_job(r["job_id"]):
        raise ApiError(409, "conflict", r["status"], message="This question has already been answered.")
    handlers.save_report(ask_id, status="cancelled")
    return _report(_question(ask_id, request))


@router.delete("/ask/{ask_id}", tags=["ai"])
def ask_delete(ask_id: str, request: Request):
    r = _question(ask_id, request)
    event_store.cancel_job(r["job_id"])
    with event_store._connect() as c:
        c.execute("DELETE FROM gp_reports WHERE report_id=?", (ask_id,))
    return {"deleted": ask_id}


# ============================================================================ jobs and system health

@router.get("/jobs", tags=["system"])
def jobs(kind: str | None = None, limit: int = Query(50, ge=1, le=200), offset: int = Query(0, ge=0)):
    return {"items": [job_out(j) for j in event_store.list_jobs(kind, limit, offset)], "total": event_store.count_jobs(kind), "counts": event_store.job_counts()}


@router.get("/jobs/{job_id}", tags=["system"])
def job(job_id: str):
    j = _job(job_id)
    return job_out(j) | ({"scan": handlers.scan_progress(j)} if j["kind"] == "large_area" else {})


@router.post("/jobs/{job_id}/cancel", tags=["system"])
def cancel(job_id: str, request: Request):
    j = _job(job_id)
    if not event_store.cancel_job(job_id):
        raise ApiError(409, "conflict", j["status"], message="This job has already ended.")
    if j["kind"] == "agent":
        handlers.save_report(j["params"]["report_id"], status="cancelled")
    accounts.audit(auth.current(request)["username"], "job_cancelled", job_id)
    return job_out(_job(job_id))


@router.post("/admin/index", status_code=202, tags=["system"])
def rebuild_index(request: Request):
    return job_out(_job(_submit("index", "INDX", {"roi_name": "Rebuild search index"}, auth.current(request))))


def _scheduler() -> dict:
    with event_store._connect_main() as c:
        r = c.execute("SELECT value FROM tm_meta WHERE key='scheduler_heartbeat'").fetchone()
    with event_store._connect() as c:
        nxt = c.execute("SELECT MIN(next_run_at) FROM gp_monitors WHERE enabled=1").fetchone()[0]
    age = (datetime.now(timezone.utc) - datetime.fromisoformat(r[0])).total_seconds() if r else None
    return {"last_heartbeat": r[0] if r else None, "alive": age is not None and age < 180, "next_check_at": nxt}


_checks: dict[str, dict[str, Any]] = {}
CHECK_SECONDS = 1800


def _database_ok(path: str) -> bool | None:
    """Result of the last file check. It reads the whole file, which takes seconds on a large database, so it runs beside the requests and nobody waits for it.
    None: the first check has not finished yet."""
    got = _checks.setdefault(path, {"ok": None, "at": 0.0, "busy": False})
    if not got["busy"] and time.time() - got["at"] > CHECK_SECONDS:
        got["busy"] = True
        pid = event_store.PROJECT.get()

        def check():
            try:
                with projects.use(pid), event_store._connect() as c:
                    got["ok"] = c.healthy()
            except Exception:
                got["ok"] = False
            finally:
                got["at"], got["busy"] = time.time(), False
        t = threading.Thread(target=check, name="geopulse-database-check", daemon=True)
        t.start()
        t.join(0.15)        # a small database is checked within this time
    return got["ok"]


@router.get("/system/status", tags=["system"])
def system_status():
    """Live state of every part. Each value is measured, not assumed: the file check of the database at most every five minutes, the rest now."""
    from terramind import learned_change

    t, week_ago = time.perf_counter(), datetime.fromtimestamp(time.time() - 7 * 86400, timezone.utc).isoformat(timespec="seconds")
    with event_store._connect() as c:
        ok = _database_ok(str(event_store.db_path()))
        version = c.execute("SELECT value FROM tm_meta WHERE key='db_schema_version'").fetchone()[0]
        events = c.execute("SELECT COUNT(*) FROM tm_events").fetchone()[0]
        perf = c.execute("SELECT kind, COUNT(*) n, COUNT(*) FILTER (WHERE status='failed') failed, AVG(" + db.seconds_between('created_at', 'finished_at') + ") s FROM tm_jobs "
                         "WHERE finished_at IS NOT NULL AND created_at > ? GROUP BY kind", (week_ago,)).fetchall()
        workers = c.execute("SELECT worker, MAX(heartbeat_at) h, COUNT(*) n FROM tm_jobs WHERE status='running' AND worker!='children' GROUP BY worker").fetchall()
    db_ms = round(1000 * (time.perf_counter() - t), 1)
    d = shutil.disk_usage(storage.base_dir())
    return {"version": __version__, "uptime_s": round(time.time() - STARTED), "database": {"ok": ok, "engine": "PostgreSQL" if db.postgres() else "SQLite", "schema_version": int(version), "events": events, "check_ms": db_ms},
            "disk": {"free_gb": round(d.free / 1e9, 1), "used_pct": round(100 * d.used / d.total, 1)}, "jobs": event_store.job_counts(),
            "job_times_7d": [{"kind": r["kind"], "finished": r["n"], "failed": r["failed"], "mean_seconds": round(r["s"] or 0, 1)} for r in perf],
            "workers": [{"name": r["worker"] if auth.ROLE.get() == "admin" else f"worker {i}", "heartbeat_at": r["h"], "running": r["n"]} for i, r in enumerate(workers, 1)], "embedded_worker": RUNNER.embedded, "scheduler": _scheduler(),
            "ai_models": memo.remember("ai status", (), llm.status, seconds=10, depends=False), "cnn_weights": learned_change.installed(), "search_index": rag.stats(), "requests": METRICS.snapshot()}


def health(s: dict, hours: int = 24) -> dict[str, Any]:
    now, waiting = datetime.now(timezone.utc), {"count": 0, "oldest_minutes": 0.0}
    for pid in [None, *projects.busy()]:
        with projects.use(pid), event_store._connect() as c:
            n, old = c.execute("SELECT COUNT(*), MIN(created_at) FROM tm_jobs WHERE status='queued' AND (not_before IS NULL OR not_before <= ?)", (now.isoformat(timespec="seconds"),)).fetchone()
        if n:
            waiting = {"count": waiting["count"] + n, "oldest_minutes": round(max(waiting["oldest_minutes"], (now - datetime.fromisoformat(old)).total_seconds() / 60), 1)}
    ms, work, conn = vitals.machines(), vitals.load(hours), db.connections()
    return {"problems": vitals.problems(ms, work, waiting, s["ai_models"], s["scheduler"]["alive"], s["database"]["ok"], conn), "machines": ms, "load": work, "waiting": waiting, "connections": conn}


@router.get("/admin/health", tags=["system"])
def admin_health(hours: int = Query(24, ge=1, le=720)) -> dict[str, Any]:
    """For the administrator: what needs attention now, every server and worker, the work of the last hours, and failures by where they come from."""
    s = system_status()
    return health(s, hours) | {"kinds": vitals.KINDS, "failures": vitals.failures(), "status": s}


@router.get("/admin/services", tags=["system"])
def admin_services() -> dict[str, Any]:
    """Whether the satellite archives answer this server. Asked at most once a minute."""
    return memo.remember("outside services", (), lambda: {"at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "items": vitals.services()}, seconds=60, depends=False)


def watch() -> list[str]:
    """Called by the scheduler: tells the administrators about a new problem, and when it is over. GEOPULSE_ALERT_EMAIL and GEOPULSE_ALERT_WEBHOOK also send it outside."""
    every = 100        # seconds. Each worker has a scheduler, and only the first of them may look
    with event_store._connect_main() as c:
        if not c.execute("INSERT INTO tm_meta(key, value) VALUES ('alerts_at', ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value WHERE CAST(tm_meta.value AS REAL) < ?", (f"{time.time():.0f}", time.time() - every)).rowcount:
            return []
        r = c.execute("SELECT value FROM tm_meta WHERE key='alerts'").fetchone()
        admins = [x[0] for x in c.execute("SELECT username FROM gp_users WHERE role='admin' AND disabled=0")] or ["local"]
    new, over, keep = vitals.alerts(health(system_status(), 1)["problems"], json.loads(r[0]) if r else {})
    with event_store._connect_main() as c:
        c.execute("INSERT INTO tm_meta(key, value) VALUES ('alerts', ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", (json.dumps(keep),))
    said = [("Urgent: " if p["level"] == "bad" else "") + p["text"] for p in new] + ["Over: " + t for t in over]
    outside = {k: v for k in ("email", "webhook") if (v := os.environ.get(f"GEOPULSE_ALERT_{k.upper()}"))}
    for text in said:
        for i, who in enumerate(admins):
            monitoring.notify({"monitor_id": None, "created_by": who, "notify": outside if i == 0 else {}}, "system", "Server is well again" if text.startswith("Over: ") else "Server needs attention", text, "/system/")
    return said


class Metrics:
    """Request counts and response times since the start of this process."""

    def __init__(self):
        import threading

        self.lock, self.n, self.err, self.ms = threading.Lock(), 0, 0, []

    def add(self, status: int, ms: float) -> None:
        with self.lock:
            self.n += 1
            self.err += status >= 500
            self.ms = (self.ms + [ms])[-2000:]

    def snapshot(self) -> dict:
        with self.lock:
            s = sorted(self.ms)
            return {"total": self.n, "server_errors": self.err, "median_ms": round(s[len(s) // 2], 1) if s else None, "p95_ms": round(s[int(len(s) * 0.95)], 1) if s else None}


METRICS = Metrics()
