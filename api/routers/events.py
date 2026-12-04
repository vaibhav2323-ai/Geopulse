"""Detected changes (Change Events): list, detail, lifecycle, review, hypotheses, merge, split, evidence, history.
All writes go through `event_engine` + `event_store`, exactly as in the Streamlit Detected Changes tab."""
from __future__ import annotations

import json

from fastapi import APIRouter, HTTPException, Query, Response

from terramind import event_engine, event_store
from terramind.event_engine import ALLOWED_TRANSITIONS, LIFECYCLE_STATES, REVIEW_STATUSES, EventError
from terramind.sensors import SIGNAL_LABELS

from ..schemas import ActorIn, HypothesisIn, MergeIn, ReviewIn, SplitIn, TransitionIn
from ..serialize import jsonable

router = APIRouter(prefix="/events", tags=["detected changes"])


def _get(event_id: str) -> dict:
    ev = event_store.get_change_event(event_id)
    if ev is None:
        raise HTTPException(404, f"Unknown detected change '{event_id}'.")
    return ev


@router.get("/meta")
def meta() -> dict:
    return {"lifecycle_states": LIFECYCLE_STATES, "review_statuses": REVIEW_STATUSES,
            "allowed_transitions": {k: sorted(v) for k, v in ALLOWED_TRANSITIONS.items()}, "categories": SIGNAL_LABELS}


@router.get("")
def list_events(roi_id: str | None = None, state: str | None = None, category: str | None = None,
                bbox: str | None = Query(None, description="west,south,east,north")) -> dict:
    bb = None
    if bbox:
        try:
            bb = tuple(float(x) for x in bbox.split(","))
            assert len(bb) == 4
        except Exception as exc:
            raise HTTPException(422, "bbox must be west,south,east,north") from exc
    events = event_store.list_change_events(roi_id=roi_id, state=state, bbox=bb)
    if category:
        events = [e for e in events if e["change_category"] == category]
    return {"count": len(events), "events": jsonable(events)}


@router.get("/export/all.geojson")
def export_all_geojson() -> Response:
    allev = event_store.list_change_events(with_history=True)
    return Response(json.dumps(event_store.events_to_geojson(allev), default=str), media_type="application/geo+json",
                    headers={"Content-Disposition": 'attachment; filename="terramind_events.geojson"'})


@router.get("/export/all.json")
def export_all_json() -> Response:
    allev = event_store.list_change_events(with_history=True)
    return Response(json.dumps(allev, indent=2, default=str), media_type="application/json",
                    headers={"Content-Disposition": 'attachment; filename="terramind_events.json"'})


@router.get("/export/legacy.csv")
def export_legacy() -> Response:
    import csv
    import io

    rows = event_store.list_events()
    buf = io.StringIO()
    if rows:
        w = csv.DictWriter(buf, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    return Response(buf.getvalue(), media_type="text/csv", headers={"Content-Disposition": 'attachment; filename="terramind_events_v02.csv"'})


@router.get("/{event_id}")
def get_event(event_id: str) -> dict:
    return jsonable(_get(event_id))


@router.get("/{event_id}/history")
def history(event_id: str) -> list:
    _get(event_id)
    return jsonable(event_store.get_event_history(event_id))


@router.post("/{event_id}/transition")
def transition(event_id: str, body: TransitionIn) -> dict:
    try:
        ev = event_engine.transition(_get(event_id), body.new_state, body.actor, body.note)
    except EventError as exc:
        raise HTTPException(422, str(exc)) from exc
    event_store.upsert_change_event(ev)
    return jsonable(_get(event_id))


@router.post("/{event_id}/review")
def review(event_id: str, body: ReviewIn) -> dict:
    try:
        ev = event_engine.review(_get(event_id), body.status, body.actor, body.note)
    except EventError as exc:
        raise HTTPException(422, str(exc)) from exc
    event_store.upsert_change_event(ev)
    return jsonable(_get(event_id))


@router.post("/{event_id}/hypotheses")
def hypothesis(event_id: str, body: HypothesisIn) -> dict:
    event_store.upsert_change_event(event_engine.add_hypothesis(_get(event_id), body.statement.strip(), body.actor))
    return jsonable(_get(event_id))


@router.post("/{event_id}/merge")
def merge(event_id: str, body: MergeIn) -> dict:
    primary, other = _get(event_id), _get(body.other_event_id)
    if event_id == body.other_event_id:
        raise HTTPException(422, "Cannot merge a change into itself.")
    if primary["change_category"] != other["change_category"]:
        raise HTTPException(422, "Only changes of the same type can be merged (as in the original app).")
    try:
        p_ev, s_ev = event_engine.merge_events(primary, other, body.actor, body.note)
    except EventError as exc:
        raise HTTPException(422, str(exc)) from exc
    event_store.upsert_change_event(p_ev)
    event_store.upsert_change_event(s_ev)
    return {"primary": jsonable(_get(event_id)), "merged": jsonable(_get(body.other_event_id))}


@router.post("/{event_id}/split")
def split(event_id: str, body: SplitIn) -> dict:
    try:
        parent, child = event_engine.split_event(_get(event_id), body.detection_ids, body.actor, body.note)
    except EventError as exc:
        raise HTTPException(422, str(exc)) from exc
    event_store.upsert_change_event(parent)
    event_store.upsert_change_event(child)
    return {"parent": jsonable(_get(parent["event_id"])), "child": jsonable(_get(child["event_id"]))}


@router.post("/{event_id}/evidence/landcover")
def landcover_evidence(event_id: str, body: ActorIn) -> dict:
    """Attach io-lulc land-cover composition for the change polygon (same steps as the Streamlit button)."""
    from terramind.landcover_service import class_composition, find_item, landcover_evidence as lc_ev, read_landcover
    from terramind.raster_analysis import make_grid, roi_mask
    from terramind.stac_service import open_catalog

    ev = _get(event_id)
    ow = ev.get("onset_window") or {}
    try:
        cat = open_catalog()
        g = make_grid(ev["geometry"], 10.0, 600)
        msk = roi_mask(ev["geometry"], g)
        years_done = set()
        for when in (ow.get("after") or ev["first_observed_at"], ev["last_observed_at"]):
            item, yr = find_item(cat, ev["geometry"], int(when[:4]))
            if item is None or yr in years_done:
                continue
            years_done.add(yr)
            comp = class_composition(read_landcover(item, g), msk, g.pixel_area_m2)
            event_engine.add_evidence(ev, lc_ev(comp, yr, item.id, f"event polygon {ev['event_id']}"), body.actor)
    except Exception as exc:
        raise HTTPException(502, f"Land-cover context failed: {exc}") from exc
    event_store.upsert_change_event(ev)
    return jsonable(_get(event_id))
