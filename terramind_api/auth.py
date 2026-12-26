"""Sign-in for the API: an HttpOnly cookie for the browser (so map images and downloads work) or a bearer token for scripts.

Rules: viewers read, analysts also start analyses and edit events, admins also manage users and the system.
GEOPULSE_AUTH=off removes sign-in; use that only on a computer nobody else can reach."""
from __future__ import annotations

import os
from urllib.parse import urlparse

from fastapi import Request

from terramind import accounts

from .errors import ApiError, error_body

COOKIE = "geopulse_session"
OPEN = {"/api/health", "/api/auth/login", "/api/auth/state", "/api/auth/setup"}
# POST routes that only read or calculate; viewers may use them.
READ_POSTS = ("/api/geometry/validate", "/api/observations/search", "/api/ask", "/api/context/", "/api/notifications/read", "/api/auth/", "/api/tools/", "/api/large-areas/plan", "/api/events/find", "/api/assistant/")
ADMIN_ONLY = ("/api/admin/",)
LOCAL_USER = {"user_id": "local", "username": "local", "role": "admin", "email": None, "disabled": False}


def enabled() -> bool:
    return os.environ.get("GEOPULSE_AUTH", "on").lower() not in ("off", "0", "false")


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


def authorise(request: Request) -> tuple[int, dict] | None:
    """None when the request may pass (request.state.user is set), otherwise (status, error body)."""
    path, method = request.url.path, request.method
    request.state.user = None
    if not path.startswith("/api") or method == "OPTIONS":
        return None
    if not enabled():
        request.state.user = LOCAL_USER
        return None
    tok = token_of(request)
    user = accounts.user_for_token(tok) if tok else None
    request.state.user = user
    if path in OPEN and (method in ("GET", "HEAD") or _same_site(request)):
        return None
    if user is None:
        return 401, error_body("sign_in_required")
    if method in ("GET", "HEAD"):
        if path.startswith(ADMIN_ONLY) and user["role"] != "admin":
            return 403, error_body("forbidden")
        return None
    if not _same_site(request):
        return 403, error_body("forbidden", "cross-site request")
    if path.startswith(ADMIN_ONLY):
        ok = user["role"] == "admin"
    elif path.startswith(READ_POSTS):
        ok = True
    else:
        ok = user["role"] in ("analyst", "admin")
    return None if ok else (403, error_body("forbidden"))


def current(request: Request) -> dict:
    u = getattr(request.state, "user", None)
    if u is None:
        raise ApiError(401, "sign_in_required")
    return u
