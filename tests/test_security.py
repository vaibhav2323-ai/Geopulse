"""Attacks the application the way a curious or hostile person would: without sign-in, as somebody else, with broken and hostile input.
Written and run by the developers. This is not an independent security audit."""
from __future__ import annotations

import re

import pytest
from fastapi.testclient import TestClient

from test_lifecycle import fill
from test_platform import PW, _setup, secured  # noqa: F401  (fixture)
from test_projects import client_for, own_project

HOSTILE = ["' OR '1'='1", "1; DROP TABLE tm_events; --", "\" UNION SELECT password_hash FROM gp_users --", "../../../../etc/passwd", "..%2f..%2fetc%2fpasswd", "%00", "\x00", "{{7*7}}", "<script>alert(1)</script>",
           "$(id)", "A" * 1500, "-1", "1e309", "NaN", "٣", "%", "_", "\\", "[]", "null", "2024-13-45", "𝒳"]


def routes(c):
    """Every address of the running program, from its own description."""
    spec = c.get("/api/openapi.json").json()
    for path, ops in spec["paths"].items():
        for method, op in ops.items():
            if method in ("get", "post", "put", "patch", "delete"):
                yield method, path, op


def test_every_route_is_closed_without_sign_in(secured):  # noqa: F811
    from terramind_api import auth

    _setup(secured)
    stranger = TestClient(secured.app, raise_server_exceptions=False)
    n = 0
    for method, path, _ in routes(secured):
        url = re.sub(r"\{[^}]+\}", "x", path)
        if url in auth.OPEN:
            continue
        r = stranger.request(method.upper(), url, json={} if method != "get" else None)
        assert r.status_code == 401, (method, path, r.status_code)
        n += 1
    assert n > 90


def test_administration_is_closed_for_everybody_else(secured):  # noqa: F811
    _setup(secured)
    for role in ("viewer", "analyst"):
        p = client_for(secured, f"p-{role}", role)
        for method, path, _ in routes(secured):
            if path.startswith("/api/admin/"):
                assert p.request(method.upper(), re.sub(r"\{[^}]+\}", "x", path), json={} if method != "get" else None).status_code == 403, (role, method, path)


def test_no_address_shows_or_changes_what_belongs_to_another_person(secured):  # noqa: F811
    """Puts real ids of Ann's private project into every address and asks as Bob, the administrator, and Bob claiming to be in Ann's project."""
    from terramind import event_store, projects

    _setup(secured)
    ann, bob = client_for(secured, "ann"), client_for(secured, "bob", "analyst")
    pid = own_project(ann)
    eid = fill(pid)[0]
    fill_in = {"event_id": eid, "inv_id": "INV-ROI-7-1", "job_id": "INV-ROI-7-1", "roi_id": "ROI-7", "report_id": "REP-ROI-7", "pid": pid, "run_id": "RUN-ROI-7-1", "name": "a.png", "kind": "csv", "fmt": "csv"}
    from terramind import rag

    with projects.use(pid):
        before = (event_store.get_change_event(eid), event_store.get_job("INV-ROI-7-1"))
        rag.put("document", "secret", "Secret note", "The harbour plan Harbour", "ann")
    tried = 0
    for method, path, _ in routes(secured):
        url = re.sub(r"\{([^}]+)\}", lambda m: str(fill_in.get(m.group(1), "1")), path)
        if "{" not in path and method != "get" or path.startswith("/api/admin/"):
            continue
        for who, head in ((bob, {}), (secured, {}), (bob, {"X-GeoPulse-Project": pid})):
            r = who.request(method.upper(), url, json={"note": "x", "status": "confirmed", "name": "x"} if method != "get" else None, headers=head)
            assert r.status_code < 500 or r.json()["error"]["code"] == "ai_offline", (method, url, r.text[:300])
            for secret in (b"Harbour", b"picture 1", b"note 0"):
                assert secret not in r.content, (method, url)
            if head and "{" in path:
                assert r.status_code == 404, (method, url, r.status_code)
            tried += 1
    assert tried > 200
    with projects.use(pid):
        assert (event_store.get_change_event(eid), event_store.get_job("INV-ROI-7-1")) == before


