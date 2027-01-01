"""What every request passes through: version alias, compression, request limits."""
from __future__ import annotations

import base64
from collections import OrderedDict, deque
from functools import lru_cache
import hashlib
import json
import os
from pathlib import Path
import random
import re
import threading
import time

from starlette.middleware.gzip import GZipMiddleware
from starlette.staticfiles import StaticFiles
from starlette.types import ASGIApp, Receive, Scope, Send

from terramind import event_store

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


MAX_JSON, MAX_UPLOAD = 6 * 1024 * 1024, 32 * 1024 * 1024         # an outline with many corners; two pictures of 15 MB
_UPLOADS = ("/api/tools/",)


class BodyLimit:
    """Counts a request while it arrives. A caller who leaves the length out, or writes a wrong one, is stopped all the same."""

    def __init__(self, app: ASGIApp):
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or scope["method"] in ("GET", "HEAD", "OPTIONS"):
            return await self.app(scope, receive, send)
        most, got, started = MAX_UPLOAD if scope["path"].startswith(_UPLOADS) else MAX_JSON, 0, False
        length = next((v for k, v in scope["headers"] if k == b"content-length"), b"")

        async def refuse() -> None:
            body = json.dumps({"error": {"code": "invalid_input", "message": "This request is too large.", "hint": "", "detail": "request too large"}}).encode()
            await send({"type": "http.response.start", "status": 413, "headers": [(b"content-type", b"application/json"), (b"content-length", str(len(body)).encode()), (b"connection", b"close")]})
            await send({"type": "http.response.body", "body": body})
        if length.isdigit() and int(length) > most:
            return await refuse()

        async def counted():
            nonlocal got
            m = await receive()
            got += len(m.get("body") or b"")
            if got > most:
                raise TooLarge
            return m

        async def watched(m) -> None:
            nonlocal started
            started = started or m["type"] == "http.response.start"
            if got <= most:
                await send(m)
        try:
            await self.app(scope, counted, watched)
        except TooLarge:
            pass
        if got > most and not started or got > most:
            await refuse()


class TooLarge(Exception):
    pass


class Compress(GZipMiddleware):
    """Compresses text, leaves pictures and other packed files alone."""

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http" and _ALREADY_COMPRESSED.search(scope["path"]):
            await self.app(scope, receive, send)
        else:
            await super().__call__(scope, receive, send)


class Limiter:
    """Requests per key in a sliding window, kept in the memory of this process. Used for reading, where a database write per request would cost more than it protects."""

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


class SharedLimiter:
    """Requests per key and minute, counted in the database, so that the limit is the same however many servers answer and a restart does not reset it.
    Used for sign-in, for work that is expensive and for changes. Counts the running minute and the part of the last one that is still inside 60 seconds."""

    def wait(self, key: tuple, most: int, seconds: float, now: float | None = None) -> float:
        now = time.time() if now is None else now
        name, slot, gone = ":".join(map(str, key))[:200], int(now // seconds), (now % seconds) / seconds
        with event_store._connect_side() as c:
            before = c.execute("SELECT n FROM gp_limits WHERE key=? AND slot=?", (name, slot - 1)).fetchone()
            room = int(most - (before[0] if before else 0) * (1 - gone))
            ok = room > 0 and c.execute("INSERT INTO gp_limits(key, slot, n) VALUES (?, ?, 1) ON CONFLICT(key, slot) DO UPDATE SET n=gp_limits.n+1 WHERE gp_limits.n < ? RETURNING n", (name, slot, room)).fetchone()
            if random.random() < 0.01:
                c.execute("DELETE FROM gp_limits WHERE slot < ?", (slot - 2,))
        return 0.0 if ok else max(1.0, min(seconds * (1 - gone), seconds / 4))

    def clear(self) -> None:
        with event_store._connect_side() as c:
            c.execute("DELETE FROM gp_limits")


SHARED = SharedLimiter()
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
        return SHARED.wait(("sign-in", client_address(request)), n(10), 60)
    if request.method not in ("GET", "HEAD", "OPTIONS"):
        if path.startswith(_HEAVY) or path.endswith(("/export", "/transfer")):
            return SHARED.wait(("heavy", who), n(40), 60)
        return SHARED.wait(("write", who), n(240), 60)
    return LIMITER.wait(("read", who), n(3000 if user else 120), 60)


# ---------------------------------------------------------------- what a page may load and run

_SCRIPT = re.compile(rb"<script(?![^>]*\bsrc=)[^>]*>(.*?)</script>", re.S)
# Scripts only from this server, and inline ones only when they are exactly those of the built page. Pictures and data also come from map services.
# The map services that the pages show. GEOPULSE_CSP_HOSTS adds others, for example an own tile server.
MAP_HOSTS = "https://tile.openstreetmap.org https://server.arcgisonline.com https://wayback.maptiles.arcgis.com https://s3-us-west-2.amazonaws.com"
PAGE_POLICY = ("default-src 'self'; script-src 'self' {scripts}; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob: {hosts}; font-src 'self' data:; worker-src 'self' blob:; child-src 'self' blob:; "
               "connect-src 'self' {hosts} http://localhost:* http://127.0.0.1:*; frame-src 'self' blob:; object-src 'none'; base-uri 'self'; form-action 'self'; frame-ancestors 'self'")
# Reports are documents: they hold their pictures themselves, and nothing in them may run.
REPORT_POLICY = "default-src 'none'; img-src 'self' data:; style-src 'unsafe-inline'; font-src data:; base-uri 'none'; form-action 'none'; frame-ancestors 'self'; sandbox allow-popups allow-modals allow-same-origin"


@lru_cache(maxsize=512)
def _policy(path: str, changed: int) -> str:
    found = {base64.b64encode(hashlib.sha256(x).digest()).decode() for x in _SCRIPT.findall(Path(path).read_bytes())}
    return PAGE_POLICY.format(scripts=" ".join(f"'sha256-{h}'" for h in sorted(found)), hosts=" ".join([MAP_HOSTS, *re.findall(r"https://[\w.*:-]+", os.environ.get("GEOPULSE_CSP_HOSTS", ""))]))


class Pages(StaticFiles):
    """The built website, every page with the list of scripts that may run in it."""

    async def get_response(self, path, scope):
        r = await super().get_response(path, scope)
        f = getattr(r, "path", None)
        if f and str(f).endswith(".html"):
            r.headers["Content-Security-Policy"] = _policy(str(f), Path(f).stat().st_mtime_ns)
        elif "/_next/static/" in "/" + path and r.status_code == 200:
            r.headers["Cache-Control"] = "public, max-age=31536000, immutable"      # these names change with their content
        return r
