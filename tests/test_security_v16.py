"""Security of 1.6. Every test speaks to the API as an attacker would: without the web pages, with foreign numbers, wrong lengths and expired sign-ins."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
import os
import socket

from fastapi.testclient import TestClient
import pytest
import test_security as base
from test_security import PW, _setup, client_for

secured = base.secured


def main_db():
    from terramind import event_store

    return event_store._connect_main()


def test_a_page_never_gets_the_token_and_a_script_does(secured):
    _setup(secured)
    who = {"username": "boss", "password": PW}
    assert "token" in secured.post("/api/auth/login", json=who).json()
    for h in ({"origin": "http://testserver"}, {"sec-fetch-site": "same-origin"}):
        r = secured.post("/api/auth/login", json=who, headers=h)
        assert r.status_code == 200 and "token" not in r.json() and "geopulse_session" in r.headers["set-cookie"]


def test_every_sign_in_has_a_new_number_that_was_not_chosen_by_the_caller(secured):
    _setup(secured)
    c = TestClient(secured.app)
    c.cookies.set("geopulse_session", "chosen-by-an-attacker")
    c.post("/api/auth/login", json={"username": "boss", "password": PW})
    one = [x for x in c.cookies.jar if x.name == "geopulse_session"][-1].value
    assert one != "chosen-by-an-attacker"
    other = TestClient(secured.app, headers={"cookie": "geopulse_session=chosen-by-an-attacker"})
    assert other.get("/api/events").status_code == 401


def test_an_unused_sign_in_ends_and_a_used_one_goes_on(secured, monkeypatch):
    _setup(secured)
    ann = client_for(secured, "ann")
    monkeypatch.setenv("GEOPULSE_IDLE_HOURS", "2")
    ago = lambda h: (datetime.now(timezone.utc) - timedelta(hours=h)).isoformat(timespec="seconds")
    with main_db() as c:
        c.execute("UPDATE gp_sessions SET last_seen_at=?", (ago(1),))
    assert ann.get("/api/events").status_code == 200
    with main_db() as c:
        assert all(r[0] > ago(0.1) for r in c.execute("SELECT s.last_seen_at FROM gp_sessions s JOIN gp_users u ON u.user_id=s.user_id WHERE u.username='ann' ORDER BY 1 DESC LIMIT 1"))
        c.execute("UPDATE gp_sessions SET last_seen_at=?", (ago(3),))
    assert ann.get("/api/events").status_code == 401


def test_sign_ins_can_be_seen_and_ended_by_their_owner_only(secured):
    _setup(secured)
    ann, bob, second = client_for(secured, "ann"), client_for(secured, "bob"), TestClient(secured.app)
    second.post("/api/auth/login", json={"username": "ann", "password": PW})
    rows = ann.get("/api/auth/sessions").json()
    other = next(r["id"] for r in rows if not r["this_one"])
    assert all(len(r["id"]) == 16 for r in rows)
    assert bob.delete(f"/api/auth/sessions/{other}").status_code == 404 and second.get("/api/events").status_code == 200
    for r in rows:
        if not r["this_one"]:
            assert ann.delete(f"/api/auth/sessions/{r['id']}").status_code == 200
    assert second.get("/api/events").status_code == 401 and ann.get("/api/events").status_code == 200
    uid = next(u["user_id"] for u in secured.get("/api/admin/users").json() if u["username"] == "ann")
    assert bob.post(f"/api/admin/users/{uid}/sign-out").status_code == 403
    assert secured.post(f"/api/admin/users/{uid}/sign-out").status_code == 200 and ann.get("/api/events").status_code == 401


def test_an_old_password_hash_is_made_stronger_at_the_next_sign_in(secured):
    import base64
    import hashlib

    from terramind import accounts

    _setup(secured)
    client_for(secured, "ann")
    salt = b"0" * 16
    old = f"scrypt${2 ** 14}$8$1${base64.b64encode(salt).decode()}${base64.b64encode(hashlib.scrypt(PW.encode(), salt=salt, n=2 ** 14, r=8, p=1, dklen=32)).decode()}"
    with main_db() as c:
        c.execute("UPDATE gp_users SET password_hash=? WHERE username='ann'", (old,))
    assert TestClient(secured.app).post("/api/auth/login", json={"username": "ann", "password": PW}).status_code == 200
    with main_db() as c:
        new = c.execute("SELECT password_hash FROM gp_users WHERE username='ann'").fetchone()[0]
    assert new != old and not accounts.outdated(new) and accounts.verify_password(PW, new)


def test_a_request_without_a_length_is_stopped_while_it_arrives(secured):
    _setup(secured)
    sent = 0

    def parts():
        nonlocal sent
        for _ in range(40):
            sent += 1
            yield b" " * 1024 * 1024
    r = secured.post("/api/rois", content=parts(), headers={"content-type": "application/json"})
    assert r.status_code == 413
    assert secured.post("/api/rois", content=b"{}" + b" " * 7_000_000, headers={"content-type": "application/json"}).status_code == 413


def test_denials_are_written_down_but_cannot_fill_the_disk(secured):
    _setup(secured)
    ann = client_for(secured, "ann")
    for _ in range(20):
        assert ann.get("/api/admin/users").status_code == 403
    rows = [r for r in secured.get("/api/admin/audit").json() if r["action"] == "access_denied"]
    assert len(rows) == 1 and rows[0]["username"] == "ann" and rows[0]["target"] == "/api/admin/users"


def test_paths_of_the_server_are_for_administrators(secured):
    _setup(secured)
    ann = client_for(secured, "ann")
    assert "database" not in ann.get("/api/health").json() and "database" in secured.get("/api/health").json()


def test_headers_of_every_answer(secured):
    _setup(secured)
    r = secured.get("/api/health", headers={"x-forwarded-proto": "https"})
    assert "max-age" in r.headers["strict-transport-security"] and r.headers["cross-origin-opener-policy"] == r.headers["cross-origin-resource-policy"] == "same-origin"
    assert "strict-transport-security" not in secured.get("/api/health").headers


def test_pages_only_speak_to_known_map_services(tmp_path, monkeypatch):
    from terramind_api import web

    (tmp_path / "i.html").write_text("<script>a()</script>")
    csp = web._policy(str(tmp_path / "i.html"), 1)
    img = next(p for p in csp.split("; ") if p.startswith("img-src"))
    assert " https: " not in csp and "https:;" not in csp and "tile.openstreetmap.org" in img


# ---------------------------------------------------------------- webhooks (SSRF)

@pytest.mark.parametrize("url", ["https://127.0.0.1/x", "https://[::1]/x", "https://10.0.0.5/x", "https://169.254.169.254/latest/meta-data", "https://localhost/x", "https://user:pw@example.com/x", "http://example.com/x", "https://0x7f.1/", "https://[::ffff:127.0.0.1]/"])
def test_a_webhook_to_the_inside_cannot_be_saved(secured, url):
    _setup(secured)
    r = secured.post("/api/monitors", json={"name": "m", "bbox": [10, 50, 10.05, 50.05], "notify": {"webhook": url}})
    assert r.status_code in (400, 422), r.text


def test_a_webhook_connects_to_the_address_that_was_checked(monkeypatch):
    from terramind import monitoring

    asked, used = [], []

    def lookup(host, port, *a, **k):          # the name server answers differently the second time
        asked.append(host)
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34" if len(asked) == 1 else "127.0.0.1", port))]

    class Pool:
        def __init__(self, host, port, **k):
            used.append((host, k["server_hostname"], k["assert_hostname"]))

        def __enter__(self):
            return self

        def __exit__(self, *a):
            pass

        def request(self, method, path, **k):
            assert k["redirect"] is False and json.loads(k["body"])["a"] == 1
            return type("R", (), {"status": 200, "close": lambda s: None})()
    monkeypatch.setattr(monitoring.socket, "getaddrinfo", lookup)
    monkeypatch.setattr(monitoring.urllib3, "HTTPSConnectionPool", Pool)
    assert monitoring._call_webhook("https://hooks.example.com/x?y=1", {"a": 1}) == 200
    assert asked == ["hooks.example.com"] and used == [("93.184.216.34", "hooks.example.com", "hooks.example.com")]


# ---------------------------------------------------------------- data of other projects

def test_scenes_in_memory_belong_to_their_project(tmp_path, monkeypatch):
    from terramind import event_store
    from terramind_api import storage

    cache = storage.SceneCache()
    cache.put("INV-1", [("shared", {})])
    t = event_store.PROJECT.set("PRJ-2")
    try:
        with pytest.raises(Exception):          # nothing of this name exists there, and the picture of the other project does not come back
            cache.get("INV-1", {"scenes": [{"label": "x", "file": "x.npz"}]})
    finally:
        event_store.PROJECT.reset(t)
    assert cache.get("INV-1", {})[0][0] == "shared"


def test_the_assistant_and_insights_stay_inside_the_project(secured):
    """Somebody who is no member asks with the number of a foreign project, and a member of another one asks for its changes by number."""
    from test_intelligence import add, box

    from terramind import event_store, projects

    _setup(secured)
    ann, bob = client_for(secured, "ann"), client_for(secured, "bob")
    pid = ann.post("/api/projects", json={"name": "Secret"}).json()["project_id"]
    with projects.use(pid):
        ev = add(event_store, "A", box(10, 50), "2022-01-01", "2023-01-01")["event_id"]
    foreign, home = {"X-GeoPulse-Project": pid}, {"X-GeoPulse-Project": bob.post("/api/projects", json={"name": "Own"}).json()["project_id"]}
    for url in ("/api/insights", f"/api/events/{ev}/insight", "/api/areas", "/api/search?q=TM", "/api/activity", "/api/people", "/api/map/outlines?bbox=9,49,11,51", "/api/assistant/threads", "/api/agent/investigations"):
        assert bob.get(url, headers=foreign).status_code == 404, url
    assert bob.get(f"/api/events/{ev}/insight", headers=home).status_code == 404 and bob.put(f"/api/events/{ev}/decision", headers=home, json={"dismissed": True}).status_code == 404
    assert bob.get(f"/api/search?q={ev}", headers=home).json() and ev not in json.dumps(bob.get(f"/api/search?q={ev}", headers=home).json()["items"] if "items" in bob.get(f"/api/search?q={ev}", headers=home).json() else [])
    r = bob.post("/api/assistant/messages", headers=home, json={"text": f"Tell me about {ev}"}).json()
    import time

    for _ in range(50):
        t = bob.get(f"/api/assistant/threads/{r['thread_id']}", headers=home).json()
        if t["messages"][-1]["status"] != "working":
            break
        time.sleep(0.1)
    told = json.dumps(t["messages"][-1])
    assert "no change with the number" in told and "ha" not in t["messages"][-1]["doc"]["steps"][0]["text"].split()


def test_a_reader_of_a_private_project_changes_nothing(secured):
    from test_intelligence import add, box

    from terramind import event_store, projects

    _setup(secured)
    ann, bob = client_for(secured, "ann"), client_for(secured, "bob")
    pid = ann.post("/api/projects", json={"name": "P"}).json()["project_id"]
    assert ann.put(f"/api/projects/{pid}/members", json={"username": "bob", "role": "viewer"}).status_code in (200, 201)
    with projects.use(pid):
        ev = add(event_store, "A", box(10, 50), "2022-01-01", "2023-01-01")["event_id"]
    h = {"X-GeoPulse-Project": pid}
    assert bob.get(f"/api/events/{ev}/insight", headers=h).status_code == 200
    for method, url, body in (("PUT", f"/api/events/{ev}/decision", {"dismissed": True}), ("PATCH", f"/api/events/{ev}", {"review_status": "confirmed"}), ("POST", "/api/rois", {"name": "x", "bbox": [1, 1, 1.1, 1.1]}), ("POST", "/api/monitors", {"name": "m", "bbox": [1, 1, 1.1, 1.1]}),
                              ("POST", "/api/agent/investigations", {"question": "what is here", "event_id": ev}), ("POST", "/api/documents", {"title": "abc", "source": "abc", "text": "x" * 30}), ("DELETE", f"/api/projects/{pid}", None)):
        assert bob.request(method, url, headers=h, json=body).status_code == 403, (method, url)


def test_radar_calibration_refuses_entities():
    from terramind import sar_service

    with pytest.raises(ValueError, match="not valid"):
        sar_service._calibration(b'<!DOCTYPE x [<!ENTITY a "aaaa">]><x>&a;</x>')


def test_no_secret_lies_in_the_working_tree():
    """A coarse net for what must never be committed. The history was searched once for the audit."""
    import re
    import subprocess

    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    files = subprocess.run(["git", "ls-files"], cwd=root, capture_output=True, text=True).stdout.split("\n")
    if not any(files):
        pytest.skip("no git here")
    bad = re.compile(r"AKIA[0-9A-Z]{16}|-----BEGIN (RSA |EC |OPENSSH )?PRIVATE KEY-----|gh[pousr]_[A-Za-z0-9]{36}|sk-[A-Za-z0-9]{32,}|AIza[0-9A-Za-z_\-]{35}|xox[bp]-[0-9A-Za-z-]{20,}")
    assert not [f for f in files if f in (".env",) or f.endswith((".pem", ".p12", ".key"))]
    for f in files:
        p = os.path.join(root, f)
        if f and os.path.isfile(p) and os.path.getsize(p) < 2_000_000:
            m = bad.search(open(p, encoding="utf-8", errors="ignore").read())
            assert m is None, f"{f} looks as if it holds a secret"
