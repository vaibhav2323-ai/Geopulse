"""Authenticated client for the ISRO/NRSC Bhoonidhi data catalogue.

This module deliberately implements catalogue search and original-product download only.
Bhoonidhi products may be delivered as provider-specific archives/georeferenced rasters;
we do not assume an unverified band order or product packaging for LISS-IV.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from io import BytesIO
import json
import re
import time
from typing import Any
import zipfile

import requests

API_BASE = "https://bhoonidhi-api.nrsc.gov.in"
LISS4_COLLECTION = "ResourceSat-2A_LISS4-MX70_L2"
# Both Resourcesat-2 and 2A LISS-IV MX70 collections are listed in the official API spec
# (verified against https://bhoonidhi.nrsc.gov.in/bhoonidhi-api/ on 2026-12-04).
LISS4_COLLECTIONS = ["ResourceSat-2A_LISS4-MX70_L2", "ResourceSat-2_LISS4-MX70_L2"]
SEARCH_INTERVAL_S = 0.4  # documented limit: 3 search requests / second / IP
REQUEST_TIMEOUT = (15, 180)
MAX_DOWNLOAD_BYTES = 1_000_000_000  # prototype guardrail: 1 GB


class BhoonidhiError(RuntimeError):
    """Raised for authentication, catalogue or download errors."""


@dataclass
class BhoonidhiSession:
    access_token: str
    refresh_token: str | None
    expires_at: float


@dataclass
class DownloadedProduct:
    filename: str
    content: bytes
    content_type: str
    archive_members: list[str]


def authenticate(user_id: str, password: str, session: requests.Session | None = None) -> BhoonidhiSession:
    """Authenticate using the official password grant; credentials are not persisted."""
    if not user_id.strip() or not password:
        raise BhoonidhiError("Enter your registered Bhoonidhi user ID and password.")
    client = session or requests.Session()
    url = f"{API_BASE}/auth/token"
    try:
        response = client.post(
            url,
            json={"userId": user_id.strip(), "password": password, "grant_type": "password"},
            headers={"Accept": "application/json"},
            timeout=REQUEST_TIMEOUT,
        )
    except requests.RequestException as exc:
        raise BhoonidhiError(f"Could not reach Bhoonidhi authentication service: {exc}") from exc

    if response.status_code != 200:
        detail = _response_detail(response)
        if response.status_code == 401:
            raise BhoonidhiError("Bhoonidhi rejected the credentials (HTTP 401). Check the user ID and password.")
        if response.status_code == 403:
            raise BhoonidhiError("Bhoonidhi returned HTTP 403. The account may have reached its active-session limit.")
        if response.status_code == 429:
            raise BhoonidhiError("Bhoonidhi authentication rate limit reached (HTTP 429). Wait before retrying.")
        raise BhoonidhiError(f"Bhoonidhi authentication failed (HTTP {response.status_code}): {detail}")

    try:
        payload = response.json()
        token = payload["access_token"]
    except (ValueError, KeyError, TypeError) as exc:
        raise BhoonidhiError("Bhoonidhi authentication response did not contain an access_token.") from exc

    expires_in = int(payload.get("expires_in", 900))
    return BhoonidhiSession(
        access_token=token,
        refresh_token=payload.get("refresh_token"),
        expires_at=time.time() + max(60, expires_in - 30),
    )


def refresh_session(current: BhoonidhiSession, user_id: str, session: requests.Session | None = None) -> BhoonidhiSession:
    """Refresh a short-lived access token using the supplied refresh token."""
    if not current.refresh_token:
        raise BhoonidhiError("The Bhoonidhi session expired and no refresh token is available. Sign in again.")
    client = session or requests.Session()
    try:
        response = client.post(
            f"{API_BASE}/auth/token",
            json={"userId": user_id.strip(), "refresh_token": current.refresh_token, "grant_type": "refresh_token"},
            headers={"Accept": "application/json"},
            timeout=REQUEST_TIMEOUT,
        )
    except requests.RequestException as exc:
        raise BhoonidhiError(f"Could not refresh the Bhoonidhi session: {exc}") from exc
    if response.status_code != 200:
        raise BhoonidhiError(f"Bhoonidhi token refresh failed (HTTP {response.status_code}): {_response_detail(response)}")
    try:
        data = response.json()
        expires_in = int(data.get("expires_in", 900))
        return BhoonidhiSession(
            access_token=data["access_token"],
            refresh_token=data.get("refresh_token", current.refresh_token),
            expires_at=time.time() + max(60, expires_in - 30),
        )
    except (ValueError, KeyError, TypeError) as exc:
        raise BhoonidhiError("Bhoonidhi refresh response was not in the documented format.") from exc


def token_from_session_state(session_state: dict, user_id: str) -> BhoonidhiSession:
    """Return a still-valid session, refreshing it when the stored access token expired."""
    token = session_state.get("bhoo_access_token")
    refresh = session_state.get("bhoo_refresh_token")
    expiry = float(session_state.get("bhoo_token_expires_at", 0) or 0)
    current = BhoonidhiSession(str(token or ""), refresh, expiry)
    if not current.access_token:
        raise BhoonidhiError("No Bhoonidhi session is available. Authenticate again.")
    if time.time() >= current.expires_at:
        current = refresh_session(current, user_id)
        session_state["bhoo_access_token"] = current.access_token
        session_state["bhoo_refresh_token"] = current.refresh_token
        session_state["bhoo_token_expires_at"] = current.expires_at
    return current


def _response_detail(response: requests.Response) -> str:
    try:
        payload = response.json()
        if isinstance(payload, dict):
            parts = [payload.get("Description") or payload.get("description") or payload.get("message"), payload.get("Action")]
            text = " - ".join(str(p) for p in parts if p)
            return (text or str(payload))[:700]
    except ValueError:
        pass
    return (response.text or response.reason or "No error details supplied")[:700]


def search_liss4(
    access_token: str,
    geometry: dict,
    start: date,
    end: date,
    *,
    online_only: bool = True,
    limit: int = 100,
    session: requests.Session | None = None,
    collections: list[str] | None = None,
    max_pages: int = 1,
) -> list[dict[str, Any]]:
    """Search Resourcesat-2A LISS-IV products intersecting a GeoJSON ROI.

    The documented Search API accepts a STAC-style FeatureCollection query with
    collections, datetime and intersects. Online=Y is recommended for API downloads.
    """
    if end < start:
        raise ValueError("End date must not be earlier than start date.")
    if not isinstance(geometry, dict) or geometry.get("type") not in {"Polygon", "MultiPolygon"}:
        raise ValueError("Bhoonidhi search expects a GeoJSON Polygon or MultiPolygon geometry.")
    limit = max(1, min(int(limit), 500))
    payload: dict[str, Any] = {
        "collections": list(collections or [LISS4_COLLECTION]),
        "datetime": f"{start.isoformat()}T00:00:00Z/{end.isoformat()}T23:59:59Z",
        "intersects": geometry,
        "limit": limit,
    }
    if online_only:
        payload["filter"] = {"args": [{"property": "Online"}, "Y"], "op": "eq"}
        payload["filter-lang"] = "cql2-json"

    client = session or requests.Session()
    try:
        response = client.post(
            f"{API_BASE}/data/search",
            json=payload,
            headers={"Authorization": f"Bearer {access_token}", "Accept": "application/geo+json, application/json"},
            timeout=REQUEST_TIMEOUT,
        )
    except requests.RequestException as exc:
        raise BhoonidhiError(f"Bhoonidhi catalogue search failed: {exc}") from exc
    if response.status_code == 401:
        raise BhoonidhiError("Bhoonidhi session expired. Sign in again and repeat the search.")
    if response.status_code == 429:
        raise BhoonidhiError("Bhoonidhi search limit reached (3 requests/second/IP). Wait before retrying.")
    if response.status_code != 200:
        raise BhoonidhiError(f"Bhoonidhi search failed (HTTP {response.status_code}): {_response_detail(response)}")
    try:
        data = response.json()
    except ValueError as exc:
        raise BhoonidhiError("Bhoonidhi search returned a non-JSON response.") from exc
    features = data.get("features", []) if isinstance(data, dict) else []
    if not isinstance(features, list):
        raise BhoonidhiError("Unexpected Bhoonidhi catalogue response: 'features' is not a list.")
    # Pagination: the spec says a link with rel="next" is provided for GET and POST searches.
    pages = 1
    while pages < max(1, max_pages):
        nxt = next((l for l in (data.get("links") or []) if isinstance(l, dict) and l.get("rel") == "next"), None)
        if not nxt or not nxt.get("href"):
            break
        time.sleep(SEARCH_INTERVAL_S)
        headers = {"Authorization": f"Bearer {access_token}", "Accept": "application/geo+json, application/json"}
        try:
            if str(nxt.get("method", "GET")).upper() == "POST":
                body = {**payload, **(nxt.get("body") or {})}
                response = client.post(nxt["href"], json=body, headers=headers, timeout=REQUEST_TIMEOUT)
            else:
                response = client.get(nxt["href"], headers=headers, timeout=REQUEST_TIMEOUT)
        except requests.RequestException as exc:
            raise BhoonidhiError(f"Bhoonidhi catalogue pagination failed: {exc}") from exc
        if response.status_code != 200:
            raise BhoonidhiError(f"Bhoonidhi search page {pages + 1} failed (HTTP {response.status_code}): {_response_detail(response)}")
        data = response.json()
        page_features = data.get("features", []) if isinstance(data, dict) else []
        if not page_features:
            break
        features.extend(page_features)
        pages += 1
    if online_only:
        for feature in features:
            feature.setdefault("_terramind_online_filter", True)
    return features


def summarize_feature(feature: dict[str, Any]) -> dict[str, Any]:
    """Normalize inconsistent STAC-style metadata for display; preserve raw feature separately."""
    properties = feature.get("properties") or {}
    collection = feature.get("collection") or feature.get("collection_id") or LISS4_COLLECTION
    date_value = (
        properties.get("datetime")
        or properties.get("start_datetime")
        or properties.get("acquisitionDate")
        or properties.get("Acquisition_Date")
        or properties.get("Date")
        or "Unknown"
    )
    if isinstance(date_value, str) and len(date_value) >= 10:
        date_value = date_value[:10]
    online_value = properties.get("Online", properties.get("online", "Y (query filtered)" if feature.get("_terramind_online_filter") else "Unknown"))
    gsd_value = properties.get("gsd", properties.get("GSD", properties.get("resolution", "See product metadata")))
    platform = properties.get("platform", properties.get("satellite", properties.get("Satellite", "Resourcesat-2A")))
    return {
        "item_id": str(feature.get("id", "unknown")),
        "collection": collection,
        "acquisition_date": str(date_value),
        "online": str(online_value),
        "gsd": str(gsd_value),
        "platform": str(platform),
        "geometry": feature.get("geometry"),
        "properties": properties,
        "links": feature.get("links", []),
    }


def download_liss4_product(
    access_token: str,
    item_id: str,
    collection: str = LISS4_COLLECTION,
    *,
    session: requests.Session | None = None,
    max_bytes: int = MAX_DOWNLOAD_BYTES,
) -> DownloadedProduct:
    """Download a catalogue product when Bhoonidhi marks it online and available."""
    client = session or requests.Session()
    try:
        response = client.get(
            f"{API_BASE}/download",
            params={"id": item_id, "collection": collection},
            headers={"Authorization": f"Bearer {access_token}", "Accept": "*/*"},
            stream=True,
            timeout=REQUEST_TIMEOUT,
        )
    except requests.RequestException as exc:
        raise BhoonidhiError(f"Bhoonidhi product download failed: {exc}") from exc

    if response.status_code != 200:
        detail = _response_detail(response)
        code = response.status_code
        if code == 404:
            message = "This product is not available for direct API download. Check Online=Y or use Bhoonidhi Browse & Order for delayed products."
        elif code == 412:
            message = "Bhoonidhi concurrent-download limit reached. Wait for any current download to finish."
        elif code == 429:
            message = "Bhoonidhi download rate limit reached (2 requests/minute/IP). Wait before retrying."
        elif code == 401:
            message = "Bhoonidhi session expired. Sign in again."
        else:
            message = f"Bhoonidhi returned HTTP {code}: {detail}"
        response.close()
        raise BhoonidhiError(message)

    content_type = response.headers.get("Content-Type", "application/octet-stream")
    disposition = response.headers.get("Content-Disposition", "")
    filename_match = re.search(r"filename\*?=(?:UTF-8''|\")?([^\";]+)", disposition, flags=re.IGNORECASE)
    filename = filename_match.group(1).strip().strip('"') if filename_match else f"{item_id}.zip"
    filename = filename.replace("/", "_").replace("\\", "_")

    buffer = BytesIO()
    total = 0
    try:
        for chunk in response.iter_content(chunk_size=1024 * 1024):
            if not chunk:
                continue
            total += len(chunk)
            if total > max_bytes:
                raise BhoonidhiError(f"Download exceeded the prototype safety limit of {max_bytes // (1024 * 1024)} MB.")
            buffer.write(chunk)
    finally:
        response.close()
    content = buffer.getvalue()

    # Some gateway errors may arrive as HTTP 200 JSON. Detect those before treating them as imagery.
    if "json" in content_type.lower():
        try:
            payload = json.loads(content.decode("utf-8"))
            raise BhoonidhiError(f"Bhoonidhi returned a JSON response instead of a product file: {payload}")
        except UnicodeDecodeError:
            pass

    members: list[str] = []
    if zipfile.is_zipfile(BytesIO(content)):
        with zipfile.ZipFile(BytesIO(content)) as archive:
            members = [name for name in archive.namelist() if not name.endswith("/")]
    elif not filename_match:
        # Preserve a useful extension if the server did not send Content-Disposition.
        if "tiff" in content_type.lower() or "geotiff" in content_type.lower():
            filename = f"{item_id}.tif"
        elif "zip" not in content_type.lower():
            filename = f"{item_id}.download"
    return DownloadedProduct(filename, content, content_type, members)


def logout(refresh_token: str, session: requests.Session | None = None) -> bool:
    """Revoke a session (documented: POST /auth/logout with Bearer <refresh_token>)."""
    if not refresh_token:
        return False
    client = session or requests.Session()
    try:
        response = client.post(f"{API_BASE}/auth/logout", headers={"Authorization": f"Bearer {refresh_token}"}, timeout=REQUEST_TIMEOUT)
    except requests.RequestException:
        return False
    return response.status_code in (200, 204)


def feature_to_observation(feature: dict[str, Any], roi_geometry: dict | None = None):
    """Map a Bhoonidhi STAC feature to TerraMind's provider-independent Observation."""
    from .geo import coverage_pct
    from .models import Observation

    s = summarize_feature(feature)
    props = s["properties"]
    try:
        gsd = float(s["gsd"])
    except (TypeError, ValueError):
        gsd = 5.8
    cloud = props.get("eo:cloud_cover", props.get("CloudCover", props.get("cloud_cover")))
    try:
        cloud = float(cloud) if cloud is not None else None
    except (TypeError, ValueError):
        cloud = None
    obs = Observation(
        provider="bhoonidhi",
        collection=s["collection"],
        item_id=s["item_id"],
        acquired_at=str(props.get("datetime") or s["acquisition_date"]),
        platform=s["platform"],
        sensor="LISS-IV",
        native_resolution_m=gsd,
        cloud_cover_pct=cloud,
        bands=["B2", "B3", "B4"],
        footprint=s["geometry"],
        roi_coverage_pct=coverage_pct(roi_geometry, s["geometry"]) if roi_geometry and s["geometry"] else None,
        access="registration-required",
        license="NRSC data policy; verify product entitlement",
        processing_status="catalogued",
        raw=feature,
    )
    if str(s["online"]).upper().startswith("N"):
        obs.quality_flags.append("offline_browse_and_order_only")
    return obs
