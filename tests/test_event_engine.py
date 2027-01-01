import copy

import pytest

from terramind.event_engine import (AssociationConfig, EventError, add_evidence, add_hypothesis, associate, attach_detection,
                                    merge_events, new_event, process_detections, review, split_event, transition)
from terramind.geo import bbox_to_polygon

PROV = {"run_id": "RUN-TEST", "provider": "test", "collection": "synthetic"}


def det(did, box, before, after, category="vegetation_loss_signal", score=0.6):
    return {"detection_id": did, "index": "ndvi", "direction": "decrease", "change_category": category,
            "category_label": category, "geometry": bbox_to_polygon(*box), "area_ha": 10.0, "n_pixels": 1000,
            "analysis_resolution_m": 10.0, "mean_delta": -0.3, "max_abs_delta": 0.5, "threshold": 0.2,
            "before": {"item_id": f"I-{before}", "date": before}, "after": {"item_id": f"I-{after}", "date": after},
            "uncertainty_flags": [], "evidence_score": score, "score_method": "heuristic_uncalibrated_v1"}


A = (73.760, 18.640, 73.770, 18.650)
A_SHIFT = (73.762, 18.641, 73.772, 18.651)
FAR = (73.790, 18.670, 73.795, 18.675)
ADJ = (73.770, 18.640, 73.775, 18.650)


def test_create_event_has_schema_fields():
    ev = new_event(det("D1", A, "2023-01-01", "2023-06-01"), "ROI-1", "Test", PROV)
    for key in ("event_id", "schema_version", "geometry", "centroid", "affected_area_ha", "first_observed_at", "last_observed_at",
                "onset_window", "observations", "detection_records", "evidence_records", "hypotheses", "confidence",
                "uncertainty", "forecast", "review_status", "lifecycle_state", "provenance", "history"):
        assert key in ev
    assert ev["lifecycle_state"] == "candidate" and ev["review_status"] == "pending"
    assert ev["onset_window"] == {"after": "2023-01-01", "before": "2023-06-01", "note": ev["onset_window"]["note"]}
    assert ev["forecast"]["status"] == "not_available"
    assert "single_pair_support" in ev["uncertainty"]["flags"]
    assert ev["history"][0]["action"] == "CREATE"


def test_overlapping_detection_attaches_and_updates_temporal_extent():
    ev = new_event(det("D1", A, "2023-01-01", "2023-06-01"), None, "T", PROV)
    d2 = det("D2", A_SHIFT, "2023-06-01", "2023-12-01")
    decision = associate(d2, [ev])
    assert decision["action"] == "ATTACH" and decision["event_id"] == ev["event_id"]
    attach_detection(ev, d2, decision)
    assert ev["last_observed_at"] == "2023-12-01" and ev["first_observed_at"] == "2023-06-01"
    assert ev["confidence"]["supporting_observation_dates"] == 2
    assert "single_pair_support" not in ev["uncertainty"]["flags"]
    assert ev["history"][-1]["action"] == "UPDATE"


def test_far_detection_and_wrong_category_create_new_events():
    ev = new_event(det("D1", A, "2023-01-01", "2023-06-01"), None, "T", PROV)
    assert associate(det("D2", FAR, "2023-06-01", "2023-12-01"), [ev])["action"] == "CREATE"
    opposite = det("D3", A, "2023-06-01", "2023-12-01", category="vegetation_gain_signal")
    decision = associate(opposite, [ev])
    assert decision["action"] == "CREATE"
    assert decision["opposite_signal_overlaps"] == [ev["event_id"]]


def test_temporal_gap_limit():
    ev = new_event(det("D1", A, "2019-01-01", "2019-06-01"), None, "T", PROV)
    assert associate(det("D2", A, "2023-06-01", "2023-12-01"), [ev], AssociationConfig(max_gap_days=400))["action"] == "CREATE"


def test_adjacent_expansion_attaches():
    ev = new_event(det("D1", A, "2023-01-01", "2023-06-01"), None, "T", PROV)
    big = det("D2", ADJ, "2023-06-01", "2023-12-01")
    decision = associate(big, [ev], AssociationConfig(max_extent_m=5000))
    assert decision["action"] == "ATTACH"
    assert decision["candidates"][0]["spatial_relation"] == "adjacent_expansion"
    assert associate(big, [ev], AssociationConfig(method="rules"))["action"] == "ATTACH"  # rules of v0.6.0
    # Two patches of 1 km each would make an event wider than the 1,500 m limit, which stops chains across a whole city.
    decision = associate(big, [ev])
    assert decision["action"] == "CREATE" and "larger than 1500 m" in decision["reason"]


