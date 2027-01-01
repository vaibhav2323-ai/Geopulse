"""Copernicus Data Space Ecosystem (CDSE): the second open satellite-data provider.

What this module does
---------------------
* Catalogue search through the public CDSE STAC API (no account needed):
  Sentinel-2 L2A for analysis and Sentinel-1 GRD for catalogue discovery.
* Pixel access for Sentinel-2 L2A band files (JPEG2000 on the CDSE ``eodata`` S3 store)
  through GDAL/rasterio, using free S3 keys from the user's own ``.env``.
* Access tokens (OpenID Connect password grant, client ``cdse-public``) and streamed
  download of complete original products through the OData download service.

Credentials
-----------
Everything comes from environment variables / the git-ignored ``.env`` file:
``CDSE_USERNAME``, ``CDSE_PASSWORD`` (token + product download) and
``CDSE_S3_ACCESS_KEY``, ``CDSE_S3_SECRET_KEY`` (pixel reads). Nothing is hard-coded,
logged, written to disk or included in error messages.

Endpoints were verified against the live services and the official documentation on
2026-12-04 (see docs/research/DATA_SOURCES.md). Sentinel-1 is catalogue-only in this
prototype: SAR backscatter analysis is a pending feature.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
import hashlib
import os
from pathlib import Path
import re
import threading
import time
from typing import Any, Callable
from urllib.parse import urlparse

import requests

STAC_URL = "https://stac.dataspace.copernicus.eu/v1"
TOKEN_URL = "https://identity.dataspace.copernicus.eu/auth/realms/CDSE/protocol/openid-connect/token"
CLIENT_ID = "cdse-public"
ODATA_CATALOGUE = "https://catalogue.dataspace.copernicus.eu/odata/v1"
DOWNLOAD_BASE = "https://download.dataspace.copernicus.eu/odata/v1"
S3_ENDPOINT = "eodata.dataspace.copernicus.eu"
S3_KEYS_MANAGER = "https://eodata-s3keysmanager.dataspace.copernicus.eu/"
REGISTER_URL = "https://dataspace.copernicus.eu/"

S2_COLLECTION = "sentinel-2-l2a"
S1_COLLECTION = "sentinel-1-grd"

REQUEST_TIMEOUT = (15, 120)
MAX_DOWNLOAD_BYTES = 2_000_000_000  # prototype guardrail; a Sentinel-2 L2A tile is ~0.5-1.3 GB
TOKEN_SAFETY_MARGIN_S = 30
_ALLOWED_DOWNLOAD_HOSTS = {"download.dataspace.copernicus.eu", "zipper.dataspace.copernicus.eu"}
_UUID = re.compile(r"Products\(([0-9a-fA-F-]{36})\)")


class CDSEError(RuntimeError):
    """CDSE authentication, catalogue, access or download error (never contains secrets)."""

    def __init__(self, message: str, *, status: int | None = None, code: str | None = None, trace_id: str | None = None):
        super().__init__(message)
        self.status = status
        self.code = code
        self.trace_id = trace_id


# ---------------------------------------------------------------------------
# Configuration status (values are never returned, only whether they are set)
# ---------------------------------------------------------------------------

def credential_status(env: dict[str, str] | None = None) -> dict[str, bool]:
    env = os.environ if env is None else env
    return {
        "account": bool(env.get("CDSE_USERNAME")) and bool(env.get("CDSE_PASSWORD")),
        "s3_keys": bool(env.get("CDSE_S3_ACCESS_KEY")) and bool(env.get("CDSE_S3_SECRET_KEY")),
    }


def gdal_s3_options(env: dict[str, str] | None = None) -> dict[str, str]:
    """GDAL configuration for the CDSE ``eodata`` S3 store. Raises CDSEError if keys are missing."""
    env = os.environ if env is None else env
    access, secret = env.get("CDSE_S3_ACCESS_KEY"), env.get("CDSE_S3_SECRET_KEY")
    if not access or not secret:
        raise CDSEError(
            "Reading Copernicus Data Space pixels needs free S3 keys. Create them at "
            f"{S3_KEYS_MANAGER} (log in with your CDSE account) and put CDSE_S3_ACCESS_KEY and "
            "CDSE_S3_SECRET_KEY in your local .env file, then restart GeoPulse. Catalogue search works without them."
        )
    return {
        "AWS_ACCESS_KEY_ID": access,
        "AWS_SECRET_ACCESS_KEY": secret,
        "AWS_S3_ENDPOINT": env.get("CDSE_S3_ENDPOINT", S3_ENDPOINT),
        "AWS_HTTPS": env.get("CDSE_S3_HTTPS", "YES"),
        "AWS_VIRTUAL_HOSTING": "FALSE",
        "AWS_REGION": "default",
    }


_GDAL_CONFIGURED: tuple | None = None
_GDAL_LOCK = threading.Lock()
_GDAL_KEYS = ("AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY", "AWS_S3_ENDPOINT", "AWS_HTTPS", "AWS_VIRTUAL_HOSTING", "AWS_REGION")


def configure_gdal() -> None:
    """Make the CDSE S3 settings visible to GDAL in every thread of this process.

    rasterio refuses AWS keys as Env options (it expects boto3), and GDAL config options set from a
    worker thread are thread-local (found in the first live run), so the values are placed only in this
    process's environment, which GDAL consults from every thread. They live only in memory (never on disk
    or in logs) and override any AWS_* variables for this process.
    Call it from the main thread before starting parallel reads; it is also safe to call repeatedly.
    """
    global _GDAL_CONFIGURED
    options = gdal_s3_options()
    fingerprint = tuple(sorted((k, hashlib.sha256(v.encode()).hexdigest()) for k, v in options.items()))
    with _GDAL_LOCK:
        if fingerprint == _GDAL_CONFIGURED and all(os.environ.get(k) == options[k] for k in _GDAL_KEYS):
            return
        os.environ.update(options)
        _GDAL_CONFIGURED = fingerprint


def clear_gdal_config() -> None:
    """Remove the CDSE S3 settings from this process (used by tests)."""
    global _GDAL_CONFIGURED
    with _GDAL_LOCK:
        for key in _GDAL_KEYS:
            os.environ.pop(key, None)
        _GDAL_CONFIGURED = None


def prepare_gdal_path(href: str) -> str:
    """Ensure GDAL is configured for CDSE S3 and return the ``/vsis3/`` path for an ``s3://eodata/...`` href.

    The raw ``/vsis3/`` path keeps rasterio from substituting a boto3/AWS session.
    """
    configure_gdal()
    return "/vsis3/" + str(href)[len("s3://"):]


def is_cdse_href(href: str) -> bool:
    return str(href).startswith("s3://eodata/")


# ---------------------------------------------------------------------------
# Catalogue (public)
# ---------------------------------------------------------------------------

def open_catalog(url: str = STAC_URL):
    """Open the public CDSE STAC API (no signing or login needed for search)."""
    from pystac_client import Client

    return Client.open(url)


def search_sentinel1(
    catalog: Any,
    geometry: dict,
    start: date,
    end: date,
    *,
    max_items: int = 100,
    instrument_mode: str | None = "IW",
) -> list[dict]:
    """Catalogue-only Sentinel-1 GRD discovery (radar sees through cloud).

    Returns plain summaries; SAR analysis is not implemented in this prototype.
    """
    if end < start:
        raise ValueError("End date must be on or after start date.")
    search = catalog.search(
        collections=[S1_COLLECTION],
        intersects=geometry,
        datetime=f"{start.isoformat()}T00:00:00Z/{end.isoformat()}T23:59:59Z",
        max_items=max_items,
        limit=min(max_items, 100),
    )
    out = []
    for item in search.items():
        raw = item.to_dict() if hasattr(item, "to_dict") else dict(item)
        summary = summarize_s1_item(raw)
        if instrument_mode and summary["mode"] and summary["mode"] != instrument_mode:
            continue
        out.append(summary)
    out.sort(key=lambda s: s["acquired_at"])
    return out


def summarize_s1_item(raw: dict) -> dict:
    props = raw.get("properties", {})
    return {
        "item_id": raw.get("id"),
        "acquired_at": props.get("datetime") or props.get("start_datetime"),
        "platform": props.get("platform"),
        "mode": props.get("sar:instrument_mode"),
        "polarizations": ", ".join(props.get("sar:polarizations") or []),
        "orbit": props.get("sat:orbit_state"),
        "relative_orbit": props.get("sat:relative_orbit"),
        "product_type": props.get("product:type"),
    }


def product_id_from_item(raw_or_item: Any) -> str | None:
    """The OData product UUID (needed for download) from a CDSE STAC item's Product asset."""
    raw = raw_or_item.to_dict() if hasattr(raw_or_item, "to_dict") else raw_or_item
    for key in ("Product", "product"):
        asset = (raw.get("assets") or {}).get(key)
        if asset:
            m = _UUID.search(asset.get("href", ""))
            if m:
                return m.group(1)
    return None