def test_hostile_values_never_break_a_query_or_reach_a_file(secured):  # noqa: F811
    from terramind import event_store

    _setup(secured)
    fill(None)
    with event_store._connect() as c:
        count = lambda: [c.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in ("tm_events", "tm_runs", "tm_rois", "gp_users")]
        before = count()
        tried = 0
        for method, path, op in routes(secured):
            if method != "get" or path in ("/api/assistant/stream", "/api/system/status"):
                continue
            names = [p["name"] for p in op.get("parameters", []) if p["in"] == "query"]
            for v in HOSTILE:
                from urllib.parse import quote

                url = re.sub(r"\{[^}]+\}", quote(v, safe="")[:600], path)
                if "{" not in path and not names:
                    continue
                r = secured.get(url, params={n: v for n in names})
                assert r.status_code not in (500,), (path, v[:40], r.text[:300])
                assert b"root:x:" not in r.content and b"scrypt$" not in r.content
                tried += 1
        assert tried > 800 and count() == before
        assert secured.get("/api/admin/errors").json() == []       # wrong input is not an unexpected fault


@pytest.mark.parametrize("name", ["../manifest.json", "..%2Fmanifest.json", "%2e%2e/manifest.json", "....//manifest.json", "/etc/passwd", "%2Fetc%2Fpasswd", "a.png%00.html", "..\\manifest.json"])
def test_files_outside_the_result_folder_are_out_of_reach(secured, name):  # noqa: F811
    _setup(secured)
    fill(None)
    assert secured.get("/api/investigations/INV-ROI-7-1/layers/a.png").content == b"picture 1"
    for part in ("layers", "exports"):
        r = secured.get(f"/api/investigations/INV-ROI-7-1/{part}/{name}")
        assert r.status_code in (400, 404, 422) and b"landcover" not in r.content


def test_an_unexpected_fault_tells_a_user_a_number_and_the_administrator_the_reason(secured, monkeypatch):  # noqa: F811
    from terramind import event_store
    from terramind_api import main

    _setup(secured)
    ann = client_for(secured, "ann")
    event_store.create_job("INV-BAD", "investigation", {"x": 1})
    event_store.update_job("INV-BAD", status="failed", error={"code": "processing_failed", "message": "It stopped.", "detail": "OSError: /srv/secret/path"})
    monkeypatch.setattr(main.event_store, "list_rois", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("no such table /srv/secret/path")))
    r = ann.get("/api/rois")
    assert r.status_code == 500 and "secret" not in r.text and r.headers["x-request-id"] in r.json()["error"]["detail"]
    assert "secret" not in ann.get("/api/jobs/INV-BAD").text + ann.get("/api/investigations/INV-BAD").text
    assert "secret" in secured.get("/api/jobs/INV-BAD").text and "secret" in secured.get("/api/rois").text
    assert r.headers["x-request-id"] in [e["request_id"] for e in secured.get("/api/admin/errors").json()]


def test_headers_cookie_and_foreign_sites(secured):  # noqa: F811
    _setup(secured)
    r = secured.post("/api/auth/login", json={"username": "boss", "password": PW}, headers={"x-forwarded-proto": "https"})
    cookie = r.headers["set-cookie"].lower()
    assert all(x in cookie for x in ("httponly", "secure", "samesite=lax", "path=/"))
    assert r.headers["x-content-type-options"] == "nosniff" and r.headers["x-frame-options"] == "SAMEORIGIN" and "no-store" in r.headers["cache-control"]
    secured.post("/api/auth/login", json={"username": "boss", "password": PW})        # the secure cookie above is not sent over plain http
    for origin in ("https://evil.example", "null", "https://testserver.evil.example"):
        assert "access-control-allow-origin" not in secured.get("/api/events", headers={"origin": origin}).headers
        for method, url in (("POST", "/api/rois"), ("POST", "/api/projects"), ("DELETE", "/api/projects/x"), ("POST", "/api/auth/logout")):
            assert secured.request(method, url, json={}, headers={"origin": origin}).status_code == 403, (origin, url)


def test_report_pages_cannot_run_scripts_and_site_pages_only_their_own(secured, tmp_path):  # noqa: F811
    from starlette.applications import Starlette

    from terramind_api import storage, web

    _setup(secured)
    fill(None)
    (storage.run_dir("INV-ROI-7-1") / "exports" / "report.html").write_text("<script>alert(1)</script>")
    csp = secured.get("/api/investigations/INV-ROI-7-1/exports/report.html").headers["content-security-policy"]
    assert "default-src 'none'" in csp and "script" not in csp
    (tmp_path / "site").mkdir()
    (tmp_path / "site" / "index.html").write_text("<script>one()</script><script src='/a.js'></script><p>")
    app = Starlette()
    app.mount("/", web.Pages(directory=tmp_path / "site", html=True))
    csp = TestClient(app).get("/").headers["content-security-policy"]
    scripts = next(x for x in csp.split("; ") if x.startswith("script-src"))
    assert scripts.count("sha256-") == 1 and "unsafe" not in scripts


