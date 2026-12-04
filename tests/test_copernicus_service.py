"""Copernicus Data Space Ecosystem (CDSE) connector tests.

* Catalogue mapping uses a trimmed REAL CDSE STAC response (tests/fixtures).
* Login/download use mocked HTTP sessions: no credentials or network are needed.
* Pixel reads use a local fake S3 server (127.0.0.1) serving a synthetic test raster, so the
  real GDAL /vsis3/ code path is exercised offline. Synthetic rasters are not satellite data.
"""
from __future__ import annotations

from datetime import date
import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import threading

import numpy as np
import pystac
import pytest

from terramind import copernicus_service as cdse
from terramind.sensors import SENTINEL2_L2A_CDSE, STAC_PROFILES, get_profile
from terramind.stac_service import deduplicate_observations, item_to_observation, search_observations

FIX = Path(__file__).parent / "fixtures"


def real_fc():
    return json.loads((FIX / "cdse_sentinel2_items_akurdi.json").read_text())


class FakeResponse:
    def __init__(self, status_code=200, payload=None, content=b"", headers=None):
        self.status_code = status_code
        self._payload = payload
        self.content = content
        self.headers = headers or {}
        self.closed = False

    def json(self):
        if self._payload is None:
            raise ValueError("not json")
        return self._payload

    def iter_content(self, chunk_size=1024):
        for i in range(0, len(self.content), max(1, chunk_size)):
            yield self.content[i:i + chunk_size]

    def close(self):
        self.closed = True


class FakeSession:
    def __init__(self, posts=None, gets=None):
        self.posts = list(posts or [])
        self.gets = list(gets or [])
        self.post_calls, self.get_calls = [], []

    def post(self, url, **kw):
        self.post_calls.append((url, kw))
        return self.posts.pop(0)

    def get(self, url, **kw):
        self.get_calls.append((url, kw))
        return self.gets.pop(0)


TOKEN_JSON = {"access_token": "test-access", "refresh_token": "test-refresh", "expires_in": 600, "refresh_expires_in": 3600}


# --------------------------------------------------------------------------- profile + catalogue

def test_cdse_profile_registered_and_supports_indices():
    assert "sentinel-2-l2a-cdse" in STAC_PROFILES
    p = get_profile("sentinel-2-l2a-cdse")
    assert p.provider == "copernicus-dataspace"
    assert set(p.supported_indices) == {"ndvi", "ndwi", "mndwi", "ndbi"}
    assert p.mask_asset == "SCL_20m"


def test_baseline_offset_read_from_processing_version():
    assert SENTINEL2_L2A_CDSE.scale_offset({"processing:version": "05.11"}, "red") == (1e-4, -0.1)
    assert SENTINEL2_L2A_CDSE.scale_offset({"processing:version": "03.01"}, "red") == (1e-4, 0.0)


def test_real_cdse_item_maps_to_observation(akurdi):
    item = pystac.Item.from_dict(real_fc()["features"][0])
    obs = item_to_observation(item, SENTINEL2_L2A_CDSE, akurdi)
    assert obs.provider == "copernicus-dataspace"
    assert obs.item_id == "S2B_MSIL2A_20250103T053129_N0511_R105_T43QCA_20250103T090824"
    assert obs.tile_id == "43QCA"
    assert obs.processing_baseline == "05.11"
    assert obs.cloud_cover_pct == 0.98
    assert obs.roi_coverage_pct == 100.0
    assert obs.date == "2025-01-03"
    assert set(obs.bands) == {"B02_10m", "B03_10m", "B04_10m", "B08_10m", "B11_20m"}
    assert obs.access == "free-registration"


def test_real_cdse_items_are_not_falsely_deduplicated(akurdi):
    obs = [item_to_observation(f, SENTINEL2_L2A_CDSE, akurdi) for f in real_fc()["features"]]
    unique, removed = deduplicate_observations(obs)
    assert len(unique) == 3 and removed == []