def product_info(product_id: str, session: requests.Session | None = None) -> dict:
    """Public OData metadata: name, size in bytes, online status, S3 path, checksum."""
    client = session or requests.Session()
    try:
        r = client.get(f"{ODATA_CATALOGUE}/Products({product_id})", timeout=REQUEST_TIMEOUT)
    except requests.RequestException as exc:
        raise CDSEError(f"Could not reach the CDSE catalogue: {exc.__class__.__name__}") from exc
    if r.status_code != 200:
        raise _error_from_response(r, "CDSE product lookup failed")
    data = r.json()
    checksum = next((c for c in data.get("Checksum") or [] if c.get("Algorithm") == "MD5"), None)
    return {
        "id": data.get("Id", product_id),
        "name": data.get("Name"),
        "size_bytes": data.get("ContentLength"),
        "online": data.get("Online"),
        "s3_path": data.get("S3Path"),
        "md5": checksum.get("Value") if checksum else None,
    }


# ---------------------------------------------------------------------------
# Authentication (OpenID Connect password grant)
# ---------------------------------------------------------------------------

@dataclass
class CDSEToken:
    access_token: str
    refresh_token: str | None
    expires_at: float
    refresh_expires_at: float | None

    def __repr__(self) -> str:  # never print tokens
        return f"CDSEToken(expires_in={max(0, int(self.expires_at - time.time()))}s)"

    @property
    def valid(self) -> bool:
        return time.time() < self.expires_at - TOKEN_SAFETY_MARGIN_S


