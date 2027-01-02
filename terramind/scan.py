"""Scans of whole towns: which part of an area was looked at, which part is missing, and how long the rest will take.

"Nothing changed here" and "nobody looked here" must never look the same, so every answer about an area starts with this."""
from __future__ import annotations

from datetime import date
import json
from statistics import median
from typing import Any

from shapely.geometry import mapping, shape
from shapely.ops import unary_union

from . import event_store, tiling
from .geo import _to_plain, area_km2

ENOUGH = 0.95               # a part counts as scanned when this share of it was
LATE_START, EARLY_END = 120, 200    # days by which an earlier scan may start later or end earlier and still answer for a period
COARSE_M = 20.0             # scans with larger cells overlook most changes of a town
SHORT_LIST_KM2 = 10.0       # scans before version 1.5 kept 40 changes per image pair: enough for a small area only
SECONDS_PER_KM2 = 2.0       # until this server has finished scans of its own


def _runs(area) -> list[dict[str, Any]]:
    """Stored scans that touch the area, newest first."""
    out = []
    with event_store._connect() as c:
        rows = c.execute("SELECT run_id, params_json, summary_json FROM tm_runs ORDER BY created_at DESC").fetchall()
    for r in rows:
        p, s = json.loads(r["params_json"]), json.loads(r["summary_json"] or "{}")
        g = shape(p["geometry"]) if p.get("geometry") else None
        if g is None or not g.intersects(area):
            continue
        fine = tiling.width_km(p["geometry"]) * 1000 / (p.get("max_grid_dimension") or 1000) <= COARSE_M and (p.get("resolution_m") or 10) <= COARSE_M
        out.append({"shape": g, "start": str(p.get("start"))[:10], "end": str(p.get("end"))[:10], "detectors": set(p.get("detectors") or ["index"]),
                    "whole": fine and (s.get("patches_kept") is not None or area_km2(p["geometry"]) <= SHORT_LIST_KM2)})
    return out


def _answers(run: dict, start: date, end: date, detectors: set[str]) -> bool:
    return run["whole"] and detectors <= run["detectors"] and (date.fromisoformat(run["start"]) - start).days <= LATE_START and (end - date.fromisoformat(run["end"])).days <= EARLY_END


def _union(shapes: list):
    return unary_union(shapes) if shapes else None


def plan(geometry: dict, start: date, end: date, detectors: list[str], tile_km: float = tiling.SCAN_TILE_KM) -> dict[str, Any]:
    """The parts of an area, from its middle outwards, each with the share that is scanned for this period and these methods."""
    area, runs = shape(geometry), None
    runs = _runs(area)
    done = _union([r["shape"] for r in runs if _answers(r, start, end, set(detectors))])
    seen = _union([r["shape"] for r in runs])
    share = lambda g, part: min(1.0, g.intersection(part).area / g.area) if part is not None and g.area else 0.0
    p = tiling.plan_tiles(geometry, tile_km)
    land = _union([shape(t["geometry"]) for t in p["tiles"]])
    mid = area.centroid
    tiles = sorted(p["tiles"], key=lambda t: shape(t["geometry"]).centroid.distance(mid))
    for t in tiles:
        t["scanned"] = round(share(shape(t["geometry"]), done), 3)
    missing = [t for t in tiles if t["scanned"] < ENOUGH]
    gap = land.difference(done) if land is not None and done is not None else land
    return p | {"tiles": tiles, "missing": missing, "share": round(share(land, done), 3) if land is not None else 0.0, "seen_share": round(share(land, seen), 3) if land is not None else 0.0,
                "missing_geometry": _to_plain(mapping(gap)) if missing and gap is not None and not gap.is_empty else None}


def seconds_per_km2(detectors: list[str], default: float | None = SECONDS_PER_KM2) -> float | None:
    """Measured on the last scans of this server with the same methods. `default` is the answer when there are none."""
    from datetime import datetime

    with event_store._connect() as c:
        rows = c.execute("SELECT params_json, started_at, finished_at FROM tm_jobs WHERE kind='investigation' AND status='succeeded' AND started_at IS NOT NULL ORDER BY finished_at DESC LIMIT 40").fetchall()
    took = []
    for r in rows:
        p = json.loads(r["params_json"])
        km2 = area_km2(p["geometry"]) if p.get("geometry") else 0
        if km2 >= 15 and set(p.get("detectors") or ["index"]) == set(detectors):
            took.append((datetime.fromisoformat(r["finished_at"]) - datetime.fromisoformat(r["started_at"])).total_seconds() / km2)
    return median(took[:8]) if took else default


def active(geometry: dict) -> dict | None:
    """A scan that waits or runs in this area."""
    area = shape(geometry)
    with event_store._connect() as c:
        rows = c.execute("SELECT * FROM tm_jobs WHERE status IN ('queued','running') AND kind IN ('large_area','investigation') AND parent_id IS NULL ORDER BY created_at DESC").fetchall()
    for r in rows:
        j = event_store._job_row(r)
        g = j["params"].get("geometry")
        if g and shape(g).intersection(area).area >= 0.5 * area.area:
            return j
    return None


def status(geometry: dict, start: date, end: date, detectors: list[str], workers: int = 1) -> dict[str, Any]:
    p = plan(geometry, start, end, detectors)
    todo = sum(t["area_km2"] for t in p["missing"])
    # parts run side by side on several workers, but one part is never split
    seconds = max(todo / max(1, min(workers, len(p["missing"]) or 1)), max((t["area_km2"] for t in p["missing"]), default=0)) * seconds_per_km2(detectors)
    return {"share": p["share"], "seen_share": p["seen_share"], "km2": p["area_km2"], "scanned_km2": round(p["share"] * p["area_km2"], 1), "missing_km2": round((1 - p["share"]) * p["area_km2"], 1), "parts": len(p["tiles"]), "missing_parts": len(p["missing"]),
            "missing_geometry": p["missing_geometry"], "minutes": max(1, round(seconds / 60)) if p["missing"] else 0, "complete": not p["missing"] and bool(p["tiles"])}
