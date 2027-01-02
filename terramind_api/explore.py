"""API of the map workspace: map tiles, exact event questions, one event with its connections, ranking weights."""
from __future__ import annotations

import json
import os
from typing import Any, Literal

from fastapi import APIRouter, Query, Request, Response
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field, model_validator

from terramind import accounts, imagery, intelligence, maptiles, memo, overview, sites

from . import auth, schemas
from .errors import ApiError
from .platform import _geometry

router = APIRouter(prefix="/api")
Family = Literal["building", "vegetation", "water", "radar", "other"]
SHARP = os.environ.get("GEOPULSE_SHARP_PICTURES", "1") != "0"     # offers Esri World Imagery Wayback, which the browser loads after a click
_DATE = r"^\d{4}-\d{2}-\d{2}$"


def _filters(families: list[str] | None, start: str | None, end: str | None, min_priority: float | None, min_detectors: int | None, repeated: bool, run_id: str | None, sure: bool = False) -> dict:
    f = {"families": sorted(families) if families else None, "start": start, "end": end, "min_priority": min_priority or None, "min_detectors": min_detectors if (min_detectors or 0) > 1 else None, "repeated": repeated or None, "run_id": run_id, "sure": sure or None}
    return {k: v for k, v in f.items() if v is not None}


@router.get("/map/events/{z}/{x}/{y}", tags=["map"], response_class=Response)
def event_tile(request: Request, z: int, x: int, y: int, family: list[Family] | None = Query(None), start: str | None = Query(None, pattern=_DATE), end: str | None = Query(None, pattern=_DATE),
               min_priority: float | None = Query(None, ge=0, le=100), min_detectors: int | None = Query(None, ge=1, le=3), repeated: bool = False, sure: bool = False, run_id: str | None = Query(None, max_length=40)):
    """Mapbox Vector Tile. Layer `events` holds points (`n` events each), layer `outlines` the shapes from zoom 13 on."""
    tag = f'"{maptiles.current_version()}"'
    head = {"ETag": tag, "Cache-Control": "private, no-cache"}   # the browser keeps the tile and asks whether it is still current
    if request.headers.get("if-none-match") == tag:
        return Response(status_code=304, headers=head)
    try:
        data = maptiles.tile(z, x, y, **_filters(family, start, end, min_priority, min_detectors, repeated, run_id, sure))
    except ValueError as exc:
        raise ApiError(404, "not_found", str(exc))
    return Response(data, media_type="application/vnd.mapbox-vector-tile", headers=head)


class Find(schemas.GeometryIn):
    lon: float | None = Field(default=None, ge=-180, le=180)
    lat: float | None = Field(default=None, ge=-90, le=90)
    km: float = Field(default=5, gt=0, le=500)
    families: list[Family] | None = None
    start: str | None = Field(default=None, pattern=_DATE)
    end: str | None = Field(default=None, pattern=_DATE)
    min_priority: float | None = Field(default=None, ge=0, le=100)
    min_detectors: int | None = Field(default=None, ge=1, le=3)
    repeated: bool = False
    sure: bool = False              # leave out changes with weak evidence
    run_id: str | None = Field(default=None, max_length=40)
    sort: Literal["priority", "largest", "first", "newest", "longest"] = "priority"
    limit: int = Field(default=20, ge=1, le=200)

    @model_validator(mode="after")
    def one_of(self):       # unlike other requests, no place at all is fine: it means the whole world
        if self.geometry is not None and self.bbox is not None:
            raise ValueError("Provide 'geometry' or 'bbox', not both.")
        return self


def _where(body: Find) -> dict[str, Any]:
    if body.lon is not None and body.lat is not None:
        return {"geometry": intelligence.circle(body.lon, body.lat, body.km)}
    return {"geometry": _geometry(body)} if body.geometry or body.bbox else {}


@router.post("/events/find", tags=["events"])
def find(body: Find) -> dict[str, Any]:
    """Events within a distance, an outline or a box, in a period, by kind and rank, with totals and the count per year."""
    where = _where(body)
    flt = _filters(body.families, body.start, body.end, body.min_priority, body.min_detectors, body.repeated, body.run_id, body.sure)
    return memo.remember("find", (body.model_dump_json(),), lambda: intelligence.find(**where, sort=body.sort, limit=body.limit, **flt) | {"years": intelligence.timeline(**where, **flt)})


class Overview(schemas.GeometryIn):
    name: str = Field(default="this area", min_length=1, max_length=100)
    start: str | None = Field(default=None, pattern=_DATE)
    end: str | None = Field(default=None, pattern=_DATE)
    families: list[Family] | None = None


@router.post("/events/overview", tags=["events"])
def area_overview(body: Overview) -> dict[str, Any]:
    """What matters in an area: what changed, why it matters, how sure this is and what to do next. Counted from stored changes, without the AI model."""
    return overview.build(_geometry(body), body.name.strip() or "this area", body.start, body.end, list(body.families or []) or None)


