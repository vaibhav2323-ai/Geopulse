"""The outside of the API: errors, limits, versions, caching, filters and downloads."""
from __future__ import annotations

import csv
import io

import pytest
from fastapi.testclient import TestClient

from test_linking_methods import det
from test_platform import PW, _setup, secured  # noqa: F401  (fixture)


@pytest.fixture
def api(tmp_path, monkeypatch):
    monkeypatch.setenv("TERRAMIND_DB_PATH", str(tmp_path / "p.sqlite"))
    monkeypatch.setenv("TERRAMIND_DATA_DIR", str(tmp_path / "data"))
    from terramind_api import main

    with TestClient(main.app, raise_server_exceptions=False) as c:
        yield c


@pytest.fixture
def filled(api):
    from terramind import event_store
    from terramind.event_engine import new_event

    event_store.save_roi("North · tile 1/2", det(0, 0)["geometry"], roi_id="R1")
    event_store.save_roi("North · tile 2/2", det(0, 0)["geometry"], roi_id="R2")
    event_store.save_roi("South", det(0, 0)["geometry"], roi_id="R3")
    made = []
    for i, (roi, name, cat, size, day) in enumerate([("R1", "North · tile 1/2", "new_construction_signal", 100, "2022-03-01"), ("R2", "North · tile 2/2", "vegetation_loss_signal", 200, "2023-03-01"), ("R3", "South", "new_construction_signal", 50, "2024-03-01")]):
        ev = new_event(det(1000 * i, 0, w=size, h=size, day=day, cat=cat), roi, name, {"run_id": "RUN-1"})
        event_store.upsert_change_event(ev)
        made.append(ev)
    return api, made


def test_unknown_address_and_wrong_method_answer_as_json(api):
    r = api.get("/api/no/such/thing")
    assert r.status_code == 404 and r.json()["error"]["code"] == "not_found"
    for method, path in (("delete", "/api/meta"), ("get", "/api/ask"), ("put", "/api/overview")):
        r = api.request(method, path)
        assert r.status_code == 405 and r.json()["error"]["code"] == "method_not_allowed", path


def test_version_address_reaches_the_same_routes(api):
    assert api.get("/api/v1/health").json() == api.get("/api/health").json()
    assert api.get("/api/v1/meta").headers["x-api-version"] == "1"


def test_readiness_fails_when_the_database_cannot_be_written(api, monkeypatch):
    from terramind import event_store

    assert api.get("/api/health/ready").json()["status"] == "ready"
    monkeypatch.setattr(event_store, "_connect_main", lambda: (_ for _ in ()).throw(OSError("disk")))
    from terramind_api import main

    assert main.ready().status_code == 503


def test_wrong_passwords_on_many_names_are_slowed_down(secured):  # noqa: F811
    codes = [secured.post("/api/auth/login", json={"username": f"user{i}", "password": "wrong-password"}).status_code for i in range(12)]
    assert codes[:10] == [401] * 10 and codes[10:] == [429] * 2
    assert int(secured.post("/api/auth/login", json={"username": "x", "password": "y"}).headers["retry-after"]) >= 1


def test_forwarded_address_counts_only_behind_the_bundled_web_server(monkeypatch):
    from types import SimpleNamespace as N

    from terramind_api import web

    r = N(headers={"x-forwarded-for": "1.1.1.1, 2.2.2.2"}, client=N(host="9.9.9.9"))
    assert web.client_address(r) == "9.9.9.9"
    monkeypatch.setenv("GEOPULSE_TRUST_PROXY", "1")
    assert web.client_address(r) == "2.2.2.2"      # the last one was written by our own server


def test_limiter_frees_places_as_time_passes():
    from terramind_api.web import Limiter

    x = Limiter()
    assert [x.wait(("a",), 2, 10, now=t) for t in (0, 1)] == [0, 0]
    assert x.wait(("a",), 2, 10, now=2) == 8 and x.wait(("b",), 2, 10, now=2) == 0 and x.wait(("a",), 2, 10, now=10.5) == 0


def test_answers_with_private_data_are_never_cached_by_others(api):
    from terramind import event_store
    from terramind_api import storage

    event_store.create_job("INV-1", "investigation", {"roi_name": "x"})
    (storage.run_dir("INV-1", create=True) / "layers" / "a.png").write_bytes(b"x")
    for path in ("/api/investigations/INV-1/layers/a.png", "/api/events", "/api/projects"):
        assert "private" in api.get(path).headers["cache-control"], path


