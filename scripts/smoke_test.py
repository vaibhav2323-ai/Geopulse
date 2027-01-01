"""Asks a running GeoPulse whether its main parts work, from outside, like a browser. Only the Python standard library is needed.

    python scripts/smoke_test.py https://address --user admin                      reads only; safe on the public server
    python scripts/smoke_test.py http://localhost:8000 --user admin --write        also creates, exports and removes a project (staging)

The password comes from GEOPULSE_SMOKE_PASSWORD or is asked for. Ends with code 1 when something failed."""
from __future__ import annotations

import argparse
from getpass import getpass
import http.cookiejar
import json
import os
import re
import ssl
import sys
import time
import urllib.error
import urllib.request

PAGES = ("/", "/overview/", "/events/", "/investigations/", "/monitoring/", "/ask/", "/agent/", "/reports/", "/projects/", "/system/")
LISTS = ("/api/overview", "/api/events?page_size=5", "/api/investigations?page_size=5", "/api/monitors", "/api/agent/investigations", "/api/projects", "/api/projects-closed", "/api/jobs?limit=5", "/api/rois", "/api/meta")


class Site:
    def __init__(self, base: str, insecure: bool):
        ctx = ssl.create_default_context()
        if insecure:
            ctx.check_hostname, ctx.verify_mode = False, ssl.CERT_NONE
        self.base = base.rstrip("/")
        self.open = urllib.request.build_opener(urllib.request.ProxyHandler({}) if "localhost" in base or "127.0.0.1" in base else urllib.request.ProxyHandler(),
                                                urllib.request.HTTPSHandler(context=ctx), urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar())).open

    def __call__(self, path: str, body=None, method: str | None = None) -> tuple[int, dict, bytes]:
        r = urllib.request.Request(self.base + path, None if body is None else json.dumps(body).encode(), {"Content-Type": "application/json", "Origin": self.base}, method=method or ("GET" if body is None else "POST"))
        try:
            with self.open(r, timeout=60) as a:
                return a.status, dict(a.headers), a.read()
        except urllib.error.HTTPError as e:
            return e.code, dict(e.headers), e.read()


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("address"); p.add_argument("--user", default="admin"); p.add_argument("--version", help="the version that must answer")
    p.add_argument("--write", action="store_true"); p.add_argument("--insecure", action="store_true", help="accept the test certificate of a staging server")
    p.add_argument("--no-sign-in", action="store_true", help="only what works without an account"); p.add_argument("--only-sign-in", action="store_true")
    a = p.parse_args()
    site, bad = Site(a.address, a.insecure), []

    def check(name: str, fn) -> None:
        t = time.perf_counter()
        try:
            note = fn()
            print(f"ok      {name}{f': {note}' if note else ''}  ({1000 * (time.perf_counter() - t):.0f} ms)", flush=True)
        except Exception as exc:
            bad.append(name)
            print(f"FAILED  {name}: {type(exc).__name__}: {exc}", flush=True)

    def get(path, want=200, **kw):
        s, h, b = site(path, **kw)
        assert s == want, f"{path} answered {s} instead of {want}: {b[:200]!r}"
        return h, b

    def ready():
        s = json.loads(get("/api/health/ready")[1])
        v = json.loads(get("/api/health")[1]).get("version")
        assert not a.version or v == a.version, f"version {v} answers, expected {a.version}"
        return f"version {v}, {s.get('status', 'ready')}"

    def closed():
        for path in LISTS[:3] + ("/api/admin/health",):
            get(path, 401)

    def sign_in():
        get("/api/auth/login", 401, body={"username": a.user, "password": "wrong-password-of-the-smoke-test"})
        pw = os.environ.get("GEOPULSE_SMOKE_PASSWORD") or getpass(f"Password of {a.user}: ")
        get("/api/auth/login", body={"username": a.user, "password": pw})

    def pages():
        files = set()
        for page in PAGES:
            h, b = get(page)
            files |= set(re.findall(r'/_next/static/[^"\'\\ ]+\.(?:js|css)', b.decode()))
        for f in sorted(files):
            get(f)
        return f"{len(PAGES)} pages, {len(files)} files"

    def headers():
        h = {k.lower(): v for k, v in get("/overview/")[0].items()}
        for k in ("content-security-policy", "x-content-type-options", "x-frame-options"):
            assert k in h, f"{k} is missing"

    def lists():
        for path in LISTS:
            json.loads(get(path)[1])

    def event():
        e = json.loads(get("/api/events?page_size=1")[1])["items"]
        if not e:
            return "no change is stored yet"
        d = json.loads(get(f"/api/events/{e[0]['event_id']}")[1])
        assert d["detection_records"] and d["history"], "a stored change lacks its detections or history"
        get(f"/api/events/{e[0]['event_id']}/profile")
        return e[0]["event_id"]

    def parts():
        for _ in range(20):          # a worker that has just started needs some seconds until it reports
            h = json.loads(get("/api/admin/health")[1])
            if any(m["alive"] and m["role"] in ("worker", "both") for m in h["machines"]):
                break
            time.sleep(2)
        assert any(m["alive"] and m["role"] in ("worker", "both") for m in h["machines"]), "no worker reports itself"
        urgent = [x["text"] for x in h["problems"] if x["level"] == "bad"]
        assert not urgent, "; ".join(urgent)
        return "; ".join(x["text"] for x in h["problems"]) or "nothing needs attention"

    def project():
        pid = json.loads(get("/api/projects", 201, body={"name": "Smoke test"})[1])["project_id"]
        assert len(get(f"/api/projects/{pid}/export", body={})[1]) > 100
        get(f"/api/projects/{pid}", method="DELETE")
        get(f"/api/projects/{pid}/restore", body={})
        get(f"/api/projects/{pid}", method="DELETE")
        get(f"/api/projects/{pid}/remove", body={"name": "Smoke test"})
        return "created, exported, deleted, restored, removed"

    def job():
        j = json.loads(get("/api/admin/index", 202, body={})[1])["job_id"]
        for _ in range(120):
            d = json.loads(get(f"/api/jobs/{j}")[1])
            if d["status"] not in ("queued", "running"):
                break
            time.sleep(1)
        assert d["status"] == "succeeded", f"the job ended as {d['status']}: {d.get('message')}"
        return "a worker took a job and finished it"

    if a.only_sign_in:
        check("Sign-in", sign_in)
        return bool(bad)
    check("Server, database and storage", ready)
    check("Nothing is open without sign-in", closed)
    if not a.no_sign_in:
        check("Sign-in, and a wrong password is refused", sign_in)
    check("Every page with its files", pages)
    check("Protective headers", headers)
    if a.no_sign_in:
        print("skipped Lists, a stored change, workers: no working password was given")
    else:
        check("Lists", lists)
        check("A stored change with its history", event)
        check("Workers and health", parts)
    if a.write and not a.no_sign_in:
        check("A project from creation to removal", project)
        check("A background job", job)
    site("/api/auth/logout", {})
    print(f"\n{'FAILED: ' + ', '.join(bad) if bad else 'All checks passed.'}")
    return bool(bad)


if __name__ == "__main__":
    sys.exit(main())
