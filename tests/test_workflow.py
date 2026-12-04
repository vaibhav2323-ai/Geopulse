"""End-to-end workflow on synthetic local rasters (software logic only)."""
from datetime import date

from synthetic import local_loader, local_same_day, make_scene, roi_geometry
from terramind.reporting import build_html_report, run_bundle
from terramind.workflow import InvestigationParams, run_investigation, validate


def _found(obs):
    return {"observations": obs, "removed": [], "catalogue_count": len(obs), "truncated": False, "gaps_quarter": []}


def test_end_to_end_events_persist_across_runs(tmp_path, temp_db):
    roi = roi_geometry()
    o1 = make_scene(tmp_path, "S1", "2023-01-10T05:30:00", [])
    o2 = make_scene(tmp_path, "S2", "2024-01-12T05:30:00", [(60, 100, 60, 100)])
    p = InvestigationParams("Synthetic", roi, date(2023, 1, 1), date(2024, 2, 1), strategy="all", extra_indices=["ndbi"])
    r1 = run_investigation(p, discovered=_found([o1, o2]), item_loader=local_loader, same_day_loader=local_same_day)
    assert len(r1["association"]["created"]) == 1
    ev_id = r1["association"]["created"][0]

    # A later run with a new observation where the cleared area expanded must UPDATE the same event.
    o3 = make_scene(tmp_path, "S3", "2025-01-15T05:30:00", [(60, 120, 60, 120)])
    p2 = InvestigationParams("Synthetic", roi, date(2024, 1, 1), date(2025, 2, 1), strategy="all")
    r2 = run_investigation(p2, discovered=_found([o2, o3]), item_loader=local_loader, same_day_loader=local_same_day)
    assert r2["association"]["created"] == []
    assert r2["association"]["updated"] == [ev_id]
    stored = temp_db.get_change_event(ev_id)
    assert stored["first_observed_at"] == "2024-01-12" and stored["last_observed_at"] == "2025-01-15"
    assert [h["action"] for h in stored["history"]] == ["CREATE", "UPDATE"]
    assert len(temp_db.list_runs()) == 2
    # NDBI rises where vegetation was cleared in the synthetic scene
    assert r1["time_series"][1]["ndbi_median"] is not None

    html = build_html_report(roi={"name": "Synthetic", "area_km2": 1.0, "start": "2023-01-01", "end": "2025-02-01"},
                             params=p.to_dict(), search_summary={"catalogue_count": 2, "unique": 2, "processed": 2, "gaps": []},
                             observations=[o.summary() for o in r1["chosen"]], time_series=r1["time_series"], pairs=r1["pairs"],
                             events=[stored], images={}, run_id=r1["run_id"])
    for section in ("Observation coverage", "Pairwise change analysis", "Change Events", "Limitations", ev_id):
        assert section in html
    bundle = run_bundle(run_id=r1["run_id"], pairs=r1["pairs"], events=[stored])
    assert "arrays" not in bundle and ev_id in bundle


def test_validation_messages(akurdi):
    p = InvestigationParams("x", akurdi, date(2024, 1, 1), date(2023, 1, 1), index="mndwi", sensor="sentinel-2-l2a")
    assert any("End date" in e for e in validate(p))
    big = {"type": "Polygon", "coordinates": [[[70, 15], [75, 15], [75, 20], [70, 20], [70, 15]]]}
    assert any("exceeds" in e for e in validate(InvestigationParams("x", big, date(2022, 1, 1), date(2023, 1, 1))))
