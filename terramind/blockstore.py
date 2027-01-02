"""Keeps the pieces of satellite images that were read, so that no piece is downloaded twice.

The archives store each band in blocks of 1024 x 1024 cells (10 km at 10 m), and a part of a town scan is 7 km wide. Neighbouring parts, a second
scan and a scan that goes on after a stop therefore need the same blocks again. A block is stored exactly as the archive gives it, before any
resampling, so a result from the store is the same as a result from the archive.

    GEOPULSE_CACHE_GB    the most space in GB (default 4, 0 switches the store off). The pieces that were not used for the longest time go first.
    GEOPULSE_CACHE_DIR   where they are kept (default: the folder "archive" in the data folder)

Only public satellite data is stored here, never anything of a project."""
from __future__ import annotations

from collections import OrderedDict
import hashlib
import json
import logging
import os
from pathlib import Path
import threading
import time
from typing import Any, Callable
import zlib

import numpy as np

log = logging.getLogger("terramind.blockstore")
_ENV = {"GDAL_DISABLE_READDIR_ON_OPEN": "EMPTY_DIR", "GDAL_HTTP_MAX_RETRY": "4", "GDAL_HTTP_RETRY_DELAY": "2"}
_lock = threading.Lock()
_coming: dict[Path, threading.Event] = {}       # blocks that another thread is reading right now
_infos: OrderedDict[str, dict] = OrderedDict()
_stats = {"from_store": 0, "from_archive": 0, "waited": 0, "stored_mb": 0.0, "read_mb": 0.0, "removed": 0}
_grown = [0.0]
WAIT_S = 180


def limit_bytes() -> float:
    try:
        return max(0.0, float(os.environ.get("GEOPULSE_CACHE_GB", "4"))) * 1e9
    except ValueError:
        return 4e9


def enabled() -> bool:
    return limit_bytes() > 0


def root() -> Path:
    if os.environ.get("GEOPULSE_CACHE_DIR"):
        return Path(os.environ["GEOPULSE_CACHE_DIR"])
    from .config import get_settings

    return Path(os.environ.get("TERRAMIND_DATA_DIR") or get_settings().data_dir) / "archive"


def _folder(url: str) -> Path:
    """Signed addresses change their signature, not their content."""
    h = hashlib.sha256(url.split("?", 1)[0].encode()).hexdigest()
    return root() / h[:2] / h[:32]


def _write(path: Path, data: bytes) -> None:
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(f"{path.name}.{os.getpid()}.{threading.get_ident()}.tmp")
        tmp.write_bytes(data)
        tmp.replace(path)
    except OSError as exc:          # a full disk must not stop an analysis that has its data in memory
        log.warning("A piece of an image could not be stored: %s", exc)
        return
    with _lock:
        _stats["stored_mb"] += len(data) / 1e6
        _grown[0] += len(data)
        full = _grown[0] > min(5e8, limit_bytes() / 10)
        if full:
            _grown[0] = 0.0
    if full:
        prune()


def _touch(path: Path) -> None:
    try:
        if time.time() - path.stat().st_mtime > 3600:
            os.utime(path)
    except OSError:
        pass


def prune(most: float | None = None) -> int:
    """Removes the pieces that were not used for the longest time until the store is 10 % below its limit."""
    most, files = limit_bytes() if most is None else most, []
    for f in root().rglob("*"):
        try:
            if f.is_file():
                s = f.stat()
                files.append((s.st_mtime, s.st_size, f))
        except OSError:
            continue
    total, gone = sum(x[1] for x in files), 0
    if total <= most:
        return 0
    for _, size, f in sorted(files, key=lambda x: x[0]):
        if total <= 0.9 * most:
            break
        try:
            f.unlink()
            total, gone = total - size, gone + 1
        except OSError:
            continue
    with _lock:
        _stats["removed"] += gone
    return gone


def stats() -> dict[str, Any]:
    with _lock:
        return {k: round(v, 1) for k, v in _stats.items()}


# ---------------------------------------------------------------- small facts: lists of scenes, calibration tables

def memo(kind: str, key: str, make: Callable[[], Any], keep_s: float | None = None) -> Any:
    """A small answer of an archive that stays the same (`keep_s` None) or that may be asked again after some time. None is never stored."""
    if not enabled():
        return make()
    h = hashlib.sha256(key.encode()).hexdigest()
    path = root() / kind / h[:2] / f"{h[:32]}.json.z"

    def stored() -> Any:
        try:
            if keep_s is None or time.time() - path.stat().st_mtime < keep_s:
                out = json.loads(zlib.decompress(path.read_bytes()))
                if keep_s is None:
                    _touch(path)
                return out
        except FileNotFoundError:
            pass
        except (OSError, ValueError, zlib.error):
            path.unlink(missing_ok=True)
        return None
    if (out := stored()) is not None:
        return out
    with _lock:
        other = _coming.get(path)
        if other is None:
            _coming[path] = threading.Event()
    if other is not None:       # another part of the scan is asking for the same thing
        other.wait(WAIT_S)
        out = stored()
        return out if out is not None else make()
    try:
        out = make()
        if out is not None:
            _write(path, zlib.compress(json.dumps(out).encode(), 1))
        return out
    finally:
        with _lock:
            _coming.pop(path).set()


