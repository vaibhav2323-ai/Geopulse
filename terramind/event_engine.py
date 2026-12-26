"""Change Event Engine: persistent spatio-temporal events built from detections.

Operations: CREATE, UPDATE (attach detection), MERGE, SPLIT, lifecycle TRANSITION
(Candidate -> Analyzing -> Verified -> Monitoring -> Escalated -> Resolved), REVIEW.

Association is explicit and logged: a detection is attached to an existing event only
when category, spatial overlap and temporal gap criteria all pass. Ambiguous matches
are flagged, never silently merged. Event documents follow schema `EVENT_SCHEMA_VERSION`.
"""
from __future__ import annotations

from copy import deepcopy
from dataclasses import asdict, dataclass
from datetime import date, datetime, timezone
import json
import math
from pathlib import Path
from typing import Any
import uuid

from . import EVENT_SCHEMA_VERSION, __version__
from .geo import (
    area_ha,
    centroid_distance_m,
    bounds_overlap,
    geometry_distance_m,
    geometry_iou,
    overlap_fraction_of_smaller,
    pair_metrics,
    quick_bounds,
    roi_bounds,
    roi_centroid,
    union_geometries,
)
from .sensors import SIGNAL_LABELS, signals_compatible

LIFECYCLE_STATES = ["candidate", "analyzing", "verified", "monitoring", "escalated", "resolved"]
REVIEW_STATUSES = ["pending", "confirmed", "rejected", "needs_more_evidence"]
ALLOWED_TRANSITIONS: dict[str, set[str]] = {
    "candidate": {"analyzing", "monitoring", "resolved"},
    "analyzing": {"candidate", "verified", "monitoring", "resolved"},
    "verified": {"monitoring", "escalated", "resolved"},
    "monitoring": {"verified", "escalated", "resolved"},
    "escalated": {"verified", "monitoring", "resolved"},
    "resolved": {"monitoring"},  # re-open
}


class EventError(ValueError):
    pass


def _load_link_model() -> dict[str, Any]:
    """Coefficients written by experiments/platform/event_linking.py (fitted on validation areas only)."""
    return json.loads((Path(__file__).parent / "models_store" / "link_model.json").read_text(encoding="utf-8"))


LINK_MODEL = _load_link_model()


@dataclass
class AssociationConfig:
    min_iou: float = 0.10
    min_overlap_of_smaller: float = 0.50
    max_gap_days: int = 400
    ambiguity_margin: float = 0.10
    adjacency_m: float = 25.0      # detections touching an event within this distance count as expansion
    simplify_m: float = 0.0
    # v1.0 engine ("confidence"): link probability from a small logistic model fitted on human-labelled building tracks,
    # plus automatic merge and demerge. "rules" reproduces v0.6.0 exactly.
    method: str = "confidence"
    min_link_confidence: float = LINK_MODEL["threshold"]
    search_m: float = LINK_MODEL["search_m"]
    auto_merge: bool = LINK_MODEL.get("auto_merge", True)
    merge_confidence: float = LINK_MODEL["merge_threshold"]
    max_extent_m: float = LINK_MODEL["max_extent_m"]   # a link that is not an overlap may not stretch an event beyond this
    auto_demerge: bool = True


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _history(action: str, actor: str = "system", **details: Any) -> dict:
    return {"at": _now(), "action": action, "actor": actor, "details": details}


def _gap_days(a: str, b: str) -> int:
    return abs((date.fromisoformat(b[:10]) - date.fromisoformat(a[:10])).days)


def _refresh_geometry(event: dict, cfg: AssociationConfig | None = None, added: dict | None = None) -> None:
    geoms = [d["geometry"] for d in event["detection_records"]]
    if added is not None and event.get("geometry"):
        geoms = [event["geometry"], added]  # same outline as the union of all records, without redoing the old ones
    if not geoms:
        return
    merged = union_geometries(geoms, simplify_m=(cfg.simplify_m if cfg else 0.0))
    event["geometry"] = merged
    lon, lat = roi_centroid(merged)
    event["centroid"] = {"type": "Point", "coordinates": [round(lon, 6), round(lat, 6)]}
    event["bbox"] = [round(v, 6) for v in roi_bounds(merged)]
    event["affected_area_ha"] = round(area_ha(merged), 4)


