from datetime import date
from io import BytesIO
import zipfile

from terramind.bhoonidhi_service import (
    LISS4_COLLECTION,
    authenticate,
    search_liss4,
    summarize_feature,
    download_liss4_product,
)


class FakeResponse:
    def __init__(self, status_code=200, payload=None, content=b"", headers=None):
        self.status_code = status_code
        self._payload = payload
        self.content = content
        self.headers = headers or {}
        self.reason = "OK"
        self.text = ""
        self.closed = False

    def json(self):
        if self._payload is None:
            raise ValueError("not json")
        return self._payload

    def iter_content(self, chunk_size=1024):
        yield self.content

    def close(self):
        self.closed = True


class FakeSession:
    def __init__(self, post_response=None, get_response=None):
        self.post_response = post_response
        self.get_response = get_response
        self.last_post = None
        self.last_get = None

    def post(self, url, **kwargs):
        self.last_post = (url, kwargs)
        return self.post_response

    def get(self, url, **kwargs):
        self.last_get = (url, kwargs)
        return self.get_response


def sample_geometry():
    return {
        "type": "Polygon",
        "coordinates": [[[73.75, 18.63], [73.80, 18.63], [73.80, 18.68], [73.75, 18.68], [73.75, 18.63]]],
    }


def test_authenticate_uses_documented_password_grant():
    fake = FakeSession(post_response=FakeResponse(payload={"access_token": "access", "refresh_token": "refresh", "expires_in": 1200}))
    session = authenticate("demo-user", "secret", session=fake)
    assert session.access_token == "access"
    assert session.refresh_token == "refresh"
    url, kwargs = fake.last_post
    assert url.endswith("/auth/token")
    assert kwargs["json"]["grant_type"] == "password"
    assert kwargs["json"]["userId"] == "demo-user"


def test_search_liss4_sends_roi_period_collection_and_online_filter():
    fake = FakeSession(post_response=FakeResponse(payload={"features": [{"id": "item-1", "collection": LISS4_COLLECTION, "properties": {"datetime": "2024-01-02T10:00:00Z", "Online": "Y", "gsd": 5.8}}]}))
    features = search_liss4("token", sample_geometry(), date(2024, 1, 1), date(2024, 2, 1), session=fake)
    assert len(features) == 1
    url, kwargs = fake.last_post
    assert url.endswith("/data/search")
    assert kwargs["json"]["collections"] == [LISS4_COLLECTION]
    assert kwargs["json"]["intersects"] == sample_geometry()
    assert kwargs["json"]["filter"]["args"][1] == "Y"
    summary = summarize_feature(features[0])
    assert summary["acquisition_date"] == "2024-01-02"
    assert summary["online"] == "Y"


def test_download_liss4_product_returns_zip_members():
    archive_bytes = BytesIO()
    with zipfile.ZipFile(archive_bytes, "w") as archive:
        archive.writestr("product/scene.tif", b"not-a-real-tiff")
        archive.writestr("product/metadata.xml", "<metadata/>")
    fake = FakeSession(get_response=FakeResponse(
        content=archive_bytes.getvalue(),
        headers={"Content-Type": "application/zip", "Content-Disposition": 'attachment; filename="liss4_scene.zip"'},
    ))
    product = download_liss4_product("token", "item-1", session=fake)
    assert product.filename == "liss4_scene.zip"
    assert "product/scene.tif" in product.archive_members
    url, kwargs = fake.last_get
    assert url.endswith("/download")
    assert kwargs["params"]["id"] == "item-1"
    assert kwargs["params"]["collection"] == LISS4_COLLECTION


# ---------------------------------------------------------------- v0.3 additions
import json as _json
from pathlib import Path as _Path

import pytest as _pytest

from terramind.bhoonidhi_service import (BhoonidhiError, LISS4_COLLECTIONS, _response_detail, feature_to_observation,
                                         logout)


class PagedSession:
    def __init__(self, pages):
        self.pages = list(pages)
        self.calls = []

    def post(self, url, **kwargs):
        self.calls.append(("POST", url, kwargs))
        return self.pages.pop(0)

    def get(self, url, **kwargs):
        self.calls.append(("GET", url, kwargs))
        return self.pages.pop(0)


def test_search_follows_next_links_and_multiple_collections(monkeypatch):
    monkeypatch.setattr("terramind.bhoonidhi_service.SEARCH_INTERVAL_S", 0)
    page1 = FakeResponse(payload={"features": [{"id": "a", "properties": {}}],
                                  "links": [{"rel": "next", "href": "https://bhoonidhi-api.nrsc.gov.in/data/search", "method": "POST", "body": {"token": "next:abc"}}]})
    page2 = FakeResponse(payload={"features": [{"id": "b", "properties": {}}], "links": []})
    s = PagedSession([page1, page2])
    feats = search_liss4("tok", sample_geometry(), date(2024, 1, 1), date(2024, 12, 31), session=s,
                         collections=LISS4_COLLECTIONS, max_pages=5)
    assert [f["id"] for f in feats] == ["a", "b"]
    assert s.calls[0][2]["json"]["collections"] == LISS4_COLLECTIONS
    assert s.calls[1][2]["json"]["token"] == "next:abc"
    assert s.calls[1][2]["headers"]["Authorization"] == "Bearer tok"


def test_documented_error_body_is_reported():
    # Real body returned by the live API for an unauthenticated request (captured 2026-12-04).
    body = _json.loads((_Path(__file__).parent / "fixtures" / "bhoonidhi_401_unauthenticated.json").read_text())
    r = FakeResponse(status_code=401, payload=body)
    assert "UNAUTHORIZED" in _response_detail(r) and "login again" in _response_detail(r)
    fake = FakeSession(post_response=FakeResponse(status_code=401, payload=body))
    with _pytest.raises(BhoonidhiError, match="session expired"):
        search_liss4("expired", sample_geometry(), date(2024, 1, 1), date(2024, 2, 1), session=fake)


def test_auth_error_codes():
    for code, text in ((401, "rejected"), (403, "active-session"), (429, "rate limit")):
        fake = FakeSession(post_response=FakeResponse(status_code=code, payload={"Description": "x"}))
        with _pytest.raises(BhoonidhiError, match=text):
            authenticate("u", "p", session=fake)
    with _pytest.raises(BhoonidhiError):
        authenticate("", "p")


def test_download_error_codes():
    for code, text in ((404, "not available"), (412, "concurrent"), (429, "rate limit"), (401, "expired")):
        fake = FakeSession(get_response=FakeResponse(status_code=code, payload={}))
        with _pytest.raises(BhoonidhiError, match=text):
            download_liss4_product("tok", "id", session=fake)


def test_feature_to_observation_and_logout():
    f = {"id": "RS2A_X", "collection": LISS4_COLLECTION, "geometry": sample_geometry(),
         "properties": {"datetime": "2024-03-05T05:10:00Z", "Online": "N", "gsd": 5.8}}
    obs = feature_to_observation(f, sample_geometry())
    assert obs.provider == "bhoonidhi" and obs.native_resolution_m == 5.8 and obs.date == "2024-03-05"
    assert obs.roi_coverage_pct == 100.0
    assert "offline_browse_and_order_only" in obs.quality_flags
    s = FakeSession(post_response=FakeResponse(status_code=200, payload={}))
    assert logout("refresh", session=s) is True
    assert s.last_post[0].endswith("/auth/logout")
    assert s.last_post[1]["headers"]["Authorization"] == "Bearer refresh"