def test_a_growing_site_stays_one_event():
    ev = new_event(det("D1", (73.760, 18.640, 73.762, 18.642), "2023-01-01", "2023-06-01"), None, "T", PROV)
    assert associate(det("D2", (73.762, 18.640, 73.764, 18.642), "2023-06-01", "2023-12-01"), [ev])["action"] == "ATTACH"
    assert associate(det("D3", (73.790, 18.640, 73.792, 18.642), "2023-06-01", "2023-12-01"), [ev])["action"] == "CREATE"


def test_ambiguous_association_is_flagged():
    e1 = new_event(det("D1", (73.760, 18.640, 73.770, 18.650), "2023-01-01", "2023-06-01"), None, "T", PROV)
    e2 = new_event(det("D2", (73.770, 18.640, 73.780, 18.650), "2023-01-01", "2023-06-01"), None, "T", PROV)
    bridge = det("D3", (73.765, 18.640, 73.775, 18.650), "2023-06-01", "2023-12-01")
    decision = associate(bridge, [e1, e2])
    assert decision["action"] == "ATTACH" and decision["ambiguous"] is True
    target = e1 if decision["event_id"] == e1["event_id"] else e2
    attach_detection(target, bridge, decision)
    assert target["uncertainty"]["association_ambiguity"] is True


def test_process_detections_chronological_and_opposite_note():
    dets = [det("D2", A_SHIFT, "2023-06-01", "2023-12-01"), det("D1", A, "2023-01-01", "2023-06-01"),
            det("D3", A, "2023-12-01", "2024-06-01", category="vegetation_gain_signal")]
    res = process_detections(dets, [], roi_id="R", roi_name="T", provenance=PROV)
    assert len(res["created"]) == 2
    loss = next(e for e in res["events"].values() if e["change_category"] == "vegetation_loss_signal")
    assert len(loss["detection_records"]) == 2
    assert loss["related"] and loss["related"][0]["relation"] == "opposite_signal_overlap"


def test_lifecycle_transitions():
    ev = new_event(det("D1", A, "2023-01-01", "2023-06-01"), None, "T", PROV)
    transition(ev, "analyzing", "me", "looking")
    transition(ev, "verified")
    transition(ev, "escalated")
    with pytest.raises(EventError):
        transition(ev, "candidate")
    transition(ev, "resolved")
    assert ev["history"][-1]["action"] == "RESOLVE"
    transition(ev, "monitoring")  # re-open
    review(ev, "confirmed", "me")
    assert ev["review_status"] == "confirmed"
    with pytest.raises(EventError):
        review(ev, "maybe")


def test_merge_and_split():
    e1 = new_event(det("D1", A, "2023-01-01", "2023-06-01"), None, "T", PROV)
    e2 = new_event(det("D2", FAR, "2023-06-01", "2023-12-01"), None, "T", PROV)
    p, s = merge_events(e1, e2)
    assert len(p["detection_records"]) == 2 and s["lifecycle_state"] == "resolved"
    assert s["related"][-1] == {"event_id": p["event_id"], "relation": "merged_into"}
    parent, child = split_event(copy.deepcopy(p), ["D2"])
    assert [d["detection_id"] for d in child["detection_records"]] == ["D2"]
    assert [d["detection_id"] for d in parent["detection_records"]] == ["D1"]
    last = parent["history"][-1]
    assert (last["action"], last["details"]["new_event_id"], last["details"]["detection_ids"]) == ("SPLIT", child["event_id"], ["D2"])
    with pytest.raises(EventError):
        split_event(parent, ["D1"])
    other_cat = new_event(det("D9", A, "2023-01-01", "2023-06-01", category="water_increase_signal"), None, "T", PROV)
    with pytest.raises(EventError):
        merge_events(parent, other_cat)


def test_evidence_and_hypotheses():
    ev = new_event(det("D1", A, "2023-01-01", "2023-06-01"), None, "T", PROV)
    add_hypothesis(ev, "Construction site clearing")
    assert ev["hypotheses"][0]["status"] == "unknown"
    with pytest.raises(EventError):
        add_evidence(ev, {"kind": "x"})
    add_evidence(ev, {"kind": "land_cover_composition", "source": "test", "stance": "context"})
    assert ev["evidence_records"][0]["evidence_id"].startswith("EVD-")