def _refresh_temporal(event: dict) -> None:
    dets = event["detection_records"]
    if not dets:
        return
    afters = sorted(d["after"]["date"] for d in dets)
    first = min(dets, key=lambda d: d["after"]["date"])
    event["first_observed_at"] = afters[0]
    event["last_observed_at"] = afters[-1]
    # The change happened after the earlier image and before/at the later image of the first detection.
    event["onset_window"] = {"after": first["before"]["date"], "before": first["after"]["date"],
                             "note": "Satellite observations bound the onset; they do not date it exactly."}
    seen = {}
    for d in dets:
        for role in ("before", "after"):
            o = d[role]
            seen.setdefault(o["item_id"], {**o})
    event["observations"] = sorted(seen.values(), key=lambda o: o["date"])


def _refresh_confidence(event: dict) -> None:
    dets = event["detection_records"]
    scores = [d.get("evidence_score", 0.0) for d in dets]
    support = len({d["after"]["date"] for d in dets})
    base = max(scores) if scores else 0.0
    persistence_bonus = min(0.15, 0.05 * (support - 1))
    flags = sorted({f for d in dets for f in d.get("uncertainty_flags", [])})
    event["confidence"] = {
        "evidence_score": round(min(1.0, base + persistence_bonus), 3),
        "method": "heuristic_uncalibrated_v1 (max detection score + persistence bonus); not a probability",
        "supporting_detections": len(dets),
        "supporting_observation_dates": support,
        "detectors": sorted({d.get("detector", "index-threshold-v1") for d in dets}),
    }
    unc = event.setdefault("uncertainty", {})
    unc["flags"] = flags
    unc.setdefault("notes", [])
    if support == 1 and "single_pair_support" not in unc["flags"]:
        unc["flags"].append("single_pair_support")


def new_event(detection: dict, roi_id: str | None, roi_name: str, provenance: dict) -> dict:
    """CREATE a Change Event from its first detection."""
    event = {
        "event_id": "TM-" + uuid.uuid4().hex[:10].upper(),
        "schema_version": EVENT_SCHEMA_VERSION,
        "roi_id": roi_id,
        "roi_name": roi_name,
        "geometry": None,
        "centroid": None,
        "bbox": None,
        "affected_area_ha": None,
        "first_observed_at": None,
        "last_observed_at": None,
        "onset_window": None,
        "event_type": "candidate_change",
        "change_category": detection["change_category"],
        "category_label": SIGNAL_LABELS.get(detection["change_category"], detection["change_category"]),
        "index": detection["index"],
        "semantic_states": {"before": None, "after": None, "status": "not_established"},
        "observations": [],
        "detection_records": [deepcopy(detection)],
        "evidence_records": [],
        "hypotheses": [],
        "related": [],
        "confidence": {},
        "uncertainty": {"flags": [], "notes": [], "association_ambiguity": False},
        "forecast": {"status": "not_available", "reason": "insufficient event history; no validated forecasting model"},
        "review_status": "pending",
        "lifecycle_state": "candidate",
        "provenance": {**provenance, "software_version": __version__, "created_at": _now()},
        "created_at": _now(),
        "updated_at": _now(),
        "history": [_history("CREATE", detection_id=detection["detection_id"], run_id=provenance.get("run_id"))],
    }
    _refresh_geometry(event)
    _refresh_temporal(event)
    _refresh_confidence(event)
    return event


