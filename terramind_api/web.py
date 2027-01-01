"""What every request passes through: version alias, compression, request limits."""
from __future__ import annotations

from collections import OrderedDict, deque
import os
import re
import threading
import time

from starlette.middleware.gzip import GZipMiddleware
from starlette.types import ASGIApp, Receive, Scope, Send

API_VERSION = "1"
_ALREADY_COMPRESSED = re.compile(r"/layers/|/image$|\.(jpg|jpeg|png|gif|tif|tiff|pdf|zip|woff2)$|^/api/assistant/stream")


class VersionAlias:
    """/api/v1/... is the stable address for scripts. It reaches the same routes as /api/..., which the web pages use."""

    def __init__(self, app: ASGIApp):
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http" and (scope["path"] == "/api/v1" or scope["path"].startswith("/api/v1/")):
            path = "/api" + scope["path"][7:]
            scope = dict(scope, path=path, raw_path=path.encode())
        await self.app(scope, receive, send)


class Compress(GZipMiddleware):
    """Compresses text, leaves pictures and other packed files alone."""

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http" and _ALREADY_COMPRESSED.search(scope["path"]):
            await self.app(scope, receive, send)
        else:
            await super().__call__(scope, receive, send)


class Limiter:
    """Requests per key in a sliding window, kept in the memory of this process."""

    def __init__(self, max_keys: int = 20_000):
        self.hits: OrderedDict[tuple, deque] = OrderedDict()
        self.lock, self.max_keys = threading.Lock(), max_keys

    def wait(self, key: tuple, most: int, seconds: float, now: float | None = None) -> float:
        """0 when the request may pass (it is counted), otherwise the seconds until the next one may."""
        now = time.monotonic() if now is None else now
        with self.lock:
            q = self.hits.setdefault(key, deque())
            self.hits.move_to_end(key)
            while q and q[0] <= now - seconds:
                q.popleft()
            if len(q) >= most:
                return max(0.1, q[0] + seconds - now)
            q.append(now)
            while len(self.hits) > self.max_keys:
                self.hits.popitem(last=False)
        return 0.0

    def clear(self) -> None:
        with self.lock:
            self.hits.clear()


LIMITER = Limiter()
_SIGN_IN = ("/api/auth/login", "/api/auth/setup", "/api/auth/register", "/api/auth/password")
_HEAVY = ("/api/ask", "/api/assistant/messages", "/api/observations/search", "/api/investigations", "/api/actions/", "/api/predictions", "/api/large-areas", "/api/agent/", "/api/context/", "/api/tools/", "/api/monitors")


def client_address(request) -> str:
    """Behind the bundled web server the address comes from its header; otherwise a caller could simply write another one there."""
    if os.environ.get("GEOPULSE_TRUST_PROXY") == "1":
        given = [p.strip() for p in request.headers.get("x-forwarded-for", "").split(",") if p.strip()]
        if given:
            return given[-1]
    return request.client.host if request.client else "unknown"


def too_many(request, user: dict | None) -> float:
    """Seconds to wait, or 0. GEOPULSE_RATE_LIMIT scales all limits; 0 switches them off."""
    scale = float(os.environ.get("GEOPULSE_RATE_LIMIT", "1"))
    path = request.url.path
    if scale <= 0 or not path.startswith("/api") or path == "/api/health":
        return 0.0
    who = user["username"] if user else client_address(request)
    n = lambda v: max(1, round(v * scale))  # noqa: E731
    if request.method == "POST" and path in _SIGN_IN:
        return LIMITER.wait(("sign-in", client_address(request)), n(10), 60)
    if request.method not in ("GET", "HEAD", "OPTIONS"):
        if path.startswith(_HEAVY):
            return LIMITER.wait(("heavy", who), n(40), 60)
        return LIMITER.wait(("write", who), n(240), 60)
    return LIMITER.wait(("read", who), n(3000 if user else 120), 60)
