"""File storage for investigation outputs (rasters stay on disk; the API only returns metadata and URLs).

Layout (under TERRAMIND_DATA_DIR, default ./data):
    runs/<investigation_id>/manifest.json      results payload served by GET /api/investigations/{id}/results
    runs/<investigation_id>/grid.json          analysis grid (CRS, transform, size) to rebuild `Grid`
    runs/<investigation_id>/scenes/<n>.npz     cloud-masked index stack per processed observation (for any-date comparison)
    runs/<investigation_id>/layers/*.png       map overlays warped to Web Mercator, with WGS84 bounds in manifest
    runs/<investigation_id>/exports/*          HTML report, JSON, CSV, GeoJSON, GeoTIFF, GIF
    searches/<search_id>.json                  catalogue search results (Observation records incl. raw STAC items)

Object-storage migration path: replace `run_dir()` reads/writes with an S3/Blob client; URLs in the manifest are
relative API paths so the frontend does not change.
"""
from __future__ import annotations

from dataclasses import asdict
import json
import os
from pathlib import Path
import re
import threading
from collections import OrderedDict

import numpy as np
from affine import Affine
from rasterio.crs import CRS

from terramind import event_store
from terramind.config import get_settings
from terramind.models import Observation
from terramind.raster_analysis import Grid

_SAFE = re.compile(r"[A-Za-z0-9_.\-]{1,200}\Z")


def base_dir() -> Path:
    """Folder of the whole installation."""
    d = Path(os.environ.get("TERRAMIND_DATA_DIR") or get_settings().data_dir)
    d.mkdir(parents=True, exist_ok=True)
    return d


def data_dir() -> Path:
    """Folder of the active project. Results of a private project can only be reached while that project is active."""
    pid = event_store.PROJECT.get()
    d = base_dir() if pid is None else base_dir() / "projects" / pid
    d.mkdir(parents=True, exist_ok=True)
    return d


class BadName(ValueError):
    """An id or file name that this program never gives out."""


def safe_name(name: str) -> str:
    if not _SAFE.match(name or "") or ".." in name:
        raise BadName("Invalid identifier.")
    return name


def run_dir(investigation_id: str, create: bool = False) -> Path:
    p = data_dir() / "runs" / safe_name(investigation_id)
    if create:
        for sub in ("scenes", "layers", "exports"):
            (p / sub).mkdir(parents=True, exist_ok=True)
    return p


def write_json(path: Path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(f"{path.suffix}.{os.getpid()}-{threading.get_ident()}.tmp")       # two workers may write the same file
    tmp.write_text(json.dumps(obj, default=str, indent=1), encoding="utf-8")
    tmp.replace(path)


def read_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


# ------------------------------------------------------------------ grid

def grid_to_dict(grid: Grid) -> dict:
    t = grid.transform
    return {"crs": grid.crs.to_wkt(), "epsg": grid.crs.to_epsg(), "transform": [t.a, t.b, t.c, t.d, t.e, t.f],
            "width": grid.width, "height": grid.height, "pixel_area_m2": grid.pixel_area_m2}


def grid_from_dict(d: dict) -> Grid:
    crs = CRS.from_epsg(d["epsg"]) if d.get("epsg") else CRS.from_wkt(d["crs"])
    return Grid(crs, Affine(*d["transform"]), int(d["width"]), int(d["height"]), float(d["pixel_area_m2"]))


# ------------------------------------------------------------------ scenes

SCENE_KEYS = ("valid", "inside", "rgb", "false_color")


def save_scene(path: Path, scene: dict) -> None:
    arrays = {f"idx_{k}": v.astype(np.float32) for k, v in scene["indices"].items()}
    for k in SCENE_KEYS:
        if scene.get(k) is not None:
            arrays[k] = scene[k]
    np.savez_compressed(path, **arrays)


def load_scene_file(path: Path) -> dict:
    with np.load(path) as z:
        scene = {"indices": {k[4:]: z[k] for k in z.files if k.startswith("idx_")}}
        for k in SCENE_KEYS:
            scene[k] = z[k] if k in z.files else None
    return scene


class SceneCache:
    """Small LRU cache of loaded scene stacks so repeated comparisons do not re-read .npz files."""

    def __init__(self, max_runs: int = 3):
        self.max_runs = max_runs
        self._d: OrderedDict[tuple[str | None, str], list[tuple[str, dict]]] = OrderedDict()
        self._lock = threading.Lock()

    def get(self, investigation_id: str, manifest: dict) -> list[tuple[str, dict]]:
        key = (event_store.PROJECT.get(), investigation_id)         # the same number in another project is another analysis
        with self._lock:
            if key in self._d:
                self._d.move_to_end(key)
                return self._d[key]
        rd = run_dir(investigation_id)
        scenes = [(s["label"], load_scene_file(rd / "scenes" / s["file"])) for s in manifest["scenes"]]
        with self._lock:
            self._d[key] = scenes
            while len(self._d) > self.max_runs:
                self._d.popitem(last=False)
        return scenes

    def put(self, investigation_id: str, scenes: list[tuple[str, dict]]) -> None:
        with self._lock:
            self._d[(event_store.PROJECT.get(), investigation_id)] = scenes
            while len(self._d) > self.max_runs:
                self._d.popitem(last=False)


SCENES = SceneCache()


# ------------------------------------------------------------------ catalogue searches

def save_search(search_id: str, found: dict, request: dict) -> None:
    payload = {k: v for k, v in found.items() if k not in ("observations",)}
    payload["observations"] = [asdict(o) for o in found["observations"]]
    payload["request"] = request
    write_json(data_dir() / "searches" / f"{safe_name(search_id)}.json", payload)


def load_search(search_id: str) -> dict | None:
    p = data_dir() / "searches" / f"{safe_name(search_id)}.json"
    if not p.exists():
        return None
    d = read_json(p)
    d["observations"] = [Observation(**o) for o in d["observations"]]
    return d