def score_candidates(detection: dict, events: list[dict], cfg: AssociationConfig) -> list[dict]:
    """Evaluate every candidate event against a detection; return per-event criteria."""
    rows = []
    for ev in events:
        if ev.get("lifecycle_state") == "resolved" or not ev.get("geometry"):
            continue
        if not bounds_overlap(ev["geometry"], detection["geometry"], cfg.adjacency_m * 2):
            continue  # cannot overlap or be adjacent: skip the expensive geometry tests
        compatible = signals_compatible(ev["change_category"], detection["change_category"])
        gap = _gap_days(ev["last_observed_at"], detection["after"]["date"])
        iou = geometry_iou(ev["geometry"], detection["geometry"])
        overlap = overlap_fraction_of_smaller(ev["geometry"], detection["geometry"]) if iou > 0 else 0.0
        overlap_ok = iou >= cfg.min_iou or overlap >= cfg.min_overlap_of_smaller
        distance = 0.0 if iou > 0 else geometry_distance_m(ev["geometry"], detection["geometry"])
        adjacent = (not overlap_ok) and distance <= cfg.adjacency_m
        spatial_ok = overlap_ok or adjacent
        temporal_ok = gap <= cfg.max_gap_days
        spatial_term = max(iou, 0.8 * overlap) if overlap_ok else (0.3 if adjacent else 0.0)
        score = (0.6 * spatial_term + 0.4 * max(0.0, 1 - gap / max(cfg.max_gap_days, 1))) if (spatial_ok and temporal_ok) else 0.0
        rows.append({
            "event_id": ev["event_id"],
            "category_compatible": compatible,
            "iou": round(iou, 4),
            "overlap_of_smaller": round(overlap, 4),
            "centroid_distance_m": round(centroid_distance_m(ev["geometry"], detection["geometry"]), 1) if iou > 0 or overlap > 0 else None,
            "gap_days": gap,
            "edge_distance_m": round(distance, 1),
            "spatial_relation": "overlap" if overlap_ok else ("adjacent_expansion" if adjacent else "separate"),
            "spatial_ok": spatial_ok,
            "temporal_ok": temporal_ok,
            "score": round(score, 4) if compatible else 0.0,
        })
    rows.sort(key=lambda r: r["score"], reverse=True)
    return rows


LINK_FEATURES = ["iou", "overlap_of_smaller", "log_distance", "gap_years", "log_area_ratio", "same_signal"]


def link_features(event: dict, detection: dict, iou: float, overlap: float, distance: float, gap: int) -> list[float]:
    """What the link model sees. Distance is to the event outline; areas are in hectares."""
    ea, da = max(event.get("affected_area_ha") or 0.0, 1e-3), max(detection.get("area_ha") or 0.0, 1e-3)
    return [iou, overlap, math.log1p(distance / 10.0), gap / 365.25, abs(math.log(ea / da)), float(event["change_category"] == detection["change_category"])]


def link_probability(features: list[float], model: dict[str, Any] | None = None) -> float:
    m = model or LINK_MODEL
    z = m["intercept"] + sum(c * f for c, f in zip(m["coef"], features))
    return 1.0 / (1.0 + math.exp(-max(-30.0, min(30.0, z))))


def _extent_m(geoms: list[dict]) -> float:
    b = [roi_bounds(g) for g in geoms]
    w, s_, e, n = min(x[0] for x in b), min(x[1] for x in b), max(x[2] for x in b), max(x[3] for x in b)
    return math.hypot((e - w) * 111_320 * math.cos(math.radians((s_ + n) / 2)), (n - s_) * 110_570)


