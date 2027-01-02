"""Sentinel-1 GRD radar: scene discovery, calibration and geocoding from the public AWS bucket `sentinel-s1-l1c`.

Processing per scene and polarisation: read only the rows/columns around the ROI -> sigma0 = DN^2 / A_sigma^2 with the
product's calibration table -> Lee filter -> geocode onto the analysis grid with the product's geolocation grid points and
Copernicus DEM heights. This corrects positions for terrain height but is NOT radiometric terrain correction (RTC): slopes
keep their brightness. Changes are therefore only computed between scenes of the SAME orbit track, where that effect is the
same in both images and cancels in the ratio.
"""
from __future__ import annotations

from collections import OrderedDict, namedtuple
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field, replace
from datetime import date, timedelta
from pathlib import Path
import re
import threading
import time
from typing import Any
import xml.etree.ElementTree as ET

import numpy as np

from . import blockstore, resources, vitals
from .geo import coverage_pct
from .raster_analysis import Grid

BUCKET_URL = "https://sentinel-s1-l1c.s3.amazonaws.com"
REPEAT_DAYS = 12  # one satellite repeats its track every 12 days
PASS_HOURS = 2.0  # below 60 degrees latitude every pass is within this many hours of 06:00 or 18:00 local solar time
                  # (at most 1.44 h in the 2,280 products of 18 Jan 2021, 20 Jun 2024 and 3 Nov 2026)


@dataclass
class SarScene:
    product_id: str
    path: str
    date: str
    start_time: str          # HHMMSS
    platform: str
    relative_orbit: int
    direction: str           # ascending | descending
    coverage_pct: float
    footprint: dict | None = field(default=None, repr=False)
    parts: tuple["SarScene", ...] = field(default=(), repr=False)   # consecutive frames of one pass, when the area crosses a frame edge

    @property
    def track(self) -> str:
        return f"{self.direction}-{self.relative_orbit}"

    def summary(self) -> dict:
        return {"item_id": self.product_id, "date": self.date, "platform": self.platform, "track": self.track,
                "start_time_utc": self.start_time, "frames": [p.product_id for p in self.parts] or [self.product_id], "roi_coverage_pct": self.coverage_pct, "collection": "sentinel-1-grd"}


class NotCovered(RuntimeError):
    pass


def _session():
    from .aws_service import _session as s

    return s()


def relative_orbit(platform: str, absolute: int, day: str = "") -> int:
    """Track number (1 to 175) from the absolute orbit number.

    The offsets of S1A, S1B and S1C are published. S1C was moved to another place in the orbit in June 2026 (no images from
    9 to 26 June), which changed its offset. That value and the one of S1D come from comparing passes over Berlin
    (experiments/platform/check_s1d_track.py)."""
    offset = {"S1A": 73, "S1B": 27, "S1C": 99 if day >= "2026-06-18" else 172, "S1D": 42}.get(platform, 0)
    return (absolute - offset) % 175 + 1


def _start_seconds(path: str) -> int:
    t = path.rsplit("/", 1)[-1].split("_")[4][9:15]
    return int(t[:2]) * 3600 + int(t[2:4]) * 60 + int(t[4:6])


def can_pass(path: str, geometry: dict) -> bool:
    """False when a product was taken at a time of day at which Sentinel-1 never passes this place. The bucket lists the whole
    world, so this saves reading the details of about two thirds of a day's products."""
    from .geo import roi_bounds

    w, s, e, n = roi_bounds(geometry)
    if max(abs(s), abs(n)) >= 60:
        return True
    ut = _start_seconds(path) / 3600
    return any(min(abs(h - 6), abs(h - 18)) <= PASS_HOURS for h in ((ut + lon / 15) % 24 for lon in (w, e)))


