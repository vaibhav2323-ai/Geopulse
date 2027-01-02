"""Sentinel-2 L2A from the AWS Open Data bucket `sentinel-cogs` (Element 84 Earth Search archive).

Same ESA Level-2A products as Planetary Computer, stored as Cloud-Optimised GeoTIFFs with one STAC item JSON per scene.
The bucket is public, so neither the catalogue nor the pixels need an account. Discovery lists the bucket by MGRS tile and
month and reads the item JSON files, therefore it also works where the Earth Search API itself cannot be reached.

`AwsCatalog.search()` implements the small part of the pystac-client interface that `stac_service.search_items` uses.
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import date
import json
import os
from pathlib import Path
import re
import threading
from typing import Any

from pyproj import Transformer

from . import blockstore, vitals
from .geo import coverage_pct, roi_bounds

BUCKET_URL = "https://sentinel-cogs.s3.us-west-2.amazonaws.com"
PREFIX = "sentinel-s2-l2a-cogs"
_BANDS = "CDEFGHJKLMNPQRSTUVWX"
_ROWS = "ABCDEFGHJKLMNPQRSTUV"
_COLS = ("ABCDEFGH", "JKLMNPQR", "STUVWXYZ")


def _cache_dir() -> Path:
    from .config import get_settings

    p = Path(os.environ.get("TERRAMIND_AWS_CACHE", get_settings().data_dir / "aws_items"))
    p.mkdir(parents=True, exist_ok=True)
    return p


def mgrs_tiles(geometry: dict) -> list[tuple[int, str, str]]:
    """(zone, latitude band, 100 km square) of the Sentinel-2 tiles that can cover the ROI.

    A tile starts at the north-west corner of its 100 km square and is 109.8 km wide, so the squares to the west and north
    of the ROI are candidates too; footprints decide afterwards."""
    west, south, east, north = roi_bounds(geometry)
    out = set()
    for lon, lat in ((west, south), (west, north), (east, south), (east, north)):
        # Near a UTM zone edge the scene may only be published on the neighbouring zone's tile.
        for zone in {min(60, max(1, int((x + 180) // 6) + 1)) for x in (lon - 0.8, lon, lon + 0.8)}:
            t = Transformer.from_crs(4326, (32600 if lat >= 0 else 32700) + zone, always_xy=True)
            e, n = t.transform(lon, lat)
            for de, dn in ((0, 0), (-9800, 0), (0, 9800), (-9800, 9800)):
                col, row = int((e + de) // 100_000) - 1, int((n + dn) // 100_000)
                if not 0 <= col < 8:
                    continue
                # A square that crosses a band edge (every 8 degrees) can carry the letter of either band.
                for band in {_BANDS[min(19, max(0, int((y + 80) // 8)))] for y in (lat - 0.95, lat, lat + 0.95)}:
                    out.add((zone, band, _COLS[(zone - 1) % 3][col] + _ROWS[(row + (0 if zone % 2 else 5)) % 20]))
    return sorted(out)


def _session():
    import requests
    from requests.adapters import HTTPAdapter
    from urllib3.util.retry import Retry

    s = requests.Session()
    s.mount("https://", HTTPAdapter(pool_maxsize=32, max_retries=Retry(total=4, backoff_factor=0.5, status_forcelist=[500, 502, 503, 504])))
    return s


class _Search:
    def __init__(self, items):
        self._items = items

    def items(self):
        return iter(self._items)


class AwsCatalog:
    """List + read STAC items from the public bucket. Item JSON files are cached because they never change."""

    reads_months = True      # the bucket is sorted by month: other seasons need not be listed
    max_items = 20_000       # listing has no pages, so a long period never has to be cut

    def __init__(self, session: Any | None = None, workers: int = 24):
        self.session = session or _session()
        self.workers = workers
        self.keep = session is None

    def _list_scenes(self, tile: tuple[int, str, str], year: int, month: int) -> list[str]:
        prefix = f"{PREFIX}/{tile[0]}/{tile[1]}/{tile[2]}/{year}/{month}/"
        if not self.keep:
            return self._ask_list(prefix)
        # a month that ended long ago rarely gets new scenes; the running one gets them every few days
        old = (date.today() - date(year, month, 1)).days > 75
        return blockstore.memo("optical_months", prefix, lambda: self._ask_list(prefix), 7 * 86400 if old else 1800)

    def _ask_list(self, prefix: str) -> list[str]:
        r = self.session.get(BUCKET_URL + "/", params={"list-type": "2", "prefix": prefix, "delimiter": "/"}, timeout=60)
        r.raise_for_status()
        return re.findall(r"<Prefix>([^<]+_L2A)/</Prefix>", r.text)

    def _item(self, scene_prefix: str) -> dict | None:
        name = scene_prefix.rsplit("/", 1)[-1]
        cached = _cache_dir() / f"{name}.json"
        if cached.exists():
            return json.loads(cached.read_text(encoding="utf-8"))
        r = self.session.get(f"{BUCKET_URL}/{scene_prefix}/{name}.json", timeout=60)
        if r.status_code in (403, 404):
            return None  # scene folder without a finished item
        r.raise_for_status()
        raw = r.json()
        raw["assets"] = {k: v for k, v in raw["assets"].items() if not k.endswith("-jp2")}
        raw["collection"] = "sentinel-2-l2a"
        raw["links"] = []
        tmp = cached.with_suffix(f".{os.getpid()}.{threading.get_ident()}.tmp")
        tmp.write_text(json.dumps(raw), encoding="utf-8")
        tmp.replace(cached)
        return raw

    def search(self, *, collections=None, intersects: dict, datetime: str, max_items: int = 500, limit: int | None = None,
               query: dict | None = None, months: list[int] | None = None, **_: Any) -> _Search:
        with vitals.timed("image search"):
            return self._search(intersects=intersects, datetime=datetime, max_items=max_items, query=query, months=months)

    def _search(self, *, intersects: dict, datetime: str, max_items: int, query: dict | None, months: list[int] | None) -> _Search:
        import pystac

        start, end = (date.fromisoformat(x[:10]) for x in datetime.split("/"))
        only, periods, y, m = set(months or []), [], start.year, start.month
        while (y, m) <= (end.year, end.month):
            if not only or m in only:
                periods.append((y, m))
            y, m = (y, m + 1) if m < 12 else (y + 1, 1)
        max_cloud = ((query or {}).get("eo:cloud_cover") or {}).get("lte", 100)
        with ThreadPoolExecutor(self.workers) as pool:
            jobs = [(t, y, m) for t in mgrs_tiles(intersects) for y, m in periods]
            prefixes = [p for ps in pool.map(lambda j: self._list_scenes(*j), jobs) for p in ps]
            prefixes = [p for p in prefixes if start.strftime("%Y%m%d") <= p.rsplit("_", 3)[1] <= end.strftime("%Y%m%d")]
            raws = [r for r in pool.map(self._item, prefixes) if r]
        items = []
        for raw in raws:
            if "blue" not in raw["assets"]:
                continue  # a few scenes of 2022 exist only as JPEG 2000 files, which cannot be read in small windows
            if (raw["properties"].get("eo:cloud_cover") or 0) > max_cloud or not (coverage_pct(intersects, raw.get("geometry")) or 0) > 0:
                continue
            items.append(pystac.Item.from_dict(raw, preserve_dict=False))
        items.sort(key=lambda i: i.datetime, reverse=True)
        return _Search(items[:max_items])


def open_catalog() -> AwsCatalog:
    return AwsCatalog()


_PROBED: dict[str, bool] = {}
OFFSET_DN = 1000


def probe_offset_applied(raw: dict) -> tuple[bool, float]:
    """Decide from the pixels whether the baseline >= 04.00 offset was already subtracted from this scene.

    The item flag `earthsearch:boa_offset_applied` is wrong for part of the archive (found on 24 Dec 2026:
    S2C_43QCA_20250227_0_L2A says False while its pixels are already corrected, so subtracting again moved the
    Akurdi NDVI median from 0.19 to 0.52). With the offset still in place, surface reflectance 0 is stored as DN 1000, so
    almost no red pixel of the tile lies below 1000; once subtracted, dark vegetation and water do. Reads a coarse overview."""
    import numpy as np
    import rasterio

    with rasterio.Env(GDAL_DISABLE_READDIR_ON_OPEN="EMPTY_DIR", GDAL_HTTP_MAX_RETRY="4", GDAL_HTTP_RETRY_DELAY="2"):
        with rasterio.open(raw["assets"]["red"]["href"]) as src:
            a = src.read(1, out_shape=(343, 343))
    a = a[a > 0]
    if a.size == 0:
        return bool(raw["properties"].get("earthsearch:boa_offset_applied")), 0.0
    below = float(np.mean(a < OFFSET_DN))
    return below > 0.01, below


def correct_offset_flag(raw: dict) -> dict:
    """Return the item with a pixel-verified offset flag (only needed for processing baseline >= 04.00)."""
    from .sensors import _parse_baseline

    props = raw["properties"]
    baseline = _parse_baseline(props.get("s2:processing_baseline"))
    if baseline is None or baseline < 4.0:
        return raw
    key = raw["id"]
    if key not in _PROBED:
        _PROBED[key] = bool(blockstore.memo("optical_offset", raw["assets"]["red"]["href"], lambda: probe_offset_applied(raw)[0]))
    applied = _PROBED[key]
    return {**raw, "properties": {**props, "earthsearch:boa_offset_applied": applied,
                                  "terramind:offset_flag_corrected": applied != bool(props.get("earthsearch:boa_offset_applied"))}}
