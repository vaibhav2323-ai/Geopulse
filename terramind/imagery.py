"""Real satellite pictures for the map: before and after an event, or any place near a chosen date.

Every picture is read from the public scene itself (a small window of it), drawn with one fixed brightness scale so that two
dates can be compared by eye, and kept on disk because a scene never changes. Nothing is interpolated between dates."""
from __future__ import annotations

import hashlib
import json
import math
import threading
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import numpy as np

from . import event_store

MIN_SIDE_M, MAX_SIDE_M = 1_200.0, 60_000.0
# A picture never has fewer pixels than the satellite took (10 m each), up to 24 km. Small frames are enlarged once, here, by a whole number of times and with a good filter.
# Before, a place of 1.2 km became a file of 240 pixels, which the browser and the report then stretched a second time.
NATIVE_M, MIN_PX, MAX_PX, THUMB_PX = 10.0, 960, 2400, 480
JPEG = {"quality": 93, "subsampling": 0, "optimize": True}      # full colour resolution: thin roofs and roads keep their colour
SEARCH_DAYS = 45
RADAR_DB = (-20.0, 2.0)
MB = 1024 * 1024
KEEP_MB = 2_000
_locks: dict[str, threading.Lock] = {}
_guard = threading.Lock()
_reads = threading.BoundedSemaphore(3)      # pictures being read at one time, so that they cannot starve the analyses


class NoPicture(ValueError):
    """There is no usable picture; the text says why and is shown to the user."""


def _dir() -> Path:
    d = event_store.DB_PATH.parent / "pictures"   # satellite pictures are public data and shared by all projects
    d.mkdir(parents=True, exist_ok=True)
    return d


def _merc(lon: float, lat: float) -> tuple[float, float]:
    r = 6378137.0
    return math.radians(lon) * r, math.log(math.tan(math.pi / 4 + math.radians(max(-85.0, min(85.0, lat))) / 2)) * r


def _lonlat(x: float, y: float) -> tuple[float, float]:
    r = 6378137.0
    return math.degrees(x / r), math.degrees(2 * math.atan(math.exp(y / r)) - math.pi / 2)


def frame(bbox, pad: float = 1.0) -> dict[str, Any]:
    """Square picture frame in the projection of the web map around a west, south, east, north box."""
    w, s, e, n = bbox
    x0, y0 = _merc(w, s)
    x1, y1 = _merc(e, n)
    k = math.cos(math.radians((s + n) / 2))     # metres on the ground per map metre
    side = max(x1 - x0, y1 - y0) * pad * k
    if side > MAX_SIDE_M * 1.02:
        raise NoPicture(f"This view is {side / 1000:,.0f} km wide. Zoom in to at most {MAX_SIDE_M / 1000:.0f} km to see a satellite picture.")
    side = max(side, MIN_SIDE_M)
    cx, cy, h = (x0 + x1) / 2, (y0 + y1) / 2, side / k / 2
    box = [round(v, 1) for v in (cx - h, cy - h, cx + h, cy + h)]
    (w, s), (e, n) = _lonlat(box[0], box[1]), _lonlat(box[2], box[3])
    return {"box": box, "px": _pixels(side), "side_km": round(side / 1000, 2), "native_m": NATIVE_M, "native_px": round(side / NATIVE_M), "bbox": [round(v, 6) for v in (w, s, e, n)],
            "coordinates": [[w, n], [e, n], [e, s], [w, s]]}


def _pixels(side_m: float) -> int:
    native = side_m / NATIVE_M
    return round(min(MAX_PX, native * max(1, math.ceil(MIN_PX / native))))


def small(fr: dict[str, Any]) -> dict[str, Any]:
    """The same frame for a small picture in a list."""
    return fr | {"px": min(THUMB_PX, fr["px"])}


