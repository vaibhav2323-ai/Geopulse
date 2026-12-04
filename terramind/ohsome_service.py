"""OpenStreetMap history statistics via the ohsome API v2 (HeiGIT).

The ohsome API v2 requires a (free) API key sent in the `Authorization` header (create one at
https://account.heigit.org/). v1 (`api.ohsome.org/v1`) was shut down on 30 Nov 2026 (no longer reachable,
checked 4 Dec 2026). Request/response shapes here match the live v2 OpenAPI spec (`/stats/features/{measure}.json`,
GeoJSON `aoi`, `time.start/end/interval`, columnar `result.timestamp/value`), checked 4 Dec 2026; without a key the
live API answers HTTP 401 "Authorization field missing". Set OHSOME_API_KEY in your .env.

Important: OSM statistics describe the *mapped database* at each timestamp. An increase in
mapped road length can reflect mapping activity rather than physical construction.
"""
from __future__ import annotations

from datetime import date
from typing import Any

import requests

DEFAULT_URL = "https://api.heigit.org/ohsome-api/v2"
ROAD_FILTER = ("highway in (motorway, trunk, primary, secondary, tertiary, unclassified, residential, "
               "motorway_link, trunk_link, primary_link, secondary_link, tertiary_link, service) and geometry:line")
BUILDING_FILTER = "building=* and geometry:polygon"
TIMEOUT = (10, 90)


class OhsomeError(RuntimeError):
    pass


def _post(path: str, payload: dict, api_key: str | None, base_url: str = DEFAULT_URL,
          session: requests.Session | None = None) -> dict:
    if not api_key:
        raise OhsomeError("ohsome API v2 requires an API key. Create one for free at https://account.heigit.org/ and set OHSOME_API_KEY in .env.")
    client = session or requests.Session()
    try:
        r = client.post(f"{base_url}{path}", json=payload, headers={"Authorization": api_key, "Accept": "application/json"}, timeout=TIMEOUT)
    except requests.RequestException as exc:
        raise OhsomeError(f"Could not reach the ohsome API: {exc}") from exc
    if r.status_code in (401, 403):
        raise OhsomeError(f"ohsome API rejected the API key (HTTP {r.status_code}).")
    if r.status_code == 429:
        raise OhsomeError("ohsome API quota/rate limit reached (HTTP 429). Wait before retrying.")
    if r.status_code == 422:
        raise OhsomeError(f"ohsome API validation error (HTTP 422): {r.text[:400]}")
    if r.status_code != 200:
        raise OhsomeError(f"ohsome API error HTTP {r.status_code}: {r.text[:400]}")
    try:
        return r.json()
    except ValueError as exc:
        raise OhsomeError("ohsome API returned a non-JSON response.") from exc


def parse_columnar(payload: dict) -> list[dict]:
    """Parse the v2 columnar result {"result": {"timestamp": [...], "value": [...]}} (v1 list form also accepted)."""
    result = payload.get("result")
    if isinstance(result, dict) and "timestamp" in result:
        return [{"timestamp": t, "value": v} for t, v in zip(result["timestamp"], result.get("value", []))]
    if isinstance(result, list):
        return [{"timestamp": r.get("timestamp"), "value": r.get("value")} for r in result]
    raise OhsomeError("Unexpected ohsome response format (no result timestamps).")


def feature_length_series(geometry: dict, start: date, end: date, *, interval: str = "P1Y",
                          filter_expr: str = ROAD_FILTER, api_key: str | None = None,
                          base_url: str = DEFAULT_URL, session: requests.Session | None = None) -> dict[str, Any]:
    """Mapped length (metres) of features matching `filter_expr` inside the ROI at each timestamp."""
    payload = {"aoi": geometry, "filter": filter_expr, "clip": True,
               "time": {"start": start.isoformat(), "end": end.isoformat(), "interval": interval}}
    data = _post("/stats/features/length.json", payload, api_key, base_url, session)
    series = parse_columnar(data)
    return {"series": series, "attribution": data.get("attribution", {"text": "© OpenStreetMap contributors"}),
            "api_version": data.get("apiVersion"), "filter": filter_expr}


def feature_count_series(geometry: dict, start: date, end: date, *, interval: str = "P1Y",
                         filter_expr: str = BUILDING_FILTER, api_key: str | None = None,
                         base_url: str = DEFAULT_URL, session: requests.Session | None = None) -> dict[str, Any]:
    payload = {"aoi": geometry, "filter": filter_expr,
               "time": {"start": start.isoformat(), "end": end.isoformat(), "interval": interval}}
    data = _post("/stats/features/count.json", payload, api_key, base_url, session)
    return {"series": parse_columnar(data), "attribution": data.get("attribution", {"text": "© OpenStreetMap contributors"}),
            "api_version": data.get("apiVersion"), "filter": filter_expr}


def osm_evidence(kind: str, series: list[dict], filter_expr: str) -> dict:
    return {
        "kind": kind,
        "source": "OpenStreetMap history via ohsome API v2 (HeiGIT)",
        "license": "ODbL (© OpenStreetMap contributors)",
        "series": series,
        "filter": filter_expr,
        "stance": "context",
        "caveat": "OSM timestamps record database edits, not the physical construction date.",
    }