def _score_confidence(detection: dict, events: list[dict], cfg: AssociationConfig) -> list[dict]:
    rows = []
    w, s, e, n = quick_bounds(detection["geometry"])
    m = cfg.search_m / 100_000.0  # generous degrees; exact tests follow
    m_lon = m / max(0.05, math.cos(math.radians((s + n) / 2)))
    for ev in events:
        if ev.get("lifecycle_state") == "resolved" or not ev.get("geometry"):
            continue
        b = ev["bbox"]
        if b[2] + m_lon < w or e + m_lon < b[0] or b[3] + m < s or n + m < b[1]:
            continue
        compatible = signals_compatible(ev["change_category"], detection["change_category"])
        gap = _gap_days(ev["last_observed_at"], detection["after"]["date"])
        iou, overlap, distance = pair_metrics(ev["geometry"], detection["geometry"])
        p = link_probability(link_features(ev, detection, iou, overlap, distance, gap))
        spatial_ok = iou > 0 or distance <= cfg.search_m
        stretched = iou == 0 and _extent_m([ev["geometry"], detection["geometry"]]) > cfg.max_extent_m
        temporal_ok = gap <= cfg.max_gap_days
        ok = compatible and spatial_ok and temporal_ok and not stretched and p >= cfg.min_link_confidence
        rows.append({"event_id": ev["event_id"], "category_compatible": compatible, "iou": round(iou, 4), "overlap_of_smaller": round(overlap, 4),
                     "centroid_distance_m": round(centroid_distance_m(ev["geometry"], detection["geometry"]), 1) if iou > 0 else None,
                     "gap_days": gap, "edge_distance_m": round(distance, 1),
                     "spatial_relation": "overlap" if iou > 0 else ("adjacent_expansion" if spatial_ok else "separate"),
                     "spatial_ok": spatial_ok, "temporal_ok": temporal_ok, "extent_ok": not stretched,
                     "link_confidence": round(p, 4), "score": round(p, 4) if ok else 0.0})
    rows.sort(key=lambda r: r["score"], reverse=True)
    return rows


def associate(detection: dict, events: list[dict], cfg: AssociationConfig | None = None) -> dict:
    """Decide CREATE vs ATTACH for one detection. Returns a decision record (logged in provenance)."""
    cfg = cfg or AssociationConfig()
    rows = _score_confidence(detection, events, cfg) if cfg.method == "confidence" else score_candidates(detection, events, cfg)
    matches = [r for r in rows if r["score"] > 0 and r["category_compatible"]]
    by_id = {e["event_id"]: e for e in events}
    # Only a reversed direction of the same index is an opposite signal; other detectors simply measure something else.
    opposite = [r for r in rows if not r["category_compatible"] and by_id[r["event_id"]].get("index") == detection["index"] and r["spatial_ok"] and r["temporal_ok"]]
    decision: dict[str, Any] = {"detection_id": detection["detection_id"], "candidates": rows[:5],
                                "opposite_signal_overlaps": [r["event_id"] for r in opposite]}
    if not matches:
        too_large = [r for r in rows if r.get("extent_ok") is False and r["category_compatible"] and (r.get("link_confidence") or 0) >= cfg.min_link_confidence]
        decision.update(action="CREATE", event_id=None, ambiguous=False,
                        reason=f"the joined event would be larger than {cfg.max_extent_m:g} m across" if too_large else "no existing event passed category + spatial + temporal criteria")
        return decision
    best = matches[0]
    ambiguous = len(matches) > 1 and (best["score"] - matches[1]["score"]) <= cfg.ambiguity_margin
    decision.update(action="ATTACH", event_id=best["event_id"], ambiguous=ambiguous,
                    merge_candidates=[m["event_id"] for m in matches[1:] if ambiguous],
                    link_confidence=best.get("link_confidence"),
                    reason=f"best match score {best['score']} ({best['spatial_relation']}; IoU {best['iou']}, overlap {best['overlap_of_smaller']}, gap {best['gap_days']} d)")
    return decision


def attach_detection(event: dict, detection: dict, decision: dict | None = None, cfg: AssociationConfig | None = None) -> dict:
    """UPDATE: attach a detection to an existing event and refresh derived fields."""
    if any(d["detection_id"] == detection["detection_id"] for d in event["detection_records"]):
        return event
    det = deepcopy(detection)
    if decision:
        det["association"] = {k: decision.get(k) for k in ("action", "reason", "ambiguous", "merge_candidates", "link_confidence")}
    event["detection_records"].append(det)
    _refresh_geometry(event, cfg, det["geometry"])
    _refresh_temporal(event)
    _refresh_confidence(event)
    if decision and decision.get("ambiguous"):
        event["uncertainty"]["association_ambiguity"] = True
        event["uncertainty"]["notes"].append(
            f"Detection {det['detection_id']} also matched {', '.join(decision.get('merge_candidates', []))}; review for possible MERGE.")
    # A monitored/verified event that receives new supporting evidence stays in its state; a resolved
    # event is never auto-updated (resolved events are excluded from association).
    event["updated_at"] = _now()
    event["history"].append(_history("UPDATE", detection_id=det["detection_id"], reason=(decision or {}).get("reason")))
    return event