def test_search_observations_with_cdse_catalog(akurdi):
    class Search:
        def items(self):
            return [pystac.Item.from_dict(f) for f in real_fc()["features"]]

    class Catalog:
        def search(self, **kw):
            self.kw = kw
            return Search()

    cat = Catalog()
    found = search_observations(cat, akurdi, date(2025, 1, 1), date(2025, 2, 28), profile=SENTINEL2_L2A_CDSE, max_cloud=1.0)
    assert cat.kw["collections"] == ["sentinel-2-l2a"]
    assert cat.kw["limit"] == 100  # CDSE rejects >100 per page for sentinel-2-l2a (live LimitValidationError, 2026-12-04)
    cat2 = Catalog()
    search_observations(cat2, akurdi, date(2025, 1, 1), date(2025, 2, 28), max_items=500)
    assert cat2.kw["limit"] == 250  # Planetary Computer unchanged
    assert [o.date for o in found["observations"]] == ["2025-01-03", "2025-01-18"]
    search_observations(cat, akurdi, date(2025, 1, 1), date(2025, 2, 28), profile=SENTINEL2_L2A_CDSE, max_items=20)
    assert cat.kw["limit"] == 20  # 1.49 % cloud filtered out


def test_product_id_from_real_item():
    assert cdse.product_id_from_item(real_fc()["features"][0]) == "ed0ecaba-1254-45da-9512-ca10356a4c9a"
    assert cdse.product_id_from_item({"assets": {}}) is None


def test_sentinel1_summary_from_real_item(akurdi):
    raw = real_fc()["s1_example"]

    class Search:
        def items(self):
            return [raw]

    class Catalog:
        def search(self, **kw):
            self.kw = kw
            return Search()

    cat = Catalog()
    out = cdse.search_sentinel1(cat, akurdi, date(2025, 1, 1), date(2025, 1, 31))
    assert cat.kw["collections"] == ["sentinel-1-grd"]
    assert out[0]["mode"] == "IW" and out[0]["polarizations"] == "VV, VH" and out[0]["orbit"] == "descending"


def test_product_info_parses_odata():
    payload = json.loads((FIX / "cdse_odata_product.json").read_text())
    s = FakeSession(gets=[FakeResponse(200, payload)])
    info = cdse.product_info("ed0ecaba-1254-45da-9512-ca10356a4c9a", session=s)
    assert info["size_bytes"] == 1213044442 and info["online"] is True
    assert info["md5"] == "0d426f8e1aaf2984d1d39213633a58a0"
    assert s.get_calls[0][0].startswith("https://catalogue.dataspace.copernicus.eu/odata/v1/Products(")


# --------------------------------------------------------------------------- credentials + login

def test_credential_status_never_returns_values():
    st = cdse.credential_status({"CDSE_USERNAME": "u", "CDSE_PASSWORD": "p"})
    assert st == {"account": True, "s3_keys": False}
    assert all(isinstance(v, bool) for v in st.values())


def test_missing_s3_keys_gives_actionable_error():
    with pytest.raises(cdse.CDSEError, match="CDSE_S3_ACCESS_KEY"):
        cdse.gdal_s3_options({})


def test_s3_options_for_eodata():
    opts = cdse.gdal_s3_options({"CDSE_S3_ACCESS_KEY": "a", "CDSE_S3_SECRET_KEY": "b"})
    assert opts["AWS_S3_ENDPOINT"] == "eodata.dataspace.copernicus.eu"
    assert opts["AWS_VIRTUAL_HOSTING"] == "FALSE" and opts["AWS_HTTPS"] == "YES"


def test_login_uses_documented_password_grant():
    s = FakeSession(posts=[FakeResponse(200, TOKEN_JSON)])
    tok = cdse.get_token("user@example.org", "pw", totp="123456", session=s)
    url, kw = s.post_calls[0]
    assert url == "https://identity.dataspace.copernicus.eu/auth/realms/CDSE/protocol/openid-connect/token"
    assert kw["data"]["grant_type"] == "password" and kw["data"]["client_id"] == "cdse-public"
    assert kw["data"]["totp"] == "123456"
    assert tok.valid and "test-access" not in repr(tok)


def test_login_requires_credentials():
    with pytest.raises(cdse.CDSEError, match="CDSE_USERNAME"):
        cdse.get_token("", "")


def test_login_error_is_parsed_without_leaking_password():
    body = {"error": "invalid_grant", "error_description": "Invalid user credentials"}
    s = FakeSession(posts=[FakeResponse(401, body)])
    with pytest.raises(cdse.CDSEError) as exc:
        cdse.get_token("user", "s3cret-pw", session=s)
    assert exc.value.status == 401 and exc.value.code == "invalid_grant"
    assert "s3cret-pw" not in str(exc.value)