def test_an_old_sign_in_stops_working(secured):  # noqa: F811
    from terramind import event_store

    _setup(secured)
    ann = client_for(secured, "ann")
    assert ann.get("/api/events").status_code == 200
    with event_store._connect_main() as c:
        c.execute("UPDATE gp_sessions SET expires_at='2020-01-01T00:00:00Z'")
    assert ann.get("/api/events").status_code == 401


def test_sessions_end_and_passwords_are_kept_as_slow_hashes(secured):  # noqa: F811
    from terramind import event_store

    _setup(secured)
    ann = client_for(secured, "ann")
    second = TestClient(secured.app, raise_server_exceptions=False)
    assert second.post("/api/auth/login", json={"username": "ann", "password": PW}).status_code == 200
    with event_store._connect_main() as c:
        rows = [dict(r) for r in c.execute("SELECT * FROM gp_users")]
        tokens = [r[0] for r in c.execute("SELECT token_hash FROM gp_sessions")]
    assert all(r["password_hash"].startswith("scrypt$") and PW not in str(r) for r in rows) and len({r["password_hash"] for r in rows}) == len(rows)
    assert ann.cookies["geopulse_session"] not in tokens
    for weak in ("short", "ann", "aaaaaaaaaaaa", "1234567890"):
        code = secured.post("/api/admin/invites", json={"role": "viewer"}).json()["code"]
        assert TestClient(secured.app).post("/api/auth/register", json={"username": "ann2", "password": weak, "invite": code}).status_code == 400, weak
    from terramind import accounts

    for weak in ("Password2026!", "P4ssw0rd!!1", "qwertyuiop1", "abcdefghijkl", "zyxwvutsrqpo", "GeoPulse-2027"):
        with pytest.raises(accounts.AccountError):
            accounts.check_new_password(weak)
    assert ann.post("/api/auth/password", json={"current": PW, "new": "another-good-pass-9"}).status_code in (200, 204), ann.post("/api/auth/password", json={"current": PW, "new": "another-good-pass-9"}).text
    assert second.get("/api/events").status_code == 401                  # a new password ends the other sign-ins
    uid = next(u["user_id"] for u in secured.get("/api/admin/users").json() if u["username"] == "ann")
    secured.patch(f"/api/admin/users/{uid}", json={"disabled": True})
    assert ann.get("/api/events").status_code == 401
    wrong = TestClient(secured.app).post("/api/auth/login", json={"username": "nobody", "password": PW}).json()["error"]["message"]
    assert TestClient(secured.app).post("/api/auth/login", json={"username": "boss", "password": "wrong-pass-12"}).json()["error"]["message"] == wrong      # does not tell which names exist


def test_a_user_cannot_raise_their_own_rights(secured):  # noqa: F811
    _setup(secured)
    ann = client_for(secured, "ann")
    code = secured.post("/api/admin/invites", json={"role": "viewer"}).json()["code"]
    eve = TestClient(secured.app, raise_server_exceptions=False)
    r = eve.post("/api/auth/register", json={"username": "eve", "password": PW, "invite": code, "role": "admin", "shared_access": True})
    assert r.status_code in (201, 422) and eve.get("/api/admin/users").status_code in (401, 403)
    assert ann.post("/api/rois", json={"name": "a", "bbox": [73, 18, 73.1, 18.1]}, headers={"X-GeoPulse-Project": "shared"}).status_code == 403
    assert ann.post("/api/rois", json={"name": "a", "bbox": [73, 18, 73.1, 18.1]}, headers={"X-Forwarded-User": "boss", "X-GeoPulse-Project": "shared"}).status_code == 403


def png(width, height, shown=None):
    """A PNG of one colour. `shown`: the size that its header claims."""
    import struct
    import zlib

    chunk = lambda k, d: struct.pack(">I", len(d)) + k + d + struct.pack(">I", zlib.crc32(k + d))
    w, h = shown or (width, height)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 0, 0, 0, 0)) + chunk(b"IDAT", zlib.compress(b"\0" * (width + 1) * height)) + chunk(b"IEND", b"")