def _token_from_json(data: dict) -> CDSEToken:
    now = time.time()
    if not data.get("access_token"):
        raise CDSEError("CDSE login returned no access token.")
    refresh_in = data.get("refresh_expires_in")
    return CDSEToken(
        access_token=data["access_token"],
        refresh_token=data.get("refresh_token"),
        expires_at=now + float(data.get("expires_in", 600)),
        refresh_expires_at=now + float(refresh_in) if refresh_in else None,
    )


def get_token(username: str, password: str, totp: str | None = None, session: requests.Session | None = None) -> CDSEToken:
    """Log in with a CDSE account. ``totp`` is the 6-digit code if two-factor login is on."""
    if not (username or "").strip() or not password:
        raise CDSEError("Set CDSE_USERNAME and CDSE_PASSWORD in your local .env file (free account at "
                        f"{REGISTER_URL}).")
    form = {"grant_type": "password", "client_id": CLIENT_ID, "username": username.strip(), "password": password}
    if totp:
        form["totp"] = totp.strip()
    return _post_token(form, session)


def refresh(token: CDSEToken, session: requests.Session | None = None) -> CDSEToken:
    if not token.refresh_token or (token.refresh_expires_at and time.time() >= token.refresh_expires_at):
        raise CDSEError("The CDSE session has expired. Log in again.")
    return _post_token({"grant_type": "refresh_token", "client_id": CLIENT_ID, "refresh_token": token.refresh_token}, session)


def token_from_env(totp: str | None = None, session: requests.Session | None = None) -> CDSEToken:
    return get_token(os.environ.get("CDSE_USERNAME", ""), os.environ.get("CDSE_PASSWORD", ""), totp, session)


def _post_token(form: dict, session: requests.Session | None) -> CDSEToken:
    client = session or requests.Session()
    try:
        r = client.post(TOKEN_URL, data=form, headers={"Accept": "application/json"}, timeout=REQUEST_TIMEOUT)
    except requests.RequestException as exc:
        raise CDSEError(f"Could not reach the CDSE login service: {exc.__class__.__name__}") from exc
    if r.status_code != 200:
        raise _error_from_response(r, "CDSE login failed")
    return _token_from_json(r.json())


def _error_from_response(r: requests.Response, prefix: str) -> CDSEError:
    """Turn Keycloak ({error, error_description}) or OData/zipper ({code, message, trace-id}) errors into CDSEError."""
    code = message = trace = None
    try:
        body = r.json()
        if isinstance(body, dict):
            code = body.get("code") or body.get("error")
            message = body.get("message") or body.get("error_description") or body.get("detail")
            trace = body.get("trace-id")
    except ValueError:
        pass
    hint = {
        401: "Check CDSE_USERNAME / CDSE_PASSWORD (and the 2FA code if enabled), or the token has expired.",
        403: "Your account is not allowed to access this resource, or your quota is used up.",
        404: "Product not found.",
        429: "Too many requests: CDSE rate limit reached. Wait and retry.",
    }.get(r.status_code, "")
    text = f"{prefix} (HTTP {r.status_code}{', ' + str(code) if code else ''})"
    if message:
        text += f": {message}"
    if hint:
        text += f". {hint}"
    return CDSEError(text, status=r.status_code, code=str(code) if code else None, trace_id=trace)


# ---------------------------------------------------------------------------
# Original product download (OData $value, streamed to disk)
# ---------------------------------------------------------------------------