DUPLICATE_MIN_IOU = 0.9


def find_duplicate(detection: dict, events: list[dict]) -> tuple[str, str, float] | None:
    """An existing detection from the SAME image pair, index and direction with nearly the same footprint.

    Detection IDs are random per run, so without this check re-running an investigation over the same
    images would attach the same patch again and inflate supporting-detection counts and evidence scores.
    """
    key = (detection["before"]["item_id"], detection["after"]["item_id"], detection["index"], detection["direction"])
    w, s, e, n = quick_bounds(detection["geometry"])
    for ev in events:
        b = ev.get("bbox")
        if b and (b[2] + 1e-6 < w or e + 1e-6 < b[0] or b[3] + 1e-6 < s or n + 1e-6 < b[1]):
            continue
        for d in ev.get("detection_records", []):
            if (d["before"]["item_id"], d["after"]["item_id"], d["index"], d["direction"]) != key:
                continue
            iou = geometry_iou(d["geometry"], detection["geometry"])
            if iou >= DUPLICATE_MIN_IOU:
                return ev["event_id"], d["detection_id"], round(iou, 4)
    return None


def process_detections(
    detections: list[dict],
    existing_events: list[dict],
    *,
    roi_id: str | None,
    roi_name: str,
    provenance: dict,
    cfg: AssociationConfig | None = None,
) -> dict[str, Any]:
    """Associate detections (in chronological order) with existing + newly created events."""
    cfg = cfg or AssociationConfig()
    events = {e["event_id"]: e for e in existing_events}
    created, updated, decisions = [], set(), []
    merges, demerges, absorbed = [], [], []
    for det in sorted(detections, key=lambda d: (d["after"]["date"], -d["area_ha"])):
        dup = find_duplicate(det, list(events.values()))
        if dup is not None:
            # v0.5.0: re-running an analysis over the same two images must not count the same patch twice.
            decisions.append({"detection_id": det["detection_id"], "candidates": [], "action": "DUPLICATE", "event_id": dup[0],
                              "ambiguous": False, "reason": f"same image pair, index and direction as {dup[1]} (IoU {dup[2]}); not re-counted"})
            continue
        decision = associate(det, list(events.values()), cfg)
        if decision["action"] == "CREATE":
            ev = new_event(det, roi_id, roi_name, provenance)
            events[ev["event_id"]] = ev
            created.append(ev["event_id"])
            decision["event_id"] = ev["event_id"]
        else:
            attach_detection(events[decision["event_id"]], det, decision, cfg)
            if decision["event_id"] not in created:
                updated.add(decision["event_id"])
            if cfg.method == "confidence" and cfg.auto_merge:
                # The new patch joins two events that were separate so far (typical for a site that fills up).
                for r in decision["candidates"][1:]:
                    other = events.get(r["event_id"])
                    main = events[decision["event_id"]]
                    if (other is None or other["event_id"] == main["event_id"] or r["score"] < cfg.merge_confidence or r["iou"] <= 0
                            or other["change_category"] != main["change_category"] or other["review_status"] in ("confirmed", "rejected")):
                        continue  # events an analyst has judged are never merged automatically
                    merge_events(main, other, actor="system", note=f"detection {det['detection_id']} overlaps both (link confidence {r['score']})")
                    merges.append({"into": main["event_id"], "merged": other["event_id"], "detection_id": det["detection_id"]})
                    if other["event_id"] in created:
                        created.remove(other["event_id"])
                        absorbed.append(other["event_id"])
                    else:
                        updated.add(other["event_id"])
        for other_id in decision.get("opposite_signal_overlaps", []):
            other = events.get(other_id)
            target = events[decision["event_id"]]
            if other is not None:
                rel = {"event_id": target["event_id"], "relation": "opposite_signal_overlap", "detection_id": det["detection_id"]}
                if rel not in other["related"]:
                    other["related"].append(rel)
                    other["uncertainty"]["notes"].append(
                        f"Opposite-direction signal {det['change_category']} overlaps this event on {det['after']['date']} (possible reversal, seasonal effect or noise).")
                    if other_id not in created:
                        updated.add(other_id)
        decisions.append(decision)
    if cfg.method == "confidence" and cfg.auto_demerge:
        for eid in [*created, *sorted(updated)]:
            for child in demerge_if_separate(events[eid], cfg):
                events[child["event_id"]] = child
                created.append(child["event_id"])
                demerges.append({"from": eid, "new": child["event_id"]})
    for eid in absorbed:  # created and merged within this run: keep only the merged event
        events.pop(eid, None)
    # v0.7.0: "updated" only lists events that existed before this run (including ones that merely received an
    # opposite-signal note). "linked" lists the detections that were really attached to an existing or new event.
    linked = [d["detection_id"] for d in decisions if d["action"] == "ATTACH"]
    return {"events": events, "created": created, "updated": sorted(updated), "linked": linked, "decisions": decisions,
            "merges": merges, "demerges": demerges}