# ---------------------------------------------------------------- images

def info(url: str, **env: str) -> dict[str, Any]:
    """Size, position and block layout of an image."""
    key = url.split("?", 1)[0]
    with _lock:
        if key in _infos:
            _infos.move_to_end(key)
            return _infos[key]

    def look() -> dict[str, Any]:
        import rasterio

        with rasterio.Env(**_ENV, **env), rasterio.open(url) as src:
            g, _ = src.gcps
            return {"width": src.width, "height": src.height, "dtype": src.dtypes[0], "nodata": src.nodata, "crs": src.crs.to_wkt() if src.crs else None, "transform": list(src.transform)[:6],
                    "block": [src.block_shapes[0][0], src.block_shapes[0][1]], "gcps": [[p.x, p.y, p.z, p.row, p.col] for p in g]}
    out = memo("info", key, look)
    with _lock:
        _infos[key] = out
        while len(_infos) > 4000:
            _infos.popitem(last=False)
    return out


def usable(i: dict) -> bool:
    """Images in long stripes are not cut into useful pieces."""
    h, w = i["block"]
    return h * w <= 4096 * 4096 and w < i["width"] and h > 1 or i["width"] <= 4096 and i["height"] <= 4096


def read(url: str, r0: int, r1: int, c0: int, c1: int, **env: str) -> np.ndarray:
    """Cells r0:r1, c0:c1 of the first band, exactly as stored in the archive."""
    i, folder = info(url, **env), _folder(url)
    bh, bw = i["block"]
    dt = np.dtype(i["dtype"])
    want = {(r, c): folder / f"{r}_{c}.z" for r in range(r0 // bh, (r1 - 1) // bh + 1) for c in range(c0 // bw, (c1 - 1) // bw + 1)}
    out = np.zeros((r1 - r0, c1 - c0), dt)

    def put(k: tuple[int, int], a: np.ndarray) -> None:
        y, x = k[0] * bh, k[1] * bw
        a0, a1, b0, b1 = max(r0, y), min(r1, y + a.shape[0]), max(c0, x), min(c1, x + a.shape[1])
        out[a0 - r0:a1 - r0, b0 - c0:b1 - c0] = a[a0 - y:a1 - y, b0 - x:b1 - x]

    def stored(k: tuple[int, int]) -> bool:
        path = want[k]
        shape = (min(bh, i["height"] - k[0] * bh), min(bw, i["width"] - k[1] * bw))
        try:
            a = np.frombuffer(zlib.decompress(path.read_bytes()), dt).reshape(shape)
        except FileNotFoundError:
            return False
        except (OSError, ValueError, zlib.error):       # cut off by a full disk or a power failure
            path.unlink(missing_ok=True)
            return False
        put(k, a)
        _touch(path)
        with _lock:
            _stats["from_store"] += 1
        return True

    missing = [k for k in want if not stored(k)]
    while missing:
        with _lock:
            mine = [k for k in missing if want[k] not in _coming]
            waits = {k: _coming[want[k]] for k in missing if want[k] in _coming}
            for k in mine:
                _coming[want[k]] = threading.Event()
        try:
            if mine:
                _fetch(url, i, mine, want, put, env)
        finally:
            with _lock:
                for k in mine:
                    _coming.pop(want[k]).set()
        for e in waits.values():
            e.wait(WAIT_S)
        with _lock:
            _stats["waited"] += len(waits)
        missing = [k for k in waits if not stored(k)]       # the other reader failed: this one tries itself
    return out


def _fetch(url: str, i: dict, keys: list[tuple[int, int]], want: dict, put: Callable, env: dict) -> None:
    import rasterio
    from rasterio.windows import Window

    bh, bw = i["block"]
    rows, cols = sorted({k[0] for k in keys}), sorted({k[1] for k in keys})
    whole = len(keys) == (rows[-1] - rows[0] + 1) * (cols[-1] - cols[0] + 1)
    groups = [keys] if whole else [[k for k in keys if k[0] == r] for r in rows]        # one request per rectangle
    with rasterio.Env(**_ENV, **env), rasterio.open(url) as src:
        for g in groups:
            y0, x0 = min(k[0] for k in g) * bh, min(k[1] for k in g) * bw
            y1, x1 = min(i["height"], (max(k[0] for k in g) + 1) * bh), min(i["width"], (max(k[1] for k in g) + 1) * bw)
            a = src.read(1, window=Window(x0, y0, x1 - x0, y1 - y0))
            for k in g:
                b = a[k[0] * bh - y0:(k[0] + 1) * bh - y0, k[1] * bw - x0:(k[1] + 1) * bw - x0]
                put(k, b)
                _write(want[k], zlib.compress(np.ascontiguousarray(b).tobytes(), 1))
                with _lock:
                    _stats["from_archive"] += 1
                    _stats["read_mb"] += b.nbytes / 1e6