def download_product(
    product_id: str,
    token: CDSEToken,
    dest_dir: Path,
    *,
    filename: str | None = None,
    expected_md5: str | None = None,
    max_bytes: int = MAX_DOWNLOAD_BYTES,
    session: requests.Session | None = None,
    progress: Callable[[int, int | None], None] | None = None,
    chunk_size: int = 4 * 1024 * 1024,
) -> Path:
    """Stream a full product archive (.zip) to ``dest_dir``. Writes ``<name>.part`` and renames on success.

    Redirects are followed manually so the bearer token is only ever sent to CDSE download hosts.
    """
    if not token.valid:
        raise CDSEError("The CDSE access token has expired. Log in again.")
    client = session or requests.Session()
    url = f"{DOWNLOAD_BASE}/Products({product_id})/$value"
    headers = {"Authorization": f"Bearer {token.access_token}"}
    response = None
    for _ in range(5):
        host = urlparse(url).hostname or ""
        if host not in _ALLOWED_DOWNLOAD_HOSTS:
            raise CDSEError(f"Refusing to send the CDSE token to unexpected host '{host}'.")
        try:
            response = client.get(url, headers=headers, stream=True, allow_redirects=False, timeout=REQUEST_TIMEOUT)
        except requests.RequestException as exc:
            raise CDSEError(f"CDSE download failed: {exc.__class__.__name__}") from exc
        if response.status_code in (301, 302, 303, 307, 308) and response.headers.get("Location"):
            url = response.headers["Location"]
            response.close()
            continue
        break
    if response is None or response.status_code != 200:
        raise _error_from_response(response, "CDSE download failed") if response is not None else CDSEError("CDSE download failed")
    total = response.headers.get("Content-Length")
    total_i = int(total) if total and total.isdigit() else None
    if total_i and total_i > max_bytes:
        response.close()
        raise CDSEError(f"Product is {total_i / 1e9:.2f} GB, above the {max_bytes / 1e9:.1f} GB prototype limit.")
    name = filename or _filename_from_headers(response.headers) or f"{product_id}.zip"
    name = Path(name).name  # no path components from the server
    dest_dir = Path(dest_dir)
    dest_dir.mkdir(parents=True, exist_ok=True)
    part = dest_dir / (name + ".part")
    md5 = hashlib.md5(usedforsecurity=False)  # noqa: S324 - integrity check against the provider's published MD5
    written = 0
    try:
        with open(part, "wb") as fh:
            for chunk in response.iter_content(chunk_size=chunk_size):
                if not chunk:
                    continue
                written += len(chunk)
                if written > max_bytes:
                    raise CDSEError(f"Download exceeded the {max_bytes / 1e9:.1f} GB prototype limit; stopped.")
                fh.write(chunk)
                md5.update(chunk)
                if progress:
                    progress(written, total_i)
    except BaseException:
        part.unlink(missing_ok=True)
        raise
    finally:
        response.close()
    if total_i is not None and written != total_i:
        part.unlink(missing_ok=True)
        raise CDSEError(f"Incomplete download: received {written} of {total_i} bytes.")
    if expected_md5 and md5.hexdigest().lower() != expected_md5.lower():
        part.unlink(missing_ok=True)
        raise CDSEError("Downloaded file failed the MD5 integrity check against the CDSE catalogue.")
    final = dest_dir / name
    part.replace(final)
    return final


def _filename_from_headers(headers: Any) -> str | None:
    cd = headers.get("Content-Disposition") or ""
    m = re.search(r'filename\*?=(?:UTF-8\'\')?"?([^";]+)"?', cd)
    return m.group(1) if m else None


def provider_status() -> dict[str, Any]:
    """Summary used by the dashboard's Status tab (no network unless a probe is given)."""
    status = credential_status()
    return {
        "catalogue": "public (no login)",
        "account_configured": status["account"],
        "s3_keys_configured": status["s3_keys"],
        "pixel_reads": "ready" if status["s3_keys"] else "needs CDSE_S3_ACCESS_KEY / CDSE_S3_SECRET_KEY",
        "product_download": "ready" if status["account"] else "needs CDSE_USERNAME / CDSE_PASSWORD",
    }


__all__ = [
    "STAC_URL", "TOKEN_URL", "S3_ENDPOINT", "S3_KEYS_MANAGER", "S2_COLLECTION", "S1_COLLECTION", "CDSEError", "CDSEToken",
    "credential_status", "gdal_s3_options", "configure_gdal", "clear_gdal_config", "prepare_gdal_path", "is_cdse_href", "open_catalog", "search_sentinel1", "summarize_s1_item",
    "product_id_from_item", "product_info", "get_token", "refresh", "token_from_env", "download_product", "provider_status",
]
