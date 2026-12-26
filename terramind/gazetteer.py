"""Worldwide location search. An offline gazetteer (GeoNames places with 500+ people, Natural Earth countries) always answers;
OpenStreetMap Nominatim adds forests, rivers, districts and addresses with real outlines when the server can reach it."""
from __future__ import annotations

from functools import lru_cache
import json
import logging
import math
import os
from pathlib import Path
import re
import sqlite3
import time

import requests

from . import __version__
from .geo import bbox_to_polygon

log = logging.getLogger("terramind.gazetteer")
DB = Path(__file__).parent / "data" / "places.sqlite"
NOMINATIM = os.environ.get("GEOPULSE_NOMINATIM_URL", "https://nominatim.openstreetmap.org")
_COORD = re.compile(r"^\s*(-?\d{1,3}(?:\.\d+)?)\s*°?\s*([NSns])?\s*[,;\s]\s*(-?\d{1,3}(?:\.\d+)?)\s*°?\s*([EWew])?\s*$")
_online = {"retry_at": 0.0, "ok": None}


def _db() -> sqlite3.Connection:
    c = sqlite3.connect(f"file:{DB}?mode=ro&immutable=1", uri=True)
    c.row_factory = sqlite3.Row
    return c


def _box(lon: float, lat: float, km: float) -> list[float]:
    dy = km / 110.57
    dx = dy / max(0.05, math.cos(math.radians(lat)))
    return [round(v, 5) for v in (max(-180, lon - dx), max(-89.9, lat - dy), min(180, lon + dx), min(89.9, lat + dy))]


def _out(r: sqlite3.Row, with_geometry: bool = False) -> dict:
    d = {"id": f"gn-{r['id']}", "name": r["name"], "kind": r["kind"], "country": r["country_name"], "country_code": r["country"], "admin": r["admin"],
         "lon": round(r["lon"], 5), "lat": round(r["lat"], 5), "population": r["population"], "bbox": [round(r[k], 5) for k in "wsen"],
         "source": "GeoNames" if r["kind"] != "country" else "Natural Earth"}
    d["label"] = ", ".join(x for x in (r["name"], r["admin"], r["country_name"] if r["kind"] != "country" else None) if x)
    if with_geometry and r["geometry"]:
        d["geometry"] = json.loads(r["geometry"])
    return d


def parse_coordinates(q: str) -> dict | None:
    m = _COORD.match(q)
    if not m:
        return None
    lat, lon = float(m[1]), float(m[3])
    lat, lon = (-abs(lat) if (m[2] or "").upper() == "S" else lat), (-abs(lon) if (m[4] or "").upper() == "W" else lon)
    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        return None
    near = reverse(lat, lon)
    return {"id": f"pt-{lat},{lon}", "name": f"{lat:.5f}, {lon:.5f}", "label": f"{lat:.5f}, {lon:.5f}" + (f" (near {near['label']})" if near else ""),
            "kind": "coordinates", "lat": lat, "lon": lon, "bbox": _box(lon, lat, 2.5), "country": near and near["country"], "country_code": near and near["country_code"],
            "population": None, "source": "coordinates"}


@lru_cache(maxsize=2048)
def _offline(q: str, limit: int) -> tuple:
    words = [w for w in re.split(r"[^\w]+", q, flags=re.UNICODE) if w]
    if not words:
        return ()
    with _db() as c:
        head, _, tail = q.partition(",")
        hw = [w for w in re.split(r"[^\w]+", head) if w] or words
        match = " AND ".join(f'"{w}"' for w in hw[:-1]) + (" AND " if len(hw) > 1 else "") + f'"{hw[-1]}"*'
        rows = c.execute("SELECT p.* FROM places_fts f JOIN places p ON p.id=f.rowid WHERE places_fts MATCH ? ORDER BY p.population DESC LIMIT 400", (match,)).fetchall()
        if not rows and "," not in q and len(words) > 1:  # "Pune India": last word may be the country
            rows = c.execute("SELECT p.* FROM places_fts f JOIN places p ON p.id=f.rowid WHERE places_fts MATCH ? ORDER BY p.population DESC LIMIT 400",
                             (" AND ".join(f'"{w}"' for w in words[:-1]),)).fetchall()
            head, tail = " ".join(words[:-1]), words[-1]
    tail, head = tail.strip().lower(), head.strip().lower()

    def score(r):
        name = r["name"].lower()
        s = 6 * (name == head) + 2 * name.startswith(head) + math.log10(max(r["population"] or 0, 1) + 1)
        s += 3 * (r["kind"] == "country" and name == head)
        if tail:
            s += 8 if any(tail in (x or "").lower() for x in (r["country_name"], r["admin"])) or tail == (r["country"] or "").lower() else -4
        return -s

    return tuple(json.dumps(_out(r)) for r in sorted(rows, key=score)[:limit])


