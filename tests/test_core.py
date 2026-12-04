import numpy as np
from rasterio.crs import CRS
from rasterio.transform import from_origin

from terramind.raster_analysis import Grid, compare_scenes


def test_compare_scenes_reports_changed_pixels_and_area():
    before_ndvi = np.full((10, 10), 0.2, dtype=np.float32)
    after_ndvi = before_ndvi.copy()
    after_ndvi[:5, :5] = 0.6
    valid = np.ones((10, 10), dtype=bool)
    before = {"ndvi": before_ndvi, "valid": valid}
    after = {"ndvi": after_ndvi, "valid": valid}
    grid = Grid(CRS.from_epsg(32643), from_origin(0, 100, 10, 10), 10, 10, 100.0)

    result = compare_scenes(before, after, grid, threshold=0.18)

    assert result["changed_pixels"] == 25
    assert result["valid_pixels"] == 100
    assert result["changed_pct"] == 25.0
    assert result["estimated_area_ha"] == 0.25


def test_event_store_round_trip(tmp_path, monkeypatch):
    from terramind import event_store

    monkeypatch.setattr(event_store, "DB_PATH", tmp_path / "events.sqlite")
    event_store.init_db()
    record = {
        "roi_name": "Test ROI",
        "roi_geometry": "{}",
        "period_start": "2022-01-01",
        "period_end": "2026-12-04",
        "before_item_id": "before-item",
        "after_item_id": "after-item",
        "before_observation_date": "2022-01-10",
        "after_observation_date": "2026-11-20",
        "before_cloud_pct": 5.0,
        "after_cloud_pct": 8.0,
        "signal_threshold": 0.18,
        "analysis_mode": "live_sentinel2",
        "changed_pixel_pct": 12.5,
        "estimated_area_ha": 0.4,
        "mean_abs_ndvi_change": 0.2,
        "assessment_note": "Candidate signal only",
        "status": "Candidate - review required",
    }
    event_id = event_store.save_event(record)
    rows = event_store.list_events()
    assert event_id.startswith("TM-")
    assert len(rows) == 1
    assert rows[0]["roi_name"] == "Test ROI"
    assert rows[0]["analysis_mode"] == "live_sentinel2"
