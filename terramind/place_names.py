"""Optional place names for clicked map locations via OpenStreetMap Nominatim (reverse geocoding).

Usage policy (https://operations.osmfoundation.org/policies/nominatim/, checked 4 Dec 2026):
at most 1 request per second, an identifying User-Agent, no bulk or systematic queries, cache results and
show the OSM attribution. TerraMind calls it only when a user clicks a point (one request per click, cached),
never in loops. The User-Agent identifies the software only, not the user. Failures return None: the
coordinates are always shown, so a missing name never blocks the analysis.
"""
from __future__ import annotations

import threading
import time
from functools import lru_cache

import requests

from . import __version__

NOMINATIM_REVERSE = "https://nominatim.openstreetmap.org/reverse"
USER_AGENT = f"TerraMind-ROI-prototype/{__version__} (research prototype; contact via project repository)"
ATTRIBUTION = "Place names © OpenStreetMap contributors (Nominatim)"
_LOCK = threading.Lock()
_LAST_CALL = [0.0]


def _throttle(min_interval_s: float = 1.05) -> None:
    with _LOCK:
        wait = _LAST_CALL[0] + min_interval_s - time.monotonic()
        if wait > 0:
            time.sleep(wait)
        _LAST_CALL[0] = time.monotonic()


@lru_cache(maxsize=512)
def _reverse_cached(lat5: float, lon5: float, zoom: int) -> dict | None:
    _throttle()
    try:
        r = requests.get(NOMINATIM_REVERSE, params={"lat": lat5, "lon": lon5, "format": "jsonv2", "zoom": zoom,
                                                    "addressdetails": 1},
                         headers={"User-Agent": USER_AGENT, "Accept-Language": "en"}, timeout=8)
        if r.status_code != 200:
            return None
        data = r.json()
    except (requests.RequestException, ValueError):
        return None
    if not isinstance(data, dict) or "error" in data:
        return None
    addr = data.get("address") or {}
    locality = next((addr[k] for k in ("suburb", "neighbourhood", "village", "town", "city_district", "city", "county")
                     if addr.get(k)), None)
    return {"display_name": data.get("display_name"), "locality": locality, "city": addr.get("city") or addr.get("town"),
            "state": addr.get("state"), "country": addr.get("country"), "osm_type": data.get("osm_type"),
            "attribution": ATTRIBUTION}


def reverse_geocode(lat: float, lon: float, zoom: int = 16) -> dict | None:
    """Nearest named place for a WGS84 point, or None if unavailable. Results are cached (~1 m rounding)."""
    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        return None
    return _reverse_cached(round(float(lat), 5), round(float(lon), 5), int(zoom))


__all__ = ["reverse_geocode", "NOMINATIM_REVERSE", "USER_AGENT", "ATTRIBUTION"]
