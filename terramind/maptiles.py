"""Change events as map tiles (Mapbox Vector Tile format), so that a map of the world stays quick with any number of events.

Zoomed out, events in one small square of the map become one point with their number. Zoomed in, real outlines are sent."""
from __future__ import annotations

from collections import OrderedDict
import json
import threading

import mapbox_vector_tile as mvt
import shapely

from . import db, event_store
from .intelligence import where_sql

KINDS = ("building", "vegetation", "water", "radar")
OUTLINES_FROM, CELLS, MAX_OUTLINES = 13, 12, 1500     # 12 groups per tile side, about 43 screen pixels each
_cache: OrderedDict[tuple, bytes] = OrderedDict()
_lock = threading.Lock()


def version(conn) -> str:
    r = conn.execute("SELECT value FROM tm_meta WHERE key='events_version'").fetchone()
    return r[0] if r else "0"


def current_version() -> str:
    """Changes with the events and with the project, so a browser never shows tiles of another project."""
    with event_store._connect() as c:
        return f"{event_store.PROJECT.get() or 'shared'}-{version(c)}"


def tile_bounds(z: int, x: int, y: int) -> tuple[float, float, float, float]:
    import math

    n = 2 ** z
    lat = lambda t: math.degrees(math.atan(math.sinh(math.pi * (1 - 2 * t / n))))
    return x / n * 360 - 180, lat(y + 1), (x + 1) / n * 360 - 180, lat(y)


def tile(z: int, x: int, y: int, **flt) -> bytes:
    if not (0 <= z <= 22 and 0 <= x < 2 ** z and 0 <= y < 2 ** z):
        raise ValueError("no such tile")
    with event_store._connect() as c:
        key = (str(event_store.db_path()), version(c), z, x, y, json.dumps(flt, sort_keys=True))
        with _lock:
            if key in _cache:
                _cache.move_to_end(key)
                return _cache[key]
        data = _outlines(c, z, x, y, flt) if z >= OUTLINES_FROM else _points(c, z, x, y, flt)
    with _lock:
        _cache[key] = data
        while len(_cache) > 2000:
            _cache.popitem(last=False)
    return data


def _points(c, z: int, x: int, y: int, flt: dict) -> bytes:
    n, sql, args = 2 ** z, *where_sql(**flt)
    g = n * CELLS
    # SQLite takes the other columns from the row of MAX(), the event with the highest priority. A group is named after a kind only if that kind is most of it.
    counts = ", ".join(f"COUNT(*) FILTER (WHERE i.family='{f}') {f}" for f in KINDS)
    if db.postgres():
        top, cell = ", ".join(f"(array_agg(i.{k} ORDER BY i.priority DESC, i.id))[1] {k}" for k in ("event_id", "family", "category", "area", "level")), "floor({}*?)"
    else:
        top, cell = "i.event_id, i.family, i.category, i.area, i.level", "CAST({}*? AS INTEGER)"
    kind = lambda r: next((f for f in KINDS if r[f] > 0.6 * r["n"]), "mixed") if r["n"] > 1 else r["family"]
    rows = c.execute(f"SELECT COUNT(*) n, MAX(i.priority) priority, AVG(i.mx) mx, AVG(i.my) my, {top}, {counts} FROM gp_event_index i "
                     f"WHERE {sql} AND i.mx>=? AND i.mx<? AND i.my>=? AND i.my<? GROUP BY {cell.format('i.mx')}, {cell.format('i.my')}", (*args, x / n, (x + 1) / n, y / n, (y + 1) / n, g, g)).fetchall()
    feats = [{"geometry": shapely.Point((r["mx"] * n - x) * 4096, (r["my"] * n - y) * 4096), "properties": {"n": r["n"], "priority": round(r["priority"]), "family": kind(r), "category": r["category"]} | ({"id": r["event_id"], "area": round(r["area"], 2), "level": r["level"] or 0} if r["n"] == 1 else {})} for r in rows]
    return mvt.encode([{"name": "events", "features": feats}], default_options={"y_coord_down": True})


def _outlines(c, z: int, x: int, y: int, flt: dict) -> bytes:
    import numpy as np

    n, box = 2 ** z, tile_bounds(z, x, y)
    pad = (box[2] - box[0]) / 32
    sql, args = where_sql(**{**flt, "bbox": (box[0] - pad, box[1] - pad, box[2] + pad, box[3] + pad)})
    rows = c.execute(f"SELECT i.event_id, i.priority, i.family, i.category, i.area, i.level, i.mx, i.my, t.geometry_geojson FROM gp_event_index i JOIN tm_events t ON t.rowid=i.id WHERE {sql} ORDER BY i.priority DESC, i.id LIMIT ?", (*args, MAX_OUTLINES)).fetchall()
    if not rows:
        return mvt.encode([{"name": "events", "features": []}])

    def px(xy):
        s = np.sin(np.radians(xy[:, 1]))
        return np.column_stack((((xy[:, 0] + 180) / 360 * n - x) * 4096, ((0.5 - np.log((1 + s) / (1 - s)) / (4 * np.pi)) * n - y) * 4096))
    g = shapely.make_valid(shapely.simplify(shapely.transform(shapely.from_geojson([r["geometry_geojson"] for r in rows]), px), 6.0))
    g = shapely.intersection(g, shapely.box(-128, -128, 4224, 4224))
    shapes, points = [], []
    for r, s in zip(rows, g):
        p = {"id": r["event_id"], "n": 1, "priority": round(r["priority"]), "family": r["family"], "category": r["category"], "area": round(r["area"], 2), "level": r["level"] or 0}
        polys = [q for q in getattr(s, "geoms", [s]) if q.geom_type in ("Polygon", "MultiPolygon") and not q.is_empty]
        if polys:
            shapes.append({"geometry": shapely.union_all(polys), "properties": p})
        cx, cy = (r["mx"] * n - x) * 4096, (r["my"] * n - y) * 4096
        if 0 <= cx < 4096 and 0 <= cy < 4096:
            points.append({"geometry": shapely.Point(cx, cy), "properties": p})
    return mvt.encode([{"name": "outlines", "features": shapes}, {"name": "events", "features": points}], default_options={"y_coord_down": True})
