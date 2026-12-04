"""Place-name search (forward) and lookup (reverse) through OpenStreetMap Nominatim.

Usage policy (https://operations.osmfoundation.org/policies/nominatim/): at most 1 request/s, identifying
User-Agent, no bulk queries, cache results, show attribution. Forward search shares the same 1 request/s
throttle as the original reverse lookup in `terramind/place_names.py`, and results are cached.
A search result is only a place on the map: it says nothing about satellite data being available.
"""
from __future__ import annotations

from functools import lru_cache

import requests
from fastapi import HTTPException

from terramind import place_names

NOMINATIM_SEARCH = "https://nominatim.openstreetmap.org/search"


@lru_cache(maxsize=256)
def _search_cached(q: str, limit: int) -> tuple:
    place_names._throttle()  # same lock and interval as the original reverse geocoder
    r = requests.get(NOMINATIM_SEARCH, params={"q": q, "format": "jsonv2", "limit": limit, "polygon_geojson": 0,
                                               "addressdetails": 0},
                     headers={"User-Agent": place_names.USER_AGENT, "Accept-Language": "en"}, timeout=8)
    if r.status_code != 200:
        raise HTTPException(502, f"Place search is unavailable (Nominatim HTTP {r.status_code}).")
    out = []
    for d in r.json():
        bb = d.get("boundingbox") or []
        bbox = [float(bb[2]), float(bb[0]), float(bb[3]), float(bb[1])] if len(bb) == 4 else None
        out.append({"name": d.get("display_name"), "lat": float(d["lat"]), "lon": float(d["lon"]), "bbox": bbox,
                    "type": d.get("type"), "category": d.get("category")})
    return tuple(out)


def forward_search(q: str, limit: int = 6) -> dict:
    key = " ".join(q.split()).lower()
    try:
        results = list(_search_cached(key, int(limit)))
    except requests.RequestException as exc:
        raise HTTPException(502, f"Place search failed: {exc}") from exc
    return {"query": q, "results": results, "attribution": place_names.ATTRIBUTION,
            "note": "Selecting a place moves the map only. Satellite images must still be searched and analysed."}


def reverse(lat: float, lon: float) -> dict:
    res = place_names.reverse_geocode(lat, lon)
    return {"lat": lat, "lon": lon, "place": res, "attribution": place_names.ATTRIBUTION}