def _grid(fr: dict[str, Any]):
    from affine import Affine
    from rasterio.crs import CRS

    from .raster_analysis import Grid

    x0, y0, x1, _ = fr["box"]
    n = fr["px"]
    r = (x1 - x0) / n
    return Grid(CRS.from_epsg(3857), Affine(r, 0, x0, 0, -r, y0 + r * n), n, n, r * r)


def _polygon(fr: dict[str, Any]) -> dict[str, Any]:
    return {"type": "Polygon", "coordinates": [[*fr["coordinates"], fr["coordinates"][0]]]}


# ------------------------------------------------------------------------------------------------------------ scenes

def optical_item(item_id: str):
    """The stored description of one Sentinel-2 scene of the AWS archive."""
    import pystac

    from .aws_service import PREFIX, AwsCatalog

    p = item_id.split("_")
    if len(p) != 5 or p[4] != "L2A" or not p[2].isdigit() or len(p[1]) < 4:
        raise NoPicture("Pictures are available for Sentinel-2 and Sentinel-1 scenes of the AWS archive. This event was found in another source.")
    zone, band, square = p[1][:-3], p[1][-3], p[1][-2:]
    raw = AwsCatalog()._item(f"{PREFIX}/{int(zone)}/{band}/{square}/{p[2][:4]}/{int(p[2][4:6])}/{item_id}")
    if raw is None or "red" not in raw["assets"]:
        raise NoPicture("The archive no longer offers this scene.")
    return pystac.Item.from_dict(raw, preserve_dict=False)


def radar_scene(item_id: str):
    from .sar_service import SarScene

    p = item_id.split("_")
    if len(p) < 9 or not item_id.startswith("S1"):
        raise NoPicture("This is not a Sentinel-1 scene.")
    d = p[4]
    return SarScene(item_id, f"GRD/{d[:4]}/{int(d[4:6])}/{int(d[6:8])}/IW/DV/{item_id}", f"{d[:4]}-{d[4:6]}-{d[6:8]}", d[9:15], p[0], 0, "", 100.0)


# ------------------------------------------------------------------------------------------------------------ drawing

def _optical(item_ids: list[str], grid) -> np.ndarray:
    from rasterio.enums import Resampling

    from .raster_analysis import read_band

    out = np.zeros((grid.height, grid.width, 4), np.uint8)
    ground = grid.resolution_m * math.cos(math.radians(grid.wgs84_bounds()[1]))
    how = Resampling.average if ground > 1.3 * NATIVE_M else Resampling.cubic       # a view wider than the file has pixels shows the mean of the ground, not every second point
    for item_id in item_ids:
        item = optical_item(item_id)
        if "visual" in item.assets:      # true colour of the provider: the same brightness scale for every date
            href = item.assets["visual"].href
            import rasterio
            from rasterio.vrt import WarpedVRT

            with rasterio.Env(GDAL_DISABLE_READDIR_ON_OPEN="EMPTY_DIR", GDAL_HTTP_MAX_RETRY="4", GDAL_HTTP_RETRY_DELAY="2"):
                with rasterio.open(href) as src, WarpedVRT(src, crs=grid.crs, transform=grid.transform, width=grid.width, height=grid.height, resampling=how, src_nodata=0, nodata=0) as vrt:
                    rgb = np.moveaxis(vrt.read([1, 2, 3]), 0, -1)
        else:
            rgb = np.dstack([np.clip(np.nan_to_num(read_band(item.assets[b].href, grid)) / 3000 * 255, 0, 255).astype(np.uint8) for b in ("red", "green", "blue")])
        fill = (out[..., 3] == 0) & (rgb.max(axis=2) > 0)
        out[fill, :3], out[fill, 3] = rgb[fill], 255
    return out