def _nominatim(q: str, limit: int) -> list[dict]:
    if os.environ.get("GEOPULSE_ONLINE_GEOCODER", "1") == "0" or time.time() < _online["retry_at"]:
        return []
    from .place_names import _throttle

    _throttle()
    try:
        r = requests.get(f"{NOMINATIM}/search", params={"q": q, "format": "jsonv2", "limit": limit, "polygon_geojson": 1, "polygon_threshold": 0.002},
                         headers={"User-Agent": f"GeoPulse/{__version__}", "Accept-Language": "en"}, timeout=6)
        r.raise_for_status()
        rows = r.json()
        _online.update(ok=True)
    except Exception as exc:  # offline results still answer the search; try the online service again in 10 minutes
        _online.update(ok=False, retry_at=time.time() + 600)
        log.info("Online place search is not reachable: %s", type(exc).__name__)
        return []
    out = []
    for x in rows:
        s, n, w, e = (float(v) for v in x["boundingbox"])
        lon, lat = float(x["lon"]), float(x["lat"])
        g = x.get("geojson") or {}
        out.append({"id": f"osm-{x.get('osm_type')}-{x.get('osm_id')}", "name": x.get("name") or x["display_name"].split(",")[0], "label": x["display_name"],
                    "kind": x.get("type") or x.get("category"), "lat": lat, "lon": lon, "bbox": [w, s, e, n] if (e - w) > 0.005 or (n - s) > 0.005 else _box(lon, lat, 1.5),
                    "country": None, "country_code": None, "population": None, "source": "© OpenStreetMap contributors",
                    **({"geometry": g} if g.get("type") in ("Polygon", "MultiPolygon") else {})})
    return out


def search(q: str, limit: int = 10, online: bool = True) -> dict:
    q = " ".join(q.split())[:200]
    pt = parse_coordinates(q)
    if pt:
        return {"query": q, "items": [pt], "online": None}
    items = [json.loads(s) for s in _offline(q, limit)] if q else []
    exact = any(i["name"].lower() == q.partition(",")[0].strip().lower() for i in items)
    extra = _nominatim(q, 5) if online and len(q) >= 3 and not (exact and items and items[0]["kind"] != "town") else []
    for x in extra:
        if not any(abs(x["lat"] - i["lat"]) < 0.02 and abs(x["lon"] - i["lon"]) < 0.02 and x["name"].lower() == i["name"].lower() for i in items):
            items.append(x)
    return {"query": q, "items": items[:limit + len(extra)], "online": _online["ok"]}


def get(place_id: str) -> dict | None:
    if not re.fullmatch(r"gn-\d+", place_id):
        return None
    with _db() as c:
        r = c.execute("SELECT * FROM places WHERE id=?", (int(place_id[3:]),)).fetchone()
    if not r:
        return None
    d = _out(r, with_geometry=True)
    d.setdefault("geometry", bbox_to_polygon(*d["bbox"]))
    return d


@lru_cache(maxsize=4096)
def reverse(lat: float, lon: float, max_km: float = 150.0) -> dict | None:
    """Nearest known place; larger places win when several are about equally near."""
    with _db() as c:
        for km in (15, 50, max_km):
            w, s, e, n = _box(lon, lat, km)
            rows = c.execute("SELECT * FROM places WHERE lat BETWEEN ? AND ? AND lon BETWEEN ? AND ? AND kind!='country'", (s, n, w, e)).fetchall()
            if rows:
                def dist(r):
                    return math.hypot((r["lon"] - lon) * 111.32 * math.cos(math.radians(lat)), (r["lat"] - lat) * 110.57)
                best = min(rows, key=lambda r: dist(r) - 1.5 * math.log10(max(r["population"] or 1, 1)))
                return _out(best) | {"distance_km": round(dist(best), 1)}
    return None


def find_in_text(text: str) -> dict | None:
    """The best known place named in a question ("What changed near Navi Mumbai in 2024?")."""
    words = re.findall(r"[^\W\d_][\w'’\-]*", text)
    best = None
    with _db() as c:
        for n in (4, 3, 2, 1):
            for i in range(len(words) - n + 1):
                seg = words[i:i + n]
                if not all(w[0].isupper() for w in seg) or (n == 1 and i == 0 and len(words) > 1 and seg[0].lower() in _QUESTION_WORDS) or (n == 1 and seg[0].lower() in _QUESTION_WORDS):
                    continue
                name = " ".join(seg)
                r = c.execute("SELECT p.* FROM places_fts f JOIN places p ON p.id=f.rowid WHERE places_fts MATCH ? AND p.name=? COLLATE NOCASE ORDER BY p.kind='country' DESC, p.population DESC LIMIT 1",
                              (" AND ".join(f'"{w}"' for w in seg), name)).fetchone()
                if r and (best is None or (r["population"] or 0) > (best["population"] or 0)):
                    best = r
            if best is not None:
                return _out(best)
    return None


_QUESTION_WORDS = set("""what where when which why how who did do does is are was were show tell list find explain describe compare summarise summarize any has have
had can could the a an in on at near between since after before during from to of and or for with has new construction change changes event events
january february march april may june july august september october november december""".split())
