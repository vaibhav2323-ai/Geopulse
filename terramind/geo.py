"""ROI geometry helpers: validation, area, CRS selection and transformations."""
from __future__ import annotations

import json
import threading
from collections import OrderedDict
from functools import lru_cache
from typing import Any

from pyproj import CRS as ProjCRS, Transformer
from shapely.geometry import mapping, shape
from shapely.ops import transform as shp_transform, unary_union


class ROIError(ValueError):
    """Raised for invalid or unsupported ROI geometries."""


def bbox_to_polygon(west: float, south: float, east: float, north: float) -> dict:
    if not (-180 <= west < east <= 180 and -90 <= south < north <= 90):
        raise ROIError("Bounding box must satisfy west < east and south < north in WGS84 degrees.")
    return {
        "type": "Polygon",
        "coordinates": [[[west, south], [east, south], [east, north], [west, north], [west, south]]],
    }


def utm_epsg(lon: float, lat: float) -> int:
    """Local UTM EPSG code; equal-area global CRS near the poles."""
    if lat >= 84 or lat <= -80:
        return 6933
    zone = min(60, max(1, int((lon + 180) / 6) + 1))
    return (32600 if lat >= 0 else 32700) + zone


def normalize_geometry(obj: Any) -> dict:
    """Accept a GeoJSON Geometry/Feature/FeatureCollection (dict or JSON string) and return
    one valid Polygon/MultiPolygon geometry in WGS84."""
    if isinstance(obj, (str, bytes)):
        try:
            obj = json.loads(obj)
        except ValueError as exc:
            raise ROIError("The ROI file is not valid JSON/GeoJSON.") from exc
    if not isinstance(obj, dict):
        raise ROIError("GeoJSON must be an object.")
    gtype = obj.get("type")
    if gtype == "FeatureCollection":
        geoms = [f.get("geometry") for f in obj.get("features", []) if f.get("geometry")]
        if not geoms:
            raise ROIError("The FeatureCollection contains no geometries.")
        geom = unary_union([shape(g) for g in geoms])
    elif gtype == "Feature":
        if not obj.get("geometry"):
            raise ROIError("The Feature has no geometry.")
        geom = shape(obj["geometry"])
    else:
        try:
            geom = shape(obj)
        except Exception as exc:  # shapely raises several types
            raise ROIError(f"Unsupported GeoJSON geometry: {exc}") from exc
    if geom.geom_type not in {"Polygon", "MultiPolygon"}:
        raise ROIError(f"ROI must be a Polygon or MultiPolygon, got {geom.geom_type}.")
    if not geom.is_valid:
        geom = geom.buffer(0)
    if geom.is_empty:
        raise ROIError("ROI geometry is empty.")
    minx, miny, maxx, maxy = geom.bounds
    if minx < -180 or maxx > 180 or miny < -90 or maxy > 90:
        raise ROIError("ROI coordinates must be WGS84 longitude/latitude degrees.")
    return _to_plain(mapping(geom))


def _to_plain(geojson: dict) -> dict:
    """Convert shapely mapping tuples into JSON-serialisable lists."""
    return json.loads(json.dumps(geojson))


def roi_bounds(geometry: dict) -> tuple[float, float, float, float]:
    return shape(geometry).bounds


def roi_centroid(geometry: dict) -> tuple[float, float]:
    c = shape(geometry).centroid
    return c.x, c.y


@lru_cache(maxsize=64)
def _transformers(epsg: int) -> tuple[Transformer, Transformer]:
    # Creating a pyproj Transformer costs milliseconds (much more on some Windows installs); association calls
    # projector() thousands of times, so transformers are cached per UTM zone.
    return Transformer.from_crs(4326, epsg, always_xy=True), Transformer.from_crs(epsg, 4326, always_xy=True)


def projector(geometry: dict) -> tuple[Transformer, Transformer, int]:
    lon, lat = roi_centroid(geometry)
    epsg = utm_epsg(lon, lat)
    fwd, inv = _transformers(epsg)
    return fwd, inv, epsg