def _radar(item_ids: list[str], grid) -> np.ndarray:
    from .sar_service import NotCovered, dem_on_grid, read_sigma0, to_db

    out = np.zeros((grid.height, grid.width, 4), np.uint8)
    dem = dem_on_grid(grid)
    for item_id in item_ids:
        try:
            a = read_sigma0(radar_scene(item_id), "vv", grid, dem=dem)
        except NotCovered:
            continue
        ok = np.isfinite(a) & (out[..., 3] == 0)
        g = (np.clip((to_db(np.where(ok, a, 1.0)) - RADAR_DB[0]) / (RADAR_DB[1] - RADAR_DB[0]), 0, 1) * 255).astype(np.uint8)
        out[ok, :3], out[ok, 3] = g[ok][:, None], 255
    return out


def _forget_old() -> None:
    files = sorted(_dir().glob("*.jpg"), key=lambda p: p.stat().st_mtime, reverse=True)
    total = 0
    for f in files:
        total += f.stat().st_size
        if total > KEEP_MB * MB:
            f.unlink(missing_ok=True)


def draw(item_ids: list[str], fr: dict[str, Any], sensor: str) -> Path:
    """Path of the finished picture. The first request reads the scene, later ones use the stored file."""
    if not item_ids or len(item_ids) > 6:
        raise NoPicture("No scene was named.")
    key = hashlib.sha256(json.dumps([sensor, sorted(item_ids), fr["box"], fr["px"]]).encode()).hexdigest()[:32]
    path = _dir() / f"{key}.jpg"
    with _guard:
        lock = _locks.setdefault(key, threading.Lock())
    try:
        with lock:
            if path.exists():
                path.touch()
                return path
            with _reads:
                rgba = (_optical if sensor == "optical" else _radar)(item_ids, _grid(fr))
            if (rgba[..., 3] > 0).mean() < 0.05:
                raise NoPicture("This scene has no pixels here.")
            from PIL import Image

            rgb = np.where(rgba[..., 3:] > 0, rgba[..., :3], 232).astype(np.uint8)
            tmp = path.with_suffix(f".{threading.get_ident()}.tmp")
            Image.fromarray(rgb).save(tmp, "JPEG", **JPEG)
            tmp.replace(path)
            _forget_old()
            return path
    finally:
        with _guard:
            _locks.pop(key, None)


# ------------------------------------------------------------------------------------------------------------ choices

def _obs(ev: dict[str, Any]) -> list[dict[str, Any]]:
    """The images an event was compared on, oldest first, one per date and sensor."""
    seen: dict[tuple[str, str], dict[str, Any]] = {}
    for d in ev.get("detection_records") or []:
        for role in ("before", "after"):
            o = d[role]
            sensor = "radar" if "sentinel-1" in str(o.get("collection")) else "optical"
            k = seen.setdefault((sensor, o["date"][:10]), {"sensor": sensor, "date": o["date"][:10], "items": [], "platform": o.get("platform"), "cloud_pct": o.get("cloud_cover_pct")})
            if o["item_id"] not in k["items"]:
                k["items"].append(o["item_id"])
    return [seen[k] for k in sorted(seen, key=lambda k: k[1])]


def for_event(event_id: str, sensor: str | None = None) -> dict[str, Any]:
    """Picture frame of an event and the images it can be shown on. `sensor` asks for the other instrument."""
    ev = event_store.get_change_event(event_id)
    if ev is None:
        raise KeyError(event_id)
    fr = frame(ev["bbox"], pad=1.9)
    own = _obs(ev)
    has = sorted({o["sensor"] for o in own})
    sensor = sensor or (has[0] if len(has) == 1 else "optical")
    images, note = [o for o in own if o["sensor"] == sensor], None
    if not images and own:
        first, last = own[0]["date"], own[-1]["date"]
        if sensor == "optical":
            images = [p for p in (_try_near(fr, d) for d in dict.fromkeys((first, last))) if p]
            note = "This event was found by radar. These are the clearest optical images near the same two dates; they were not used to detect it." if images else "No clear optical image was found near these dates."
        else:
            images = _radar_of_area(ev, first, last)
            note = "This event was found in optical images. These radar images were read for the same area near the same dates." if images else "No radar image was read for this area. Run an analysis with the radar detector to add one."
    return {"event_id": event_id, "sensor": sensor, "sensors": ["optical", "radar"], "frame": fr, "geometry": ev["geometry"], "images": images, "note": note}