class FindSites(Find):
    limit: int = Field(default=10, ge=1, le=50)


@router.post("/events/sites", tags=["events"])
def find_sites(body: FindSites) -> dict[str, Any]:
    """The most important sites: nearby events read as one place, with a headline, the confidence and its reasons, and a hint what to do next."""
    flt = _filters(body.families, body.start, body.end, body.min_priority, body.min_detectors, body.repeated, body.run_id, body.sure)
    return memo.remember("sites", (body.model_dump_json(),), lambda: sites.top(limit=body.limit, **_where(body), **flt))


@router.get("/events/{event_id}/profile", tags=["events"])
def event_profile(event_id: str) -> dict[str, Any]:
    """Rank with its parts, course over time, connected and similar events, reports that name the event."""
    def make():
        d = intelligence.describe(event_id)
        return d and d | {"site": sites.of_event(event_id)}

    d = memo.remember("event profile", (event_id,), make)
    if d is None:
        raise ApiError(404, "not_found", f"Event {event_id} not found")
    return d


Sensor = Literal["optical", "radar"]


def _picture(make):
    try:
        return make()
    except imagery.NoPicture as exc:
        raise ApiError(404, "no_picture", str(exc), message=str(exc))
    except KeyError as exc:
        raise ApiError(404, "not_found", f"Event {exc.args[0]} not found")
    except (OSError, RuntimeError) as exc:
        raise ApiError(502, "archive_unreachable", str(exc), message="The satellite archive did not answer. Try again in a minute.")


def _jpeg(path) -> FileResponse:
    return FileResponse(path, media_type="image/jpeg", headers={"Cache-Control": "private, max-age=604800"})


@router.get("/events/{event_id}/images", tags=["events"])
def event_images(event_id: str, sensor: Sensor | None = None) -> dict[str, Any]:
    """The dates an event can be looked at, with the picture frame. `sensor` switches between optical and radar."""
    return _picture(lambda: imagery.for_event(event_id, sensor)) | {"sharp": SHARP}


@router.get("/events/{event_id}/image", tags=["events"], response_class=Response)
def event_image(event_id: str, sensor: Sensor, date: str = Query(pattern=_DATE), small: bool = False):
    def make():
        d = imagery.for_event(event_id, sensor)
        items = next((i["items"] for i in d["images"] if i["date"] == date), None)
        if items is None:
            raise imagery.NoPicture("This event was not looked at on this date.")
        return imagery.draw(items, imagery.small(d["frame"]) if small else d["frame"], sensor)

    return _jpeg(_picture(make))


def _view(bbox: str) -> dict[str, Any]:
    try:
        w, s, e, n = (round(float(v), 5) for v in bbox.split(","))
    except ValueError:
        raise ApiError(422, "invalid_input", "bbox must be west,south,east,north")
    if not (-180 <= w < e <= 180 and -85 <= s < n <= 85):
        raise ApiError(422, "invalid_input", "bbox is outside the map")
    return imagery.frame((w, s, e, n))


@router.get("/map/picture", tags=["map"])
def picture_near(bbox: str = Query(max_length=80), date: str = Query(pattern=_DATE)) -> dict[str, Any]:
    """The clearest Sentinel-2 image of any view up to 60 km wide near a date. No analysis is needed."""
    def make():
        fr = _view(bbox)
        return {"frame": fr, "image": imagery.near(fr, date)}

    return _picture(make)


@router.get("/map/picture.jpg", tags=["map"], response_class=Response)
def picture_file(bbox: str = Query(max_length=80), date: str = Query(pattern=_DATE)):
    def make():
        fr = _view(bbox)
        return imagery.draw(imagery.near(fr, date)["items"], fr, "optical")

    return _jpeg(_picture(make))


@router.get("/settings/priority", tags=["events"])
def get_weights() -> dict[str, Any]:
    from terramind import event_store

    with event_store._connect() as c:
        w = intelligence.weights(c)
    return {"weights": w, "text": intelligence.WEIGHT_TEXT, "default": intelligence.WEIGHTS}


class Weights(BaseModel, extra="forbid"):
    size: float | None = Field(default=None, ge=0, le=100)
    lasting: float | None = Field(default=None, ge=0, le=100)
    independent: float | None = Field(default=None, ge=0, le=100)
    evidence: float | None = Field(default=None, ge=0, le=100)


@router.put("/admin/priority", tags=["events"])
def put_weights(body: Weights, request: Request) -> dict[str, Any]:
    """Changes how events are ranked, for everybody. The priority of all events is calculated again."""
    if not body.model_dump(exclude_none=True):
        raise ApiError(400, "invalid_input", "empty", message="Give at least one weight to change.")
    try:
        w = intelligence.set_weights({k: v for k, v in body.model_dump().items() if v is not None})
    except ValueError as exc:
        raise ApiError(400, "invalid_input", str(exc), message=str(exc))
    accounts.audit(auth.current(request)["username"], "priority_weights", json.dumps(w))
    return {"weights": w}
