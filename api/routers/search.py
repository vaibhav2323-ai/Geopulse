"""Catalogue search (`workflow.discover`) and image selection (`stac_service.select_observations`)."""
from __future__ import annotations

from fastapi import APIRouter, HTTPException

from terramind.sensors import STAC_PROFILES
from terramind.stac_service import select_observations
from terramind.workflow import InvestigationParams, discover, validate

from ..common import area_info, resolve_area
from ..schemas import SearchIn, SelectIn
from ..serialize import jsonable, observation
from ..state import get_state
from ..store import fingerprint
import uuid

router = APIRouter(prefix="/search", tags=["satellite images"])


def _payload(sid: str, rec: dict) -> dict:
    found = rec["found"]
    return {"search_id": sid, "area": area_info(rec["name"], rec["geometry"]), "request": rec["request"],
            "catalogue_count": found["catalogue_count"], "unique": len(found["observations"]),
            "truncated": found.get("truncated", False), "removed": jsonable(found.get("removed", [])),
            "gaps_quarter": found.get("gaps_quarter", []), "sensor": found.get("sensor"), "provider": found.get("provider"),
            "observations": [observation(o) for o in sorted(found["observations"], key=lambda o: o.acquired_at)]}


@router.post("")
def search(body: SearchIn) -> dict:
    if body.sensor not in STAC_PROFILES:
        raise HTTPException(422, f"Unknown data source '{body.sensor}'. Known: {list(STAC_PROFILES)}")
    name, geom = resolve_area(body.area)
    params = InvestigationParams(name, geom, body.start, body.end, sensor=body.sensor, max_cloud=float(body.max_cloud))
    errors = [e for e in validate(params) if "not supported" not in e]
    if errors:
        raise HTTPException(422, " ".join(errors))
    st = get_state()
    try:
        # `discover_fn` is only replaced in offline tests (synthetic catalogue); in normal use it is workflow.discover.
        discover_fn = st.extra.get("discover", discover)
        found = discover_fn(params, max_items=min(body.max_items, st.settings.core.max_search_items))
    except Exception as exc:
        host = "stac.dataspace.copernicus.eu" if STAC_PROFILES[body.sensor].provider == "copernicus-dataspace" else "planetarycomputer.microsoft.com"
        raise HTTPException(502, f"Catalogue search failed: {exc}. Check that {host} is reachable from this network.") from exc
    sid = "SRC-" + uuid.uuid4().hex[:10].upper()
    req = {"start": body.start.isoformat(), "end": body.end.isoformat(), "sensor": body.sensor, "max_cloud": body.max_cloud}
    rec = {"name": name, "geometry": geom, "params": params, "found": found, "request": req,
           "key": fingerprint({"g": geom, **req})}
    st.searches.put(sid, rec)
    return _payload(sid, rec)


def get_search(sid: str) -> dict:
    rec = get_state().searches.get(sid)
    if rec is None:
        raise HTTPException(410, f"Search {sid} is no longer in memory (expired or API restarted). Search again.")
    return rec


@router.get("/{sid}")
def search_get(sid: str) -> dict:
    return _payload(sid, get_search(sid))


@router.post("/{sid}/select")
def search_select(sid: str, body: SelectIn) -> dict:
    rec = get_search(sid)
    chosen = select_observations(rec["found"]["observations"], body.strategy, body.max_observations, body.season_months or None)
    return {"search_id": sid, "strategy": body.strategy, "max_observations": body.max_observations,
            "season_months": body.season_months, "selected_ids": [o.item_id for o in chosen],
            "selected_dates": [o.date for o in chosen]}
