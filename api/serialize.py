"""Convert TerraMind objects (Observation, numpy values, dates, dataclasses) into JSON-safe data.

Arrays are never sent as JSON; rasters go through the PNG / GeoTIFF endpoints instead.
"""
from __future__ import annotations

import dataclasses
import math
from datetime import date, datetime
from pathlib import Path
from typing import Any

import numpy as np

from terramind.models import Observation


def jsonable(obj: Any, *, drop: tuple[str, ...] = ("arrays", "raw", "mask", "window_mask")) -> Any:
    if obj is None or isinstance(obj, (str, bool, int)):
        return obj
    if isinstance(obj, float):
        return obj if math.isfinite(obj) else None
    if isinstance(obj, Observation):
        return jsonable(obj.summary(), drop=drop)
    if isinstance(obj, np.ndarray):
        return None  # rasters are served as images, never as JSON
    if isinstance(obj, np.generic):
        return jsonable(obj.item(), drop=drop)
    if isinstance(obj, (date, datetime)):
        return obj.isoformat()
    if isinstance(obj, Path):
        return str(obj)
    if isinstance(obj, dict):
        return {str(k): jsonable(v, drop=drop) for k, v in obj.items() if k not in drop and not isinstance(v, np.ndarray)}
    if isinstance(obj, (list, tuple, set)):
        return [jsonable(v, drop=drop) for v in obj]
    if dataclasses.is_dataclass(obj) and not isinstance(obj, type):
        return jsonable(dataclasses.asdict(obj), drop=drop)
    return str(obj)


def observation(o: Observation) -> dict:
    d = jsonable(o)
    d["date"] = o.date
    # provider-rendered quick look of the whole tile (not cropped to the area), as in the Streamlit "Quick look"
    d["preview_href"] = ((o.raw or {}).get("assets", {}).get("rendered_preview") or {}).get("href")
    return d