def test_refresh_uses_refresh_grant():
    s = FakeSession(posts=[FakeResponse(200, TOKEN_JSON), FakeResponse(200, TOKEN_JSON)])
    tok = cdse.get_token("u", "p", session=s)
    cdse.refresh(tok, session=s)
    assert s.post_calls[1][1]["data"] == {"grant_type": "refresh_token", "client_id": "cdse-public", "refresh_token": "test-refresh"}


# --------------------------------------------------------------------------- download

def _token():
    return cdse._token_from_json(TOKEN_JSON)


def test_download_real_401_body_is_reported():
    real = json.loads((FIX / "cdse_401_token_not_found.json").read_text())
    s = FakeSession(gets=[FakeResponse(401, real["body"])])
    with pytest.raises(cdse.CDSEError) as exc:
        cdse.download_product("ed0ecaba-1254-45da-9512-ca10356a4c9a", _token(), Path("/nonexistent"), session=s)
    assert exc.value.code == "DAT-ZIP-604" and exc.value.trace_id == "f1faaa129ff52bf97a29bc250e535829"


def test_download_streams_follows_cdse_redirect_and_checks_md5(tmp_path):
    data = b"PK\x03\x04 test archive bytes" * 100
    s = FakeSession(gets=[
        FakeResponse(307, headers={"Location": "https://zipper.dataspace.copernicus.eu/odata/v1/Products(x)/$value"}),
        FakeResponse(200, content=data, headers={"Content-Length": str(len(data)), "Content-Disposition": 'attachment; filename="S2B_TEST.zip"'}),
    ])
    out = cdse.download_product("x", _token(), tmp_path, expected_md5=hashlib.md5(data).hexdigest(), session=s, chunk_size=64)
    assert out.name == "S2B_TEST.zip" and out.read_bytes() == data
    assert not list(tmp_path.glob("*.part"))
    assert all(kw["headers"]["Authorization"] == "Bearer test-access" for _, kw in s.get_calls)
    assert all(kw["allow_redirects"] is False for _, kw in s.get_calls)


def test_download_refuses_to_send_token_to_foreign_host(tmp_path):
    s = FakeSession(gets=[FakeResponse(302, headers={"Location": "https://evil.example.com/file"})])
    with pytest.raises(cdse.CDSEError, match="unexpected host"):
        cdse.download_product("x", _token(), tmp_path, session=s)
    assert len(s.get_calls) == 1


def test_download_md5_mismatch_removes_partial(tmp_path):
    data = b"abc" * 10
    s = FakeSession(gets=[FakeResponse(200, content=data, headers={"Content-Length": str(len(data))})])
    with pytest.raises(cdse.CDSEError, match="MD5"):
        cdse.download_product("x", _token(), tmp_path, expected_md5="0" * 32, session=s)
    assert list(tmp_path.iterdir()) == []


def test_download_size_guardrail(tmp_path):
    s = FakeSession(gets=[FakeResponse(200, content=b"", headers={"Content-Length": str(10**12)})])
    with pytest.raises(cdse.CDSEError, match="prototype limit"):
        cdse.download_product("x", _token(), tmp_path, session=s)


def test_expired_token_rejected(tmp_path):
    tok = _token()
    tok.expires_at = 0
    with pytest.raises(cdse.CDSEError, match="expired"):
        cdse.download_product("x", tok, tmp_path, session=FakeSession())


# --------------------------------------------------------------------------- pixel reads via local fake S3

class _FakeS3(BaseHTTPRequestHandler):
    files: dict[str, bytes] = {}
    seen: list[dict] = []

    def log_message(self, *a):
        pass

    def _serve(self, body_wanted: bool):
        _FakeS3.seen.append({"path": self.path, "auth": self.headers.get("Authorization", "")})
        data = self.files.get(self.path.split("?")[0])
        if data is None:
            self.send_response(404)
            self.end_headers()
            return
        rng = self.headers.get("Range")
        if rng and rng.startswith("bytes="):
            a, b = rng[6:].split("-")
            a, b = int(a), min(int(b) if b else len(data) - 1, len(data) - 1)
            chunk = data[a:b + 1]
            self.send_response(206)
            self.send_header("Content-Range", f"bytes {a}-{b}/{len(data)}")
        else:
            chunk = data
            self.send_response(200)
        self.send_header("Content-Length", str(len(chunk)))
        self.end_headers()
        if body_wanted:
            self.wfile.write(chunk)

    def do_GET(self):
        self._serve(True)

    def do_HEAD(self):
        self._serve(False)


