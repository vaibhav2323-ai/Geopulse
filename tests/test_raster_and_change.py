"""Pipeline logic on SYNTHETIC GeoTIFFs generated during the test (software tests, not imagery results)."""
import numpy as np
import pytest

from synthetic import local_loader, local_same_day, make_scene, roi_geometry
from terramind.change_analysis import analyze_pairs, build_pairs, day_of_year_gap, load_sequence, time_series_table
from terramind.raster_analysis import Grid, clear_mask, compare_scenes, load_scene, make_grid, roi_mask
from terramind.sensors import LANDSAT_C2_L2, SENTINEL2_L2A


def test_load_scene_applies_baseline_offset_and_scl(tmp_path):
    obs = make_scene(tmp_path, "A", "2024-01-10T05:30:00", [], cloud_box=(20, 60, 20, 60))
    roi = roi_geometry()
    grid = make_grid(roi, 10.0)
    scene = load_scene(local_loader(obs), grid, SENTINEL2_L2A, ("ndvi", "ndwi", "ndbi"), roi)
    vals = scene["ndvi"][scene["valid"]]
    # (0.40 - 0.05) / (0.40 + 0.05) = 0.7778 only if the -1000 DN offset is removed.
    assert np.median(vals) == pytest.approx(0.7778, abs=0.002)
    assert scene["mask_available"] is True
    assert 0.8 < scene["clear_fraction"] < 1.0  # cloud box masked
    assert set(scene["indices"]) == {"ndvi", "ndwi", "ndbi"}
    assert scene["rgb"].shape == (grid.height, grid.width, 3)


def test_roi_mask_polygon_inside(tmp_path):
    roi = roi_geometry()
    grid = make_grid(roi, 10.0)
    m = roi_mask(roi, grid)
    assert m.mean() > 0.95


def test_landsat_qa_bits(tmp_path):
    import pystac
    import rasterio
    from rasterio.transform import from_origin
    from synthetic import EPSG, ORIGIN_X, ORIGIN_Y

    qa = np.full((70, 70), 1 << 6, dtype=np.uint16)        # bit 6 = clear
    qa[:10, :] = (1 << 3)                                  # cloud
    qa[10:20, :] = (1 << 4)                                # cloud shadow
    qa[20:25, :] = 1                                       # fill
    path = tmp_path / "qa.tif"
    with rasterio.open(path, "w", driver="GTiff", height=70, width=70, count=1, dtype="uint16", crs=f"EPSG:{EPSG}",
                       transform=from_origin(ORIGIN_X, ORIGIN_Y, 30, 30)) as dst:
        dst.write(qa, 1)
    item = pystac.Item("L", None, None, __import__("datetime").datetime(2020, 1, 1), {})
    item.add_asset("qa_pixel", pystac.Asset(str(path)))
    from terramind.raster_analysis import Grid
    grid = Grid(rasterio.crs.CRS.from_epsg(EPSG), from_origin(ORIGIN_X, ORIGIN_Y, 30, 30), 70, 70, 900.0)
    clear, avail = clear_mask(item, grid, LANDSAT_C2_L2)
    assert avail is True
    assert not clear[:25].any() and clear[25:].all()


def test_compare_scenes_direction():
    grid = Grid(None, None, 4, 4, 100.0)
    v = np.ones((4, 4), bool)
    b = {"indices": {"ndvi": np.full((4, 4), 0.6, np.float32)}, "valid": v}
    a_arr = np.full((4, 4), 0.6, np.float32)
    a_arr[0, :] = 0.1
    a_arr[1, :] = 0.95
    a = {"indices": {"ndvi": a_arr}, "valid": v}
    r = compare_scenes(b, a, grid, threshold=0.2)
    assert r["loss_pixels"] == 4 and r["gain_pixels"] == 4
    assert r["loss_area_ha"] == pytest.approx(0.04)
    assert r["diverging"].shape == (4, 4, 3)


def test_sequence_detections_and_same_day_mosaic(tmp_path):
    roi = roi_geometry()
    o1 = make_scene(tmp_path, "S1", "2023-01-10T05:30:00", [])
    o2 = make_scene(tmp_path, "S2", "2023-07-12T05:30:00", [(60, 100, 60, 100)], cloud_box=(0, 200, 0, 100))
    o2b = make_scene(tmp_path, "S2b", "2023-07-12T05:30:00", [(60, 100, 60, 100)], tile="43QCB")
    o2.raw["_terramind_same_day"] = [o2b.raw]
    grid = make_grid(roi, 10.0)
    loaded = load_sequence([o1, o2], grid, SENTINEL2_L2A, ("ndvi",), roi, item_loader=local_loader, same_day_loader=local_same_day)
    assert [o.item_id for o in loaded["usable"]] == ["S1", "S2"]
    # the cloudy half of S2 was filled from the same-day tile
    assert loaded["scenes"]["S2"]["clear_fraction"] > 0.99
    ts = time_series_table(loaded["ordered"], loaded["scenes"])
    assert len(ts) == 2 and ts[1]["ndvi_median"] is not None
    pairs = analyze_pairs(build_pairs(loaded["usable"]), loaded["scenes"], grid, threshold=0.2, min_pixels=6)
    dets = pairs[0]["detections"]
    assert len(dets) == 1
    d = dets[0]
    assert d["change_category"] == "vegetation_loss_signal"
    assert 15 < d["area_ha"] < 18.5  # 40 x 40 px at 10 m = 16 ha (+ bilinear edge)
    assert d["before"]["date"] == "2023-01-10" and d["after"]["date"] == "2023-07-12"
    assert any(f.startswith("season_mismatch") for f in d["uncertainty_flags"])  # Jan vs Jul
    assert 0 <= d["evidence_score"] <= 1
    assert d["geometry"]["type"] == "Polygon"


def test_pairing_modes_and_doy():
    assert build_pairs([1]) == []
    assert build_pairs([1, 2, 3]) == [(1, 2), (2, 3)]
    assert build_pairs([1, 2, 3], "baseline") == [(1, 2), (1, 3)]
    assert build_pairs([1, 2, 3], "first_last") == [(1, 3)]
    assert day_of_year_gap("2022-12-28", "2023-01-03") == 6


def test_ndvi_change_over_water_is_not_a_vegetation_signal():
    grid = Grid(None, None, 4, 4, 100.0)
    v = np.ones((4, 4), bool)
    scene = lambda top, rest: {"indices": {"ndvi": np.vstack([np.full((1, 4), top, np.float32), np.full((3, 4), rest, np.float32)])}, "valid": v}
    r = compare_scenes(scene(0.6, -0.11), scene(0.1, -0.52), grid, threshold=0.2)
    assert r["loss_pixels"] == 4 and r["gain_pixels"] == 0  # only the row that had plants
    assert r["meaningful"].sum() == 4
    assert compare_scenes(scene(-0.2, -0.5), scene(0.4, -0.1), grid, threshold=0.2)["gain_pixels"] == 4