def transition(event: dict, new_state: str, actor: str = "analyst", note: str = "") -> dict:
    current = event["lifecycle_state"]
    if new_state not in LIFECYCLE_STATES:
        raise EventError(f"Unknown lifecycle state '{new_state}'.")
    if new_state == current:
        return event
    if new_state not in ALLOWED_TRANSITIONS[current]:
        raise EventError(f"Transition {current} -> {new_state} is not allowed. Allowed: {sorted(ALLOWED_TRANSITIONS[current])}")
    event["lifecycle_state"] = new_state
    event["updated_at"] = _now()
    action = "RESOLVE" if new_state == "resolved" else ("ESCALATE" if new_state == "escalated" else "TRANSITION")
    event["history"].append(_history(action, actor, **{"from": current, "to": new_state, "note": note}))
    return event


def review(event: dict, status: str, actor: str = "analyst", note: str = "") -> dict:
    if status not in REVIEW_STATUSES:
        raise EventError(f"Unknown review status '{status}'.")
    previous = event["review_status"]
    event["review_status"] = status
    event["updated_at"] = _now()
    event["history"].append(_history("REVIEW", actor, **{"from": previous, "to": status, "note": note}))
    return event


def merge_events(primary: dict, secondary: dict, actor: str = "analyst", note: str = "") -> tuple[dict, dict]:
    """MERGE secondary into primary. Secondary is resolved with a pointer to primary (kept for audit)."""
    if primary["event_id"] == secondary["event_id"]:
        raise EventError("Cannot merge an event with itself.")
    if primary["change_category"] != secondary["change_category"]:
        raise EventError("Events with different change categories cannot be merged.")
    existing = {d["detection_id"] for d in primary["detection_records"]}
    for det in secondary["detection_records"]:
        if det["detection_id"] not in existing:
            primary["detection_records"].append(deepcopy(det))
    _refresh_geometry(primary)
    _refresh_temporal(primary)
    _refresh_confidence(primary)
    primary["updated_at"] = _now()
    primary["history"].append(_history("MERGE", actor, merged_event_id=secondary["event_id"], note=note))
    secondary["lifecycle_state"] = "resolved"
    secondary["related"].append({"event_id": primary["event_id"], "relation": "merged_into"})
    secondary["updated_at"] = _now()
    secondary["history"].append(_history("MERGED_INTO", actor, target_event_id=primary["event_id"], note=note))
    return primary, secondary