def _radar_of_area(ev: dict[str, Any], first: str, last: str) -> list[dict[str, Any]]:
    with event_store._connect() as c:
        ids = [r[0] for r in c.execute("SELECT event_id FROM gp_event_index WHERE roi_id=? AND family='radar' ORDER BY priority DESC LIMIT 30", (ev["roi_id"],))]
    pool: dict[str, dict[str, Any]] = {}
    for i in ids:
        for o in _obs(event_store.get_change_event(i) or {}):
            if o["sensor"] == "radar":
                pool.setdefault(o["date"], o)
    out = []
    for want in (first, last):
        near = min(pool.values(), key=lambda o: abs(date.fromisoformat(o["date"]) - date.fromisoformat(want)), default=None)
        if near and abs((date.fromisoformat(near["date"]) - date.fromisoformat(want)).days) <= 200 and near not in out:
            out.append(near)
    return out if len(out) == 2 else []


def _try_near(fr: dict[str, Any], day: str) -> dict[str, Any] | None:
    try:
        return near(fr, day)
    except NoPicture:
        return None


def near(fr: dict[str, Any], day: str, days: int = SEARCH_DAYS, catalog: Any = None) -> dict[str, Any]:
    """The clearest Sentinel-2 image of this frame near a date, checked with the cloud layer inside the frame."""
    from .aws_service import AwsCatalog
    from .raster_analysis import clear_mask
    from .sensors import get_profile

    want, today = date.fromisoformat(day), date.today()
    lo, hi = max(date(2017, 1, 1), want - timedelta(days=days)), min(today, want + timedelta(days=days))
    if lo >= hi:
        raise NoPicture("Sentinel-2 pictures are available from January 2017 until today.")
    memo = _dir() / f"near_{hashlib.sha256(json.dumps([fr['box'], day, days, str(hi)]).encode()).hexdigest()[:24]}.json"
    if memo.exists():
        return json.loads(memo.read_text(encoding="utf-8"))
    items = list((catalog or AwsCatalog()).search(intersects=_polygon(fr), datetime=f"{lo}/{hi}", query={"eo:cloud_cover": {"lte": 70}}).items())
    groups: dict[str, list[Any]] = {}
    for it in items:
        groups.setdefault(it.datetime.date().isoformat(), []).append(it)
    if not groups:
        raise NoPicture(f"No Sentinel-2 image with less than 70 % cloud was found between {lo} and {hi}.")
    cost = lambda d: min(float(i.properties.get("eo:cloud_cover") or 0) for i in groups[d]) + 0.4 * abs((date.fromisoformat(d) - want).days)
    profile, best = get_profile("sentinel-2-l2a-aws"), None
    small = _grid({**fr, "px": 120})
    for d in sorted(groups, key=cost)[:4]:
        its = sorted(groups[d], key=lambda i: i.id)[:6]
        clear = np.zeros((120, 120), bool)
        for i in its:
            clear |= clear_mask(i, small, profile)[0]
        share = float(clear.mean())
        gap = abs((date.fromisoformat(d) - want).days)
        if best is None or share - 0.004 * gap > best["clear_share"] - 0.004 * best["days_from_request"]:
            best = {"sensor": "optical", "date": d, "items": [i.id for i in its], "platform": its[0].properties.get("platform"), "cloud_pct": round(100 * (1 - share), 1), "clear_share": round(share, 3), "days_from_request": gap}
        if share > 0.97:
            break
    if best["clear_share"] < 0.3:
        raise NoPicture(f"Every image between {lo} and {hi} is covered by clouds here.")
    memo.write_text(json.dumps(best), encoding="utf-8")
    return best


__all__ = ["NoPicture", "frame", "draw", "near", "for_event"]