def test_uploaded_pictures_that_would_fill_the_memory_or_are_none_are_refused(secured, monkeypatch):  # noqa: F811
    _setup(secured)
    monkeypatch.setattr("PIL.ImageFile.LOAD_TRUNCATED_IMAGES", True)        # as after the first PDF report
    send = lambda a, b: secured.post("/api/tools/compare-images", files={"before": ("a.png", a), "after": ("b.png", b)})
    ok = png(20, 20)
    assert send(ok, ok).status_code == 200
    for bad in (png(1, 1, (30000, 30000)), png(1, 1, (6000, 5000)), png(20, 20)[:45], b"", b"%PDF-1.4", b"<svg xmlns='http://www.w3.org/2000/svg'/>", b"%!PS-Adobe-3.0 EPSF-3.0\n%%BoundingBox: 0 0 9 9\n"):
        for pair in ((bad, ok), (ok, bad)):
            r = send(*pair)
            assert r.status_code == 422 and ("pixels" in r.text or "not a picture" in r.text), r.text[:200]


def test_very_large_requests_are_refused_before_they_are_read(secured):  # noqa: F811
    _setup(secured)
    r = secured.post("/api/rois", content=b"{}", headers={"content-type": "application/json", "content-length": str(2 ** 31)})
    assert r.status_code == 413 and "too large" in r.text


def test_a_foreign_page_cannot_start_work_on_a_computer_without_sign_in(secured, monkeypatch):  # noqa: F811
    monkeypatch.setenv("GEOPULSE_AUTH", "off")
    body = {"name": "x", "geometry": {"type": "Polygon", "coordinates": [[[73, 18], [73.01, 18], [73.01, 18.01], [73, 18]]]}}
    assert secured.post("/api/rois", json=body, headers={"origin": "https://evil.example"}).status_code == 403
    assert secured.post("/api/rois", json=body, headers={"origin": "http://testserver"}).status_code < 300 and secured.post("/api/rois", json=body).status_code < 300
    monkeypatch.setenv("TERRAMIND_CORS_ORIGINS", "https://pages.example")
    assert secured.post("/api/rois", json=body, headers={"origin": "https://pages.example"}).status_code < 300


def test_the_part_of_pillow_with_a_known_hole_is_not_used():
    """CVE-2026-137940 is a fault in ImageMath of Pillow 13.0.0 and older. 13.1.0 was not published when this was written. Nothing here or in the libraries that run here may use that module."""
    from pathlib import Path
    import subprocess
    import sys

    root = Path(__file__).resolve().parents[1]
    assert not [p for d in ("terramind", "terramind_api", "scripts") for p in (root / d).rglob("*.py") if "ImageMath" in p.read_text()]
    code = "import sys, terramind_api.main, terramind_api.worker, terramind_api.report_v2, terramind.comparison, terramind.visualization, matplotlib.pyplot; print('PIL.ImageMath' in sys.modules)"
    assert subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, cwd=root, check=True).stdout.strip() == "False"


def test_questions_are_seen_only_by_the_person_who_asked(secured):  # noqa: F811
    _setup(secured)
    ann, bob = client_for(secured, "ann", "analyst"), client_for(secured, "bob", "analyst")
    q = ann.post("/api/ask/start", json={"question": "How many changes are there?"}).json()["report_id"]
    for other in (bob, secured):
        assert other.get(f"/api/ask/{q}").status_code == other.post(f"/api/ask/{q}/cancel").status_code == other.delete(f"/api/ask/{q}").status_code == 404
        assert other.get("/api/ask/history").json()["items"] == []
        assert q not in other.get("/api/area-reports").text and q not in other.get("/api/agent/investigations").text
    assert ann.get(f"/api/ask/{q}").status_code == 200 and len(ann.get("/api/ask/history").json()["items"]) == 1


def test_the_answer_does_not_tell_which_accounts_exist(secured):  # noqa: F811
    _setup(secured)
    client_for(secured, "ann", "analyst")
    stranger = TestClient(secured.app)
    say = lambda name, pw: stranger.post("/api/auth/login", json={"username": name, "password": pw}, headers={"x-forwarded-for": "10.0.0.1"}).json()["error"]["message"]
    first = say("nobody", "wrong password 1")
    assert {say("ann", f"wrong password {i}") for i in range(7)} == {first}         # the last ones meet a locked account
    from terramind import accounts
    with pytest.raises(accounts.AccountError, match="locked"):
        accounts.login("ann", PW)
