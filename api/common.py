"""Shared helpers for routers: area resolution, study areas, error mapping."""
from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

from fastapi import HTTPException

from terramind.geo import ROIError, area_km2, bbox_to_polygon, normalize_geometry, roi_bounds

from .schemas import AreaIn
from .settings import PROJECT_ROOT

STUDY_AREAS_FILE = PROJECT_ROOT / "config" / "study_areas.json"


@lru_cache(maxsize=1)
def _study_areas_cached(mtime: float) -> dict:
    return json.loads(STUDY_AREAS_FILE.read_text(encoding="utf-8"))


def study_areas() -> dict:
    data = _study_areas_cached(STUDY_AREAS_FILE.stat().st_mtime)
    out = []
    for a in data["study_areas"]:
        geom = bbox_to_polygon(*a["bbox"])
        out.append({**a, "geometry": geom, "area_km2": round(area_km2(geom), 3)})
    return {**data, "study_areas": out}


def resolve_area(area: AreaIn) -> tuple[str, dict]:
    try:
        if area.study_area_id:
            match = next((a for a in study_areas()["study_areas"] if a["id"] == area.study_area_id), None)
            if match is None:
                raise HTTPException(404, f"Unknown study area '{area.study_area_id}'.")
            return match["name"], match["geometry"]
        if area.geometry:
            return area.name, normalize_geometry(area.geometry)
        if area.bbox:
            return area.name, bbox_to_polygon(*area.bbox)
    except ROIError as exc:
        raise HTTPException(422, f"Invalid area: {exc}") from exc
    raise HTTPException(422, "Provide study_area_id, geometry or bbox for the area.")


def area_info(name: str, geometry: dict) -> dict:
    w, s, e, n = roi_bounds(geometry)
    return {"name": name, "geometry": geometry, "bbox": [w, s, e, n], "area_km2": round(area_km2(geometry), 4)}