def split_event(event: dict, detection_ids: list[str], actor: str = "analyst", note: str = "") -> tuple[dict, dict]:
    """SPLIT: move the given detections into a new event."""
    move = [d for d in event["detection_records"] if d["detection_id"] in set(detection_ids)]
    keep = [d for d in event["detection_records"] if d["detection_id"] not in set(detection_ids)]
    if not move or not keep:
        raise EventError("Split must move at least one detection and keep at least one.")
    event["detection_records"] = keep
    _refresh_geometry(event)
    _refresh_temporal(event)
    _refresh_confidence(event)
    child = new_event(move[0], event["roi_id"], event["roi_name"], {**event["provenance"], "split_from": event["event_id"]})
    for det in move[1:]:
        attach_detection(child, det)
    child["related"].append({"event_id": event["event_id"], "relation": "split_from"})
    event["related"].append({"event_id": child["event_id"], "relation": "split_into"})
    event["updated_at"] = _now()
    event["history"].append(_history("SPLIT", actor, new_event_id=child["event_id"], detection_ids=detection_ids, note=note))
    return event, child


def demerge_if_separate(event: dict, cfg: AssociationConfig) -> list[dict]:
    """Demerge: if the detections of an event form groups that never come within the search distance of each other, every
    group but the largest becomes its own event. Events an analyst has judged are left alone."""
    dets = event["detection_records"]
    if len(dets) < 2 or event["lifecycle_state"] == "resolved" or event["review_status"] in ("confirmed", "rejected"):
        return []
    from .geo import geometry_distance_m as dist

    if len(dets) == 2 and dets[0]["geometry"] == dets[1]["geometry"]:
        return []
    group = list(range(len(dets)))
    for i in range(len(dets)):
        for j in range(i):
            if group[i] != group[j] and bounds_overlap(dets[i]["geometry"], dets[j]["geometry"], cfg.search_m) and dist(dets[i]["geometry"], dets[j]["geometry"]) <= cfg.search_m:
                gi, gj = group[i], group[j]
                group = [gj if g == gi else g for g in group]
    sizes: dict[int, float] = {}
    for g, d in zip(group, dets):
        sizes[g] = sizes.get(g, 0.0) + d["area_ha"]
    if len(sizes) == 1:
        return []
    keep = max(sizes, key=sizes.get)
    out = []
    for g in sizes:
        if g != keep:
            _, child = split_event(event, [d["detection_id"] for d, k in zip(dets, group) if k == g], actor="system",
                                   note=f"automatic demerge: parts are more than {cfg.search_m:.0f} m apart")
            out.append(child)
    return out


def add_note(event: dict, text: str, actor: str = "analyst") -> dict:
    event["history"].append(_history("NOTE", actor, note=text))
    event["updated_at"] = _now()
    return event


def add_hypothesis(event: dict, statement: str, actor: str = "analyst") -> dict:
    """Record a candidate explanation. Status starts 'unknown' until evidence is attached."""
    hyp = {"hypothesis_id": "HYP-" + uuid.uuid4().hex[:8].upper(), "statement": statement, "status": "unknown",
           "supporting_evidence": [], "contradicting_evidence": [], "created_by": actor, "created_at": _now()}
    event["hypotheses"].append(hyp)
    event["history"].append(_history("ADD_HYPOTHESIS", actor, hypothesis_id=hyp["hypothesis_id"]))
    event["updated_at"] = _now()
    return event


def add_evidence(event: dict, evidence: dict, actor: str = "system") -> dict:
    """Attach a contextual evidence record (e.g. land-cover composition, OSM road statistics).

    Evidence must carry `source`, `kind` and `retrieved_at`; it is context, not ground truth."""
    for key in ("source", "kind"):
        if key not in evidence:
            raise EventError(f"Evidence record must include '{key}'.")
    record = {"evidence_id": "EVD-" + uuid.uuid4().hex[:8].upper(), "retrieved_at": _now(), **evidence}
    event["evidence_records"].append(record)
    event["history"].append(_history("ADD_EVIDENCE", actor, evidence_id=record["evidence_id"], kind=evidence["kind"]))
    event["updated_at"] = _now()
    return event


def config_dict(cfg: AssociationConfig) -> dict:
    return asdict(cfg)