def quick_bounds(geometry: dict) -> tuple[float, float, float, float]:
    """Bounding box of a Polygon/MultiPolygon straight from its outer rings (no geometry object is built)."""
    kind = geometry.get("type")
    if kind == "Polygon":
        rings = [geometry["coordinates"][0]]
    elif kind == "MultiPolygon":
        rings = [p[0] for p in geometry["coordinates"]]
    else:
        return shape(geometry).bounds
    xs = [c[0] for r in rings for c in r]
    ys = [c[1] for r in rings for c in r]
    return min(xs), min(ys), max(xs), max(ys)


def bounds_overlap(a: dict, b: dict, margin_m: float = 0.0) -> bool:
    """Cheap WGS84 bounding-box test, expanded by `margin_m` (approximate degrees, generous)."""
    aw, as_, ae, an = quick_bounds(a)
    bw, bs, be, bn = quick_bounds(b)
    m = margin_m / 100_000.0  # >= metres-per-degree at these latitudes, so never too strict
    return not (ae + m < bw or be + m < aw or an + m < bs or bn + m < as_)


def area_km2(geometry: dict) -> float:
    fwd, _, _ = projector(geometry)
    return shp_transform(fwd.transform, shape(geometry)).area / 1e6


def area_ha(geometry: dict) -> float:
    return area_km2(geometry) * 100.0


def coverage_pct(roi_geometry: dict, footprint: dict | None) -> float | None:
    """Percentage of the ROI covered by a scene footprint (both WGS84)."""
    if not footprint:
        return None
    try:
        roi = shape(roi_geometry)
        fp = shape(footprint)
        if not fp.is_valid:
            fp = fp.buffer(0)
        if roi.area == 0:
            return None
        return round(100.0 * roi.intersection(fp).area / roi.area, 2)
    except Exception:
        return None


def to_wgs84_geojson(geom, src_epsg: int | str) -> dict:
    """Project a shapely geometry from `src_epsg` to WGS84 GeoJSON."""
    src = ProjCRS.from_user_input(src_epsg)
    t = Transformer.from_crs(src, 4326, always_xy=True)
    return _to_plain(mapping(make_valid_geom(shp_transform(t.transform, geom))))


def make_valid_geom(geom):
    """Return a valid polygonal geometry.

    Polygons vectorised from 8-connected rasters can touch themselves at a vertex, and reprojection
    WGS84 <-> UTM can turn such rings into self-intersections. GEOS then raises TopologyException
    ("found non-noded intersection") in union/intersection. Found in a live dashboard run, 4 Dec 2026.
    """
    if geom.is_empty or geom.is_valid:
        return geom
    try:
        from shapely import make_valid

        fixed = make_valid(geom)
    except Exception:  # noqa: BLE001 - older shapely
        fixed = geom.buffer(0)
    if fixed.geom_type == "GeometryCollection":  # keep only areal parts
        from shapely.geometry import MultiPolygon, Polygon

        parts = [g for g in getattr(fixed, "geoms", []) if isinstance(g, (Polygon, MultiPolygon))]
        fixed = unary_union(parts) if parts else fixed.buffer(0)
    return fixed


def _project_valid(fwd, geom):
    return make_valid_geom(shp_transform(fwd.transform, geom))


def _safe(op, a, b, grid_size: float = 0.01):
    """Run a binary GEOS operation; on TopologyException retry on a snapped precision grid
    (default 1 cm for projected metres; pass 1e-7 for WGS84 degrees)."""
    try:
        return op(a, b)
    except Exception:  # noqa: BLE001 - shapely.errors.GEOSException / TopologyException
        from shapely import set_precision

        return op(make_valid_geom(set_precision(a, grid_size)), make_valid_geom(set_precision(b, grid_size)))


def geometry_iou(a: dict, b: dict) -> float:
    """Intersection-over-union of two WGS84 geometries computed in local UTM metres."""
    if not bounds_overlap(a, b):
        return 0.0
    return pair_metrics(a, b)[0]


