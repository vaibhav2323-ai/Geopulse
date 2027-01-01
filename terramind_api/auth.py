"""Sign-in for the API: an HttpOnly cookie for the browser (so map images and downloads work) or a bearer token for scripts.

Two things decide what a request may do. The role of the account: admins manage users and the system, analysts and admins edit the shared
workspace. The role in the active project (terramind.projects): owners and editors change a private project, viewers read it, and for everybody
else it does not exist. Both are checked here for every request, whatever the web pages show.
GEOPULSE_AUTH=off removes sign-in; use that only on a computer nobody else can reach."""
from __future__ import annotations

from contextvars import ContextVar
import os
from urllib.parse import urlparse

from fastapi import Request

from terramind import accounts, projects

from .errors import ApiError, error_body

COOKIE = "geopulse_session"
PROJECT_HEADER = "x-geopulse-project"
# Routes that work without a project, for somebody who has none yet.
NO_PROJECT = ("/api/auth/", "/api/projects", "/api/admin/", "/api/health", "/api/meta")
OPEN = {"/api/health", "/api/auth/login", "/api/auth/state", "/api/auth/setup", "/api/auth/register", "/api/health/ready"}
# POST routes that only read or calculate; viewers may use them.
READ_POSTS = ("/api/geometry/validate", "/api/observations/search", "/api/ask", "/api/context/", "/api/notifications/read", "/api/auth/", "/api/projects", "/api/tools/", "/api/large-areas/plan", "/api/events/find", "/api/assistant/")
ADMIN_ONLY = ("/api/admin/",)
LOCAL_USER = {"user_id": "local", "username": "local", "role": "admin", "email": None, "disabled": False, "shared_access": True}


# The role behind the request that is being answered. Jobs and other code without a request count as the administrator.
ROLE: ContextVar[str] = ContextVar("geopulse_role", default="admin")


def shown_error(error: dict | None) -> dict | None:
    """The error of a job as the person asking may see it: internals of an unexpected fault are for administrators."""
    if not error or ROLE.get() == "admin" or error.get("code") not in ("processing_failed", "authentication"):
        return error
    return error | {"detail": None}


def enabled() -> bool:
    return os.environ.get("GEOPULSE_AUTH", "on").lower() not in ("off", "0", "false")


def is_https(request: Request) -> bool:
    return request.url.scheme == "https" or request.headers.get("x-forwarded-proto") == "https"


def token_of(request: Request) -> str | None:
    h = request.headers.get("authorization", "")
    return h[7:].strip() if h.lower().startswith("bearer ") else request.cookies.get(COOKIE)


def _same_site(request: Request) -> bool:
    """A state-changing request with the cookie must come from this site's own pages (protection against cross-site requests)."""
    origin = request.headers.get("origin")
    if not origin or request.headers.get("authorization"):
        return True
    allowed = [o.strip().rstrip("/") for o in os.environ.get("TERRAMIND_CORS_ORIGINS", "").split(",") if o.strip() and o.strip() != "*"]
    return origin.rstrip("/") in allowed or urlparse(origin).netloc == (request.headers.get("x-forwarded-host") or request.headers.get("host"))


def _project(request: Request, user: dict) -> dict | None:
    """The project named in the header, else the one chosen in this sign-in, else the shared workspace, else the person's first project."""
    asked = request.headers.get(PROJECT_HEADER)
    if asked:
        return projects.access(user, asked)
    chosen = (_LOCAL_PROJECT["id"] if user is LOCAL_USER else user.get("session_project")) or None
    got = projects.access(user, chosen) if chosen else None
    if got is None and (got := projects.access(user, None)) is None:
        own = projects.list_for(user)
        got = own[0] if own else None
    return got


_LOCAL_PROJECT: dict[str, str | None] = {"id": None}     # the choice on a computer without sign-in


def choose_project(request: Request, project_id: str | None) -> None:
    pid = None if project_id == projects.SHARED else project_id
    if current(request)["user_id"] == "local":
        _LOCAL_PROJECT["id"] = pid
    else:
        accounts.set_project(token_of(request), pid)


def authorise(request: Request) -> tuple[int, dict] | None:
    """None when the request may pass (request.state.user and .project are set), otherwise (status, error body)."""
    path, method = request.url.path, request.method
    request.state.user = request.state.project = None
    if not path.startswith("/api") or method == "OPTIONS":
        return None
    if enabled():
        tok = token_of(request)
        user = accounts.user_for_token(tok) if tok else None
    else:
        user = LOCAL_USER
    if user is not None:
        p = _project(request, user)
        if p is None and (request.headers.get(PROJECT_HEADER) or not path.startswith(NO_PROJECT)):
            if request.headers.get(PROJECT_HEADER):
                return 404, error_body("not_found", "project", message="This project does not exist, or you are not a member of it.")
            return 403, error_body("no_project")
        request.state.project = p
        user = user if user is LOCAL_USER and p is None else {**user, "can_edit": bool(p and p["can_edit"])}
    request.state.user = user
    reading = method in ("GET", "HEAD")
    if not reading and not _same_site(request):       # also without sign-in: a foreign page must not start work on the computer of somebody who visits it
        return 403, error_body("forbidden", "cross-site request")
    if path in OPEN:
        return None
    if user is None:
        return 401, error_body("sign_in_required")
    if path.startswith(ADMIN_ONLY) and user["role"] != "admin":
        return 403, error_body("forbidden")
    if reading or not enabled():
        return None
    ok = path.startswith((*ADMIN_ONLY, *READ_POSTS)) or user["can_edit"]
    return None if ok else (403, error_body("forbidden"))


def require_edit(request: Request) -> dict:
    """For routes that read for everybody and change something for some: the caller must be allowed to edit the active project."""
    u = current(request)
    if not u.get("can_edit", u["role"] in ("analyst", "admin")):
        raise ApiError(403, "forbidden")
    return u


def name_of(request: Request, given: str | None = None) -> str:
    """Who did this, for the history. Only on a computer without sign-in can a name be typed in; otherwise it is the account."""
    u = current(request)
    return (given or "").strip()[:60] or "local" if u["user_id"] == "local" else u["username"]


def current(request: Request) -> dict:
    u = getattr(request.state, "user", None)
    if u is None:
        raise ApiError(401, "sign_in_required")
    return u