def join_frames(scenes: list[SarScene], geometry: dict) -> list[SarScene]:
    """Add one joined scene per satellite pass whose single frames each cover only part of the area.

    A pass is delivered as frames of about 25 seconds, so any area can lie across the edge between two of them."""
    from shapely.geometry import mapping, shape
    from shapely.ops import unary_union

    out, passes = list(scenes), {}
    for s in scenes:
        if s.footprint:
            passes.setdefault((s.platform, s.track, s.date), []).append(s)
    for group in passes.values():
        if len(group) < 2 or max(s.coverage_pct for s in group) >= 99.0:
            continue
        group.sort(key=lambda s: s.start_time)
        union = mapping(unary_union([shape(s.footprint).buffer(0.002) for s in group]))  # footprints are rounded, frames touch
        cov = coverage_pct(geometry, union) or 0.0
        if cov > max(s.coverage_pct for s in group):
            out.append(replace(group[0], coverage_pct=cov, footprint=union, parts=tuple(group)))
    return out


SETTLED_DAYS = 30       # after this time no more products of a day arrive
RECENT_S = 1800         # a list of a later day is asked for again after this time


class SarCatalog:
    """`keep` also stores the lists and product details on disk (see `blockstore`): every part of a town scan needs the same ones."""

    def __init__(self, session: Any | None = None, keep: bool = False):
        self.s, self.keep = session or _session(), keep
        self._days: dict[date, tuple[float, list[str]]] = {}
        self._infos: dict[str, dict | None] = {}     # product details never change, and nearby dates ask for the same ones

    def list_day(self, d: date) -> list[str]:
        settled = (date.today() - d).days > SETTLED_DAYS
        got = self._days.get(d)
        if got is None or not settled and time.time() - got[0] > RECENT_S:
            look = lambda: self._list_day(d)  # noqa: E731
            got = self._days[d] = (time.time(), blockstore.memo("radar_days", d.isoformat(), look, None if settled else RECENT_S) if self.keep else look())
        return got[1]

    def _list_day(self, d: date) -> list[str]:
        out, token = [], None
        while True:
            params = {"list-type": "2", "prefix": f"GRD/{d.year}/{d.month}/{d.day}/IW/DV/", "delimiter": "/"}
            if token:
                params["continuation-token"] = token
            r = self.s.get(BUCKET_URL + "/", params=params, timeout=60)
            r.raise_for_status()
            out += re.findall(r"<Prefix>([^<]+)/</Prefix></CommonPrefixes>", r.text)
            m = re.search(r"<NextContinuationToken>([^<]+)<", r.text)
            if not m:
                return out
            token = m.group(1)

    def info(self, path: str) -> dict | None:
        if path not in self._infos:
            got = blockstore.memo("radar_products", path, lambda: self._ask(path)) if self.keep else self._ask(path)
            if got is None:
                return None
            self._infos[path] = got
        return self._infos[path]

    def _ask(self, path: str) -> dict | None:
        r = self.s.get(f"{BUCKET_URL}/{path}/productInfo.json", timeout=60)
        return {k: v for k, v in r.json().items() if k in ("footprint", "absoluteOrbitNumber")} if r.ok else None

    def _scene(self, path: str, geometry: dict) -> SarScene | None:
        info = self.info(path)
        if not info or not info.get("footprint"):
            return None
        cov = coverage_pct(geometry, info["footprint"]) or 0.0
        if cov <= 0:
            return None
        pid = path.rsplit("/", 1)[-1]
        start = pid.split("_")[4]
        # Footprint corners are ordered along the flight, so the time of day decides the pass: Sentinel-1 crosses the
        # equator at about 18:00 (ascending) and 06:00 (descending) local solar time.
        from .geo import roi_centroid

        lon = roi_centroid(geometry)[0]
        local = (int(start[9:11]) + int(start[11:13]) / 60 + lon / 15) % 24
        return SarScene(pid, path, f"{start[:4]}-{start[4:6]}-{start[6:8]}", start[9:15], pid[:3],
                        relative_orbit(pid[:3], int(info["absoluteOrbitNumber"]), f"{start[:4]}-{start[4:6]}-{start[6:8]}"), "ascending" if 12 <= local < 24 else "descending", cov, info["footprint"])

    def scenes_on(self, d: date, geometry: dict, near_time: str | None = None) -> list[SarScene]:
        paths = self.list_day(d)
        if near_time:
            near = int(near_time[:2]) * 3600 + int(near_time[2:4]) * 60 + int(near_time[4:6])
            paths = [p for p in paths if abs(_start_seconds(p) - near) <= 100]
        else:
            paths = [p for p in paths if can_pass(p, geometry)]
        with ThreadPoolExecutor(24) as pool:
            return join_frames([s for s in pool.map(lambda p: self._scene(p, geometry), paths) if s], geometry)

    def find_anchor(self, geometry: dict, around: date, min_coverage: float = 99.0, direction: str | None = None) -> SarScene | None:
        """First scene of a track that covers the whole ROI, searching one repeat cycle from `around`."""
        with ThreadPoolExecutor(3) as pool:
            for i in range(0, REPEAT_DAYS, 3):       # three days at a time; the earliest day with a full scene still wins
                for day in pool.map(lambda k: self.scenes_on(around + timedelta(days=k), geometry), range(i, i + 3)):
                    good = [s for s in day if s.coverage_pct >= min_coverage and (direction is None or s.direction == direction)]
                    if good:
                        return max(good, key=lambda s: s.coverage_pct)
        return None

    def same_track(self, anchor: SarScene, geometry: dict, start: date, end: date, min_coverage: float = 99.0,
                   platforms: tuple[str, ...] = ("S1A", "S1B", "S1C", "S1D")) -> list[SarScene]:
        """Every scene of the anchor's track in the period, from any Sentinel-1 satellite.

        Tracks are matched by direction and time of day at this place (neighbouring tracks pass minutes earlier or later).
        Orbit numbers alone are not enough: a satellite that is moved to another place in the orbit changes its numbering."""
        def look(days):
            with ThreadPoolExecutor(6) as pool:
                rows = list(pool.map(lambda d: self.scenes_on(d, geometry, anchor.start_time), days))
            return [replace(s, relative_orbit=anchor.relative_orbit) for r in rows for s in r
                    if s.coverage_pct >= min_coverage and s.direction == anchor.direction and s.platform in platforms]

        every = [start + timedelta(days=i) for i in range((end - start).days + 1)]
        k = max(0, (len(every) - REPEAT_DAYS) // 2)
        middle = every[k:k + REPEAT_DAYS]           # one full repeat shows on which days of the cycle satellites pass
        out = look(middle)
        rest = [d for d in every if d not in middle]
        phases = {date.fromisoformat(s.date).toordinal() % REPEAT_DAYS for s in out}
        out += look([d for d in rest if not phases or d.toordinal() % REPEAT_DAYS in phases])
        best = {}
        for s in out:
            if s.date not in best or s.coverage_pct > best[s.date].coverage_pct:
                best[s.date] = s
        return [best[k] for k in sorted(best)]


_shared: SarCatalog | None = None
_shared_lock = threading.Lock()


def shared_catalog() -> SarCatalog:
    """One catalogue for all analyses of this process. A part of a town scan finds what the part beside it has read."""
    global _shared
    if not blockstore.enabled():
        return SarCatalog()
    with _shared_lock:
        if _shared is None or len(_shared._infos) > 60_000:
            _shared = SarCatalog(keep=True)
        return _shared


# ------------------------------------------------------------------------------------------------ pixels

GEOID_FILE = Path(__file__).parent / "data" / "us_nga_egm96_15.tif"
DEM_URL = "https://copernicus-dem-30m.s3.amazonaws.com"


def _dem_href(lon: float, lat: float) -> str:
    la, lo = int(np.floor(lat)), int(np.floor(lon))
    n = f"Copernicus_DSM_COG_10_{'N' if la >= 0 else 'S'}{abs(la):02d}_00_{'E' if lo >= 0 else 'W'}{abs(lo):03d}_00_DEM"
    return f"{DEM_URL}/{n}/{n}.tif"


def geoid_undulation(lon: float, lat: float) -> float:
    """Height of the EGM96 geoid above the WGS84 ellipsoid (about -65 m near Mumbai). Bundled grid: NGA EGM96 15', public domain."""
    import rasterio

    with rasterio.open(GEOID_FILE) as src:
        return float(next(src.sample([(lon, lat)]))[0])


_DEM_LOCK, _POS_LOCK, _CAL_LOCK = threading.Lock(), threading.Lock(), threading.Lock()
_DEM_LAST: OrderedDict[tuple, np.ndarray] = OrderedDict()
_POS_LAST: OrderedDict[tuple, tuple[np.ndarray, np.ndarray]] = OrderedDict()
_CAL_LAST: OrderedDict[str, tuple[np.ndarray, np.ndarray, np.ndarray]] = OrderedDict()
KEEP_GRIDS = 4          # as many parts of a scan can run side by side


def _last(store: OrderedDict, lock: threading.Lock, key, make, most: int):
    with lock:
        if key in store:
            store.move_to_end(key)
            return store[key]
        out = store[key] = make()
        while len(store) > most:
            store.popitem(last=False)
        return out


def _grid_key(grid: Grid) -> tuple:
    return (str(grid.crs), tuple(grid.transform), grid.width, grid.height)


def dem_on_grid(grid: Grid) -> np.ndarray:
    """Copernicus DEM on the analysis grid (sea and missing tiles = 0 m). The last grids are kept: every date of a run needs the same one."""
    return _last(_DEM_LAST, _DEM_LOCK, _grid_key(grid), lambda: _read_dem(grid), KEEP_GRIDS)


def _positions(grid: Grid) -> tuple[np.ndarray, np.ndarray]:
    """Longitude and latitude of every cell centre. The same for all radar images of a run."""
    from pyproj import Transformer

    def make():
        cols, rows = np.meshgrid(np.arange(grid.width) + 0.5, np.arange(grid.height) + 0.5)
        lon, lat = Transformer.from_crs(grid.crs, 4326, always_xy=True).transform(grid.transform.a * cols + grid.transform.c, grid.transform.e * rows + grid.transform.f)
        return np.asarray(lon), np.asarray(lat)
    return _last(_POS_LAST, _POS_LOCK, _grid_key(grid), make, KEEP_GRIDS)


def _read_dem(grid: Grid) -> np.ndarray:
    from .raster_analysis import read_band

    w, s, e, n = grid.wgs84_bounds()
    out = np.zeros((grid.height, grid.width), np.float32)
    for la in range(int(np.floor(s)), int(np.floor(n)) + 1):
        for lo in range(int(np.floor(w)), int(np.floor(e)) + 1):
            try:
                a = read_band(_dem_href(lo + 0.5, la + 0.5), grid)
                out = np.where(np.isfinite(a) & (a != 0), a, out)
            except Exception:  # noqa: BLE001 - no tile = open sea
                continue
    return out


def _geolocation(gcps, lon: np.ndarray, lat: np.ndarray, height: np.ndarray, n: int = 100) -> tuple[np.ndarray, np.ndarray, dict]:
    """Row/column of every (lon, lat, height) from the product's geolocation grid points.

    The points carry their own terrain height. Radar looks sideways, so a point that is h metres higher is imaged about
    h / tan(incidence) metres closer to the sensor; ignoring this moved Thane Creek by more than 100 m, because its
    nearest grid points lie in the Western Ghats. The fit therefore has a height term, and the ROI's DEM heights (moved
    from the geoid to the ellipsoid) are put in per pixel."""
    g = np.array([(p.x, p.y, p.z, p.row, p.col) for p in gcps])
    c = np.array([lon.mean(), lat.mean()])
    k = np.cos(np.radians(c[1]))
    near = g[np.argsort(((g[:, 0] - c[0]) * k) ** 2 + (g[:, 1] - c[1]) ** 2)[:n]]
    scale = np.abs(near[:, :2] - c).max(0)
    undulation = geoid_undulation(float(c[0]), float(c[1]))

    def basis(x, y, z):
        return np.stack([np.ones_like(x), x, y, x * x, x * y, y * y, x ** 3, x * x * y, x * y * y, y ** 3, z, z * x], -1)

    A = basis(*((near[:, :2] - c) / scale).T, near[:, 2] / 1000.0)
    coef, *_ = np.linalg.lstsq(A, near[:, 3:], rcond=None)
    rms = np.sqrt(np.mean((A @ coef - near[:, 3:]) ** 2, 0))
    out = basis((lon - c[0]) / scale[0], (lat - c[1]) / scale[1], (height + undulation) / 1000.0) @ coef
    return out[..., 0], out[..., 1], {"fit_rms_px": [round(float(v), 3) for v in rms], "geoid_offset_m": round(undulation, 1),
                                     "col_px_per_100m_height": round(float(coef[10, 1]) / 10, 2)}


def _calibration(xml: bytes) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    if b"<!DOCTYPE" in xml or b"<!ENTITY" in xml:       # entities could blow a small file up to gigabytes; the real files have none
        raise ValueError("The calibration file of this radar scene is not valid.")
    root = ET.fromstring(xml)  # nosec B314
    lines, pix, sig = [], None, []
    for v in root.iter("calibrationVector"):
        lines.append(int(v.find("line").text))
        pix = np.array(v.find("pixel").text.split(), float)
        sig.append(np.array(v.find("sigmaNought").text.split(), float))
    n = min(len(s) for s in sig)
    return np.array(lines, float), pix[:n], np.stack([s[:n] for s in sig])


_TIFF = {"CPL_VSIL_CURL_ALLOWED_EXTENSIONS": ".tiff"}
_Point = namedtuple("_Point", "x y z row col")


def _calibration_of(scene: SarScene, pol: str, session: Any | None) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    url = f"{BUCKET_URL}/{scene.path}/annotation/calibration/calibration-iw-{pol}.xml"

    def ask() -> list:
        r = (session or _session()).get(url, timeout=120)
        r.raise_for_status()
        return [a.tolist() for a in _calibration(r.content)]
    with _CAL_LOCK:
        if url in _CAL_LAST:
            _CAL_LAST.move_to_end(url)
            return _CAL_LAST[url]
    out = tuple(np.array(a, float) for a in blockstore.memo("radar_calibration", url, ask))
    with _CAL_LOCK:
        _CAL_LAST[url] = out
        while len(_CAL_LAST) > 64:
            _CAL_LAST.popitem(last=False)
    return out


def lee_filter(img: np.ndarray, size: int = 5, looks: float = 4.4) -> np.ndarray:
    """Lee (1980) speckle filter on linear intensity. `looks` is the equivalent number of looks of IW GRDH (about 4.4)."""
    from scipy.ndimage import uniform_filter

    ok = np.isfinite(img)
    x = np.where(ok, img, 0.0).astype(np.float64)
    w = uniform_filter(ok.astype(np.float64), size)
    w = np.maximum(w, 1e-6)
    mean = uniform_filter(x, size) / w
    var = np.maximum(uniform_filter(x * x, size) / w - mean ** 2, 0)
    cu2 = 1.0 / looks
    ci2 = var / np.maximum(mean ** 2, 1e-12)
    k = np.clip((1 - cu2 / np.maximum(ci2, 1e-12)) / (1 + cu2), 0, 1)
    return np.where(ok, mean + k * (x - mean), np.nan).astype(np.float32)


def read_sigma0(scene: SarScene, pol: str, grid: Grid, session: Any | None = None, speckle: int = 5,
                dem: np.ndarray | None = None) -> np.ndarray:
    """Calibrated, geocoded, speckle-filtered sigma0 (linear) on `grid`."""
    if scene.parts:
        out = np.full((grid.height, grid.width), np.nan, np.float32)
        for part in scene.parts:
            try:
                a = read_sigma0(part, pol, grid, session, speckle, dem)
            except NotCovered:
                continue
            out = np.where(np.isfinite(out), out, a)
        return out
    dem = dem if dem is not None else dem_on_grid(grid)
    with resources.RADAR(), vitals.timed("radar read", expected=(NotCovered,)):
        return _read_sigma0(scene, pol, grid, session, speckle, dem)


def _read_sigma0(scene: SarScene, pol: str, grid: Grid, session: Any | None, speckle: int, height: np.ndarray) -> np.ndarray:
    from scipy.interpolate import RegularGridInterpolator
    from scipy.ndimage import map_coordinates

    pol = pol.lower()
    cl, cp, cs = _calibration_of(scene, pol, session)
    lon, lat = _positions(grid)
    url = f"{BUCKET_URL}/{scene.path}/measurement/iw-{pol}.tiff"

    def window(gcps, h: int, w: int):
        r_, c_, _ = _geolocation(gcps, lon, lat, height)
        r0, r1 = max(0, int(r_.min()) - 8), min(h, int(r_.max()) + 9)
        c0, c1 = max(0, int(c_.min()) - 8), min(w, int(c_.max()) + 9)
        if r1 - r0 < 4 or c1 - c0 < 4:
            raise NotCovered(f"{scene.product_id} does not cover the ROI")
        return r_, c_, r0, r1, c0, c1
    i = blockstore.info(url, **_TIFF) if blockstore.enabled() else None
    if i and blockstore.usable(i):
        r_, c_, r0, r1, c0, c1 = window([_Point(*p) for p in i["gcps"]], i["height"], i["width"])
        dn = blockstore.read(url, r0, r1, c0, c1, **_TIFF).astype(np.float32)
    else:
        import rasterio
        from rasterio.windows import Window

        with rasterio.Env(GDAL_DISABLE_READDIR_ON_OPEN="EMPTY_DIR", GDAL_HTTP_MAX_RETRY="4", GDAL_HTTP_RETRY_DELAY="2", **_TIFF), rasterio.open(url) as src:
            r_, c_, r0, r1, c0, c1 = window(src.gcps[0], src.height, src.width)
            dn = src.read(1, window=Window(c0, r0, c1 - c0, r1 - r0)).astype(np.float32)
    lut = RegularGridInterpolator((cl, cp), cs, bounds_error=False, fill_value=None)
    rr, cc = np.meshgrid(np.arange(r0, r1), np.arange(c0, c1), indexing="ij")
    a = lut((rr[::16, ::16], cc[::16, ::16]))
    from scipy.ndimage import zoom

    a = zoom(a, (dn.shape[0] / a.shape[0], dn.shape[1] / a.shape[1]), order=1)
    sig = np.where(dn > 0, dn * dn / (a * a), np.nan)
    if speckle > 1:
        sig = lee_filter(sig, speckle)
    bad = ~np.isfinite(sig)
    out = map_coordinates(np.where(bad, 0, sig), [r_ - r0 - 0.5, c_ - c0 - 0.5], order=1, mode="constant", cval=0.0)
    share_bad = map_coordinates(bad.astype(np.float32), [r_ - r0 - 0.5, c_ - c0 - 0.5], order=1, mode="constant", cval=1.0)
    return np.where(share_bad > 0.01, np.nan, out).astype(np.float32)


def to_db(x: np.ndarray) -> np.ndarray:
    return 10.0 * np.log10(np.maximum(x, 1e-5))


def composite(scenes: list[SarScene], grid: Grid, pols=("vv", "vh"), workers: int = 4) -> dict[str, np.ndarray]:
    """Mean sigma0 of several same-track dates (temporal multi-looking), in dB."""
    s = _session()
    dem = dem_on_grid(grid)
    jobs = [(sc, p) for sc in scenes for p in pols]
    with ThreadPoolExecutor(workers) as pool:
        arr = list(pool.map(lambda j: read_sigma0(j[0], j[1], grid, s, dem=dem), jobs))
    return {p: to_db(np.nanmean([a for (sc, q), a in zip(jobs, arr) if q == p], axis=0)) for p in pols}