def overlap_fraction_of_smaller(a: dict, b: dict) -> float:
    return pair_metrics(a, b)[1]


_CACHE_LOCK = threading.Lock()
_VALID: OrderedDict[tuple[int, int], tuple[dict, Any]] = OrderedDict()   # (id(geometry), epsg or 0) -> (geometry, shapely)


def _cached_geom(g: dict, epsg: int = 0):
    """Valid shapely geometry of an outline, in WGS84 (epsg 0) or UTM. Outlines are replaced, never edited in place, and the
    cache keeps a reference to the dict, so its id cannot be reused while the entry lives."""
    key = (id(g), epsg)
    with _CACHE_LOCK:
        hit = _VALID.get(key)
        if hit is not None:
            _VALID.move_to_end(key)
            return hit[1]
    out = make_valid_geom(shape(g)) if not epsg else _project_valid(_transformers(epsg)[0], _cached_geom(g))
    with _CACHE_LOCK:
        _VALID[key] = (g, out)
        while len(_VALID) > 1024:
            _VALID.popitem(last=False)
    return out


def _pair(a: dict, b: dict):
    ga, gb = _cached_geom(a), _cached_geom(b)
    x0, y0, x1, y1 = (f(p, q) for f, p, q in zip((min, min, max, max), ga.bounds, gb.bounds))
    epsg = utm_epsg((x0 + x1) / 2, (y0 + y1) / 2)
    return _cached_geom(a, epsg), _cached_geom(b, epsg)


def pair_metrics(a: dict, b: dict) -> tuple[float, float, float]:
    """(IoU, overlap fraction of the smaller, edge distance in m) of two WGS84 geometries, projected once."""
    pa, pb = _pair(a, b)
    inter = float(_safe(lambda x, y: x.intersection(y).area, pa, pb)) if pa.intersects(pb) else 0.0
    if inter <= 0:
        return 0.0, 0.0, float(_safe(lambda x, y: x.distance(y), pa, pb))
    smaller = min(pa.area, pb.area)
    return inter / (pa.area + pb.area - inter), inter / smaller if smaller > 0 else 0.0, 0.0


def shape_similarity(a: dict, b: dict) -> float:
    """Overlap (IoU) of two outlines after moving one onto the centre of the other: 1 is the same shape and size."""
    from shapely.affinity import translate

    pa, pb = _pair(a, b)
    if pa.is_empty or pb.is_empty:
        return 0.0
    pb = translate(pb, pa.centroid.x - pb.centroid.x, pa.centroid.y - pb.centroid.y)
    inter = float(_safe(lambda x, y: x.intersection(y).area, pa, pb))
    union = pa.area + pb.area - inter
    return inter / union if union > 0 else 0.0


def centroid_distance_m(a: dict, b: dict) -> float:
    ga, gb = make_valid_geom(shape(a)), make_valid_geom(shape(b))
    env = ga.envelope.union(gb.envelope).envelope
    fwd, _, _ = projector(_to_plain(mapping(env)))
    pa = shp_transform(fwd.transform, ga.centroid)
    pb = shp_transform(fwd.transform, gb.centroid)
    return float(pa.distance(pb))


def union_geometries(geoms: list[dict], simplify_m: float = 0.0) -> dict:
    parts = [_cached_geom(g) for g in geoms]
    try:
        merged = unary_union(parts)
    except Exception:  # noqa: BLE001
        from shapely import set_precision

        merged = unary_union([make_valid_geom(set_precision(g, 1e-7)) for g in parts])
    merged = make_valid_geom(merged)
    if simplify_m > 0:
        merged = make_valid_geom(merged.simplify(simplify_m / 111_320.0, preserve_topology=True))
    return _to_plain(mapping(merged))


def geometry_distance_m(a: dict, b: dict) -> float:
    """Minimum distance in metres between two WGS84 geometries (0 if they touch/overlap)."""
    pa, pb = _pair(a, b)
    return float(_safe(lambda x, y: x.distance(y), pa, pb))