def _fake_s3_env(tmp_path, monkeypatch):
    import rasterio
    from rasterio.transform import from_origin

    import synthetic

    arr = np.full((synthetic.SIZE, synthetic.SIZE), 1234, dtype=np.uint16)
    tif = tmp_path / "band.tif"
    with rasterio.open(tif, "w", driver="GTiff", height=arr.shape[0], width=arr.shape[1], count=1, dtype="uint16",
                       crs=f"EPSG:{synthetic.EPSG}", transform=from_origin(synthetic.ORIGIN_X, synthetic.ORIGIN_Y, 10, 10), nodata=0) as dst:
        dst.write(arr, 1)
    _FakeS3.files = {"/eodata/Sentinel-2/test/band.tif": tif.read_bytes()}
    _FakeS3.seen = []
    server = ThreadingHTTPServer(("127.0.0.1", 0), _FakeS3)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    monkeypatch.setenv("CDSE_S3_ACCESS_KEY", "test-access-key")
    monkeypatch.setenv("CDSE_S3_SECRET_KEY", "test-secret-key")
    monkeypatch.setenv("CDSE_S3_ENDPOINT", f"127.0.0.1:{server.server_address[1]}")
    monkeypatch.setenv("CDSE_S3_HTTPS", "NO")
    monkeypatch.setenv("NO_PROXY", "127.0.0.1,localhost")
    monkeypatch.setenv("no_proxy", "127.0.0.1,localhost")
    for var in ("HTTPS_PROXY", "https_proxy", "HTTP_PROXY", "http_proxy", "ALL_PROXY", "all_proxy"):
        monkeypatch.delenv(var, raising=False)  # the fake S3 server is local; never route it through a proxy
    for var in cdse._GDAL_KEYS:
        monkeypatch.delenv(var, raising=False)  # snapshot so any pre-existing AWS_* values are restored afterwards
    cdse.clear_gdal_config()
    return server, synthetic


def test_read_band_from_cdse_s3_uses_signed_vsis3_requests(tmp_path, monkeypatch):
    from terramind.raster_analysis import make_grid, read_band

    server, synthetic = _fake_s3_env(tmp_path, monkeypatch)
    try:
        grid = make_grid(synthetic.roi_geometry(), 10.0)
        out = read_band("s3://eodata/Sentinel-2/test/band.tif", grid)
    finally:
        server.shutdown()
        cdse.clear_gdal_config()
    assert np.nanmedian(out) == pytest.approx(1234, abs=1)
    assert _FakeS3.seen, "GDAL never contacted the configured S3 endpoint"
    assert all(r["path"].startswith("/eodata/") for r in _FakeS3.seen)  # path-style addressing
    assert any("AWS4-HMAC-SHA256" in r["auth"] and "test-access-key" in r["auth"] for r in _FakeS3.seen)
    assert not any("test-secret-key" in r["auth"] for r in _FakeS3.seen)


def test_first_cdse_read_in_worker_thread_works_for_all_threads(tmp_path, monkeypatch):
    """Regression (live run on the team's laptop, 4 Dec 2026): when the first read happened in a worker
    thread, the keys only reached that thread; its read came back empty and later reads failed."""
    from concurrent.futures import ThreadPoolExecutor

    from terramind.raster_analysis import make_grid, read_band

    server, synthetic = _fake_s3_env(tmp_path, monkeypatch)
    try:
        grid = make_grid(synthetic.roi_geometry(), 10.0)
        with ThreadPoolExecutor(max_workers=3) as pool:
            outs = list(pool.map(lambda _: read_band("s3://eodata/Sentinel-2/test/band.tif", grid), range(6)))
    finally:
        server.shutdown()
        cdse.clear_gdal_config()
    assert all(np.nanmedian(o) == pytest.approx(1234, abs=1) for o in outs)