def test_large_answers_are_compressed_and_pictures_are_not(filled):
    api, _ = filled
    assert api.get("/api/events/export/json").headers.get("content-encoding") == "gzip"
    from terramind import event_store
    from terramind_api import storage

    event_store.create_job("INV-1", "investigation", {"roi_name": "x"})
    (storage.run_dir("INV-1", create=True) / "layers" / "a.png").write_bytes(b"x" * 5000)
    assert "content-encoding" not in api.get("/api/investigations/INV-1/layers/a.png").headers


def test_register_filters_and_sorts(filled):
    api, ev = filled
    ids = lambda **p: [e["event_id"] for e in api.get("/api/events", params=p).json()["items"]]  # noqa: E731
    a, b, c = (e["event_id"] for e in ev)
    assert ids() == [c, b, a]
    assert ids(sort="largest") == [b, a, c]
    assert set(ids(region="North")) == {a, b}
    assert ids(q="construction south") == [c] and ids(q=a[:8]) == [a] and ids(q="100%") == []
    assert ids(category="vegetation_loss_signal") == [b]
    assert set(ids(family="building")) == {a, c} and set(ids(family="building,vegetation")) == {a, b, c} and ids(family="water") == [] and ids(family="nonsense") == []
    assert ids(min_area=0.5, sort="oldest") == [a, b]
    assert ids(start="2024-01-01") == [c]
    assert api.get("/api/events", params={"sort": "nonsense"}).status_code == 422


def test_csv_download_follows_the_filters_and_cannot_run_formulas(filled):
    from terramind import event_store
    from terramind.event_engine import new_event

    api, ev = filled
    event_store.upsert_change_event(new_event(det(9000, 0, day="2024-03-01"), None, "=HYPERLINK(1)", {"run_id": "RUN-1"}))
    rows = list(csv.DictReader(io.StringIO(api.get("/api/events/export/csv").text.lstrip("\ufeff"))))
    assert len(rows) == 4 and "'=HYPERLINK(1)" in {r["area"] for r in rows}
    assert len(api.get("/api/events/export/geojson", params={"region": "South"}).json()["features"]) == 1
    assert len(api.get("/api/events/export/json").json()) == 4


def test_overview_counts_what_is_stored(filled):
    api, ev = filled
    from terramind import event_store

    for r in ("R1", "R2", "R3"):
        event_store.save_run("RUN-" + r, r, {}, [], {})
    event_store.save_roi("Never analysed", det(5, 5)["geometry"])
    d = api.get("/api/overview").json()
    assert d["totals"]["events"] == 3 and d["totals"]["area_ha"] == round(sum(e["affected_area_ha"] for e in ev), 1)
    assert {r["name"]: r["events"] for r in d["regions"]} == {"North": 2, "South": 1}
    assert {y["year"]: y["events"] for y in d["years"]} == {2022: 1, 2023: 1, 2024: 1}
    get = lambda **p: api.get("/api/overview", params=p).json()  # noqa: E731
    north = get(region="North")
    assert north["totals"]["events"] == 2 and [r["name"] for r in north["regions"]] == ["North"] and {a["name"] for a in north["areas"]} == {"North", "South"}
    assert get(region="Nowhere")["totals"]["events"] == 0
    one = get(family="building", start="2024-01-01", end="2024-12-31")
    assert one["totals"]["events"] == 1 and [c["family"] for c in one["categories"]] == ["building"]
    assert {y["year"] for y in one["years"]} == {2022, 2024}        # the other years stay visible, so that one can go back to them
    assert api.get("/api/overview", params={"family": "nonsense"}).status_code == 422


def test_priority_needs_at_least_one_weight(api):
    assert api.put("/api/admin/priority", json={}).status_code == 400
    assert api.put("/api/admin/priority", json={"sise": 3}).status_code == 422


def test_unexpected_errors_are_kept_for_the_administrator(api, monkeypatch):
    from terramind import analytics

    monkeypatch.setattr(analytics, "overview", lambda **_: 1 / 0)
    assert api.get("/api/overview").status_code == 500
    e = api.get("/api/admin/errors").json()[0]
    assert e["kind"] == "ZeroDivisionError" and e["path"] == "/api/overview"
