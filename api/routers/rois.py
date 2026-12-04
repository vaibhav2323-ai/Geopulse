"""Saved areas and watchlist (`event_store` ROIs, `workflow.check_for_new_observations`)."""
from __future__ import annotations

from fastapi import APIRouter, HTTPException

from terramind import event_store
from terramind.workflow import check_for_new_observations

from ..common import area_info, resolve_area
from ..schemas import RoiIn
from ..serialize import jsonable, observation

router = APIRouter(prefix="/rois", tags=["areas"])


@router.get("")
def list_rois(watch_only: bool = False) -> list:
    return jsonable(event_store.list_rois(watch_only=watch_only))


@router.post("")
def save_roi(body: RoiIn) -> dict:
    name, geom = resolve_area(body.area)
    existing = event_store.find_roi_by_geometry(geom)
    rid = event_store.save_roi(name, geom, watch=body.watch, collection=body.sensor, max_cloud=float(body.max_cloud),
                               roi_id=existing["roi_id"] if existing else None)
    return {"roi_id": rid, **area_info(name, geom), "watch": body.watch}


@router.post("/watchlist/check")
def check_watchlist() -> dict:
    out = []
    for r in event_store.list_rois(watch_only=True):
        try:
            res = check_for_new_observations(r)
            out.append({"roi_id": r["roi_id"], "name": r["name"], "checked_from": res["checked_from"],
                        "new_observations": [observation(o) for o in res["new_observations"]]})
        except Exception as exc:
            out.append({"roi_id": r["roi_id"], "name": r["name"], "error": str(exc)})
    return {"results": out, "note": "Checks the catalogue for newly published images; a new image may still be cloudy."}


@router.post("/area-info")
def area(body: RoiIn) -> dict:
    name, geom = resolve_area(body.area)
    return area_info(name, geom)
