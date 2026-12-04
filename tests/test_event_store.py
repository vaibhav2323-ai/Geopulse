from terramind.event_engine import new_event, transition
from terramind.geo import bbox_to_polygon
from test_event_engine import A, FAR, PROV, det


def test_upsert_get_list_and_history(temp_db):
    store = temp_db
    ev = new_event(det("D1", A, "2023-01-01", "2023-06-01"), "ROI-1", "Test", PROV)
    store.upsert_change_event(ev)
    store.upsert_change_event(ev)  # idempotent; history not duplicated
    got = store.get_change_event(ev["event_id"])
    assert got["event_id"] == ev["event_id"] and got["schema_version"] == "1.0"
    assert [h["action"] for h in got["history"]] == ["CREATE"]
    transition(got, "analyzing", "tester", "check")
    store.upsert_change_event(got)
    again = store.get_change_event(ev["event_id"])
    assert again["lifecycle_state"] == "analyzing"
    assert [h["action"] for h in again["history"]] == ["CREATE", "TRANSITION"]
    assert len(store.list_change_events(roi_id="ROI-1")) == 1
    assert len(store.list_change_events(state="candidate")) == 0
    far = new_event(det("D2", FAR, "2023-01-01", "2023-06-01"), "ROI-2", "Other", PROV)
    store.upsert_change_event(far)
    in_box = store.list_change_events(bbox=(73.755, 18.635, 73.775, 18.655))
    assert [e["event_id"] for e in in_box] == [ev["event_id"]]
    gj = store.events_to_geojson(store.list_change_events())
    assert gj["type"] == "FeatureCollection" and len(gj["features"]) == 2


def test_rois_runs_and_legacy_coexist(temp_db):
    store = temp_db
    g = bbox_to_polygon(73.75, 18.63, 73.80, 18.68)
    rid = store.save_roi("Akurdi", g, watch=True, collection="sentinel-2-l2a", max_cloud=20)
    assert store.find_roi_by_geometry(g)["roi_id"] == rid
    store.mark_roi_checked(rid, "2026-11-24T05:31:49Z")
    roi = store.list_rois(watch_only=True)[0]
    assert roi["last_seen_acquisition"].startswith("2026-11-24") and roi["watch"] is True
    store.save_run("RUN-1", rid, {"a": 1}, [{"item_id": "x"}], {"events_created": 0})
    assert store.list_runs(rid)[0]["summary"]["events_created"] == 0
    legacy_id = store.save_event({
        "roi_name": "L", "roi_geometry": "{}", "period_start": "2022-01-01", "period_end": "2022-12-31",
        "before_item_id": "b", "after_item_id": "a", "before_observation_date": "2022-01-05", "after_observation_date": "2022-12-01",
        "before_cloud_pct": 1.0, "after_cloud_pct": 2.0, "signal_threshold": 0.2, "analysis_mode": "live_sentinel2",
        "changed_pixel_pct": 1.0, "estimated_area_ha": 0.1, "mean_abs_ndvi_change": 0.05, "assessment_note": "n", "status": "Candidate",
    })
    assert store.list_events()[0]["event_id"] == legacy_id
