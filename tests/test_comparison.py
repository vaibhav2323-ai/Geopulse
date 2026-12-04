"""Comparison and change-timeline logic on synthetic rasters (software tests only, not real-world results)."""
from datetime import date

import numpy as np
import pytest

from synthetic import local_loader, local_same_day, make_scene, roi_geometry
from terramind.comparison import change_timeline, class_rgba, compare_two, count_rgba, period_palette, sector_polygon, timeline_rgba
from terramind.workflow import InvestigationParams, SourceMismatchError, check_observations_match_profile, run_investigation
from terramind.sensors import SENTINEL2_L2A, SENTINEL2_L2A_CDSE


def _found(obs, sensor=None):
    d = {"observations": obs, "removed": [], "catalogue_count": len(obs), "truncated": False, "gaps_quarter": []}
    if sensor:
        d["sensor"] = sensor
    return d


@pytest.fixture
def run3(tmp_path):
    roi = roi_geometry()
    o1 = make_scene(tmp_path, "A", "2023-01-10T05:30:00", [])
    o2 = make_scene(tmp_path, "B", "2024-01-12T05:30:00", [(60, 100, 60, 100)])
    o3 = make_scene(tmp_path, "C", "2025-01-15T05:30:00", [(60, 100, 60, 140)], cloud_box=(150, 180, 150, 180))
    p = InvestigationParams("Synthetic", roi, date(2023, 1, 1), date(2025, 2, 1), strategy="all", extra_indices=["ndbi", "ndwi"])
    return run_investigation(p, discovered=_found([o1, o2, o3]), persist=False, item_loader=local_loader, same_day_loader=local_same_day)


def test_compare_two_areas_classes_and_sectors(run3):
    usable, scenes, grid = run3["loaded"]["usable"], run3["loaded"]["scenes"], run3["grid"]
    a, b = scenes[usable[0].item_id], scenes[usable[1].item_id]
    cmp = compare_two(a, b, grid, index="ndvi", threshold=0.2, before_label="2023-01-10", after_label="2024-01-12", extra_indices=["ndbi", "ndwi"])
    s = cmp["summary"]
    # The synthetic clearing is 40 x 40 pixels of 10 m = 16 ha; the analysis grid resamples slightly.
    assert s["decrease_ha"] == pytest.approx(16.0, rel=0.08)
    assert s["increase_ha"] == 0
    assert s["median_change"] is not None
    roi_px = sum(c["pixels"] for c in cmp["classes"])
    assert roi_px == int(a["inside"].sum())  # classes partition the ROI
    assert sum(x["decrease_ha"] for x in cmp["sectors"]) == pytest.approx(s["decrease_ha"], abs=0.01)
    top = max(cmp["sectors"], key=lambda x: x["changed_pct"])
    assert top["decrease_ha"] > 0
    keys = {r["key"] for r in cmp["per_index"]}
    assert keys == {"ndvi", "ndbi", "ndwi"}
    ndbi = next(r for r in cmp["per_index"] if r["key"] == "ndbi")
    assert ndbi["pct_pixels_increase"] >= 0
    text = " ".join(cmp["findings"])
    assert "16." in text or "15." in text  # numbers in findings come from the computation
    assert "decreased" in text and top["sector"] in text
    assert cmp["histogram"] and sum(h["pixels"] for h in cmp["histogram"]) == int(cmp["masks"]["valid"].sum())
    poly = sector_polygon(grid, top["window"])
    assert poly["type"] == "Polygon" and len(poly["coordinates"][0]) == 5


def test_masked_pixels_are_not_comparable_not_unchanged(run3):
    usable, scenes, grid = run3["loaded"]["usable"], run3["loaded"]["scenes"], run3["grid"]
    cmp = compare_two(scenes[usable[1].item_id], scenes[usable[2].item_id], grid, index="ndvi", threshold=0.2)
    nc = next(c for c in cmp["classes"] if c["class"] == "not_comparable")
    assert nc["pixels"] > 0  # the cloud box in scene C
    assert not np.any(cmp["masks"]["unchanged"] & cmp["masks"]["not_comparable"])
    # expansion from 40 to 80 columns -> roughly 16 ha more decrease
    assert cmp["summary"]["decrease_ha"] == pytest.approx(16.0, rel=0.1)


def test_change_timeline_periods(run3):
    usable, scenes, grid = run3["loaded"]["usable"], run3["loaded"]["scenes"], run3["grid"]
    tl = change_timeline([(o.date, scenes[o.item_id]) for o in usable], grid, index="ndvi", threshold=0.2)
    assert tl["n_periods"] == 2
    assert set(np.unique(tl["last_change"])) <= {0, 1, 2}
    assert (tl["last_change"] == 1).sum() > 0 and (tl["last_change"] == 2).sum() > 0
    assert (tl["first_change"] == 1).sum() == (tl["last_change"] == 1).sum() + ((tl["first_change"] == 1) & (tl["last_change"] == 2)).sum()
    assert tl["summary"]["ever_changed_ha"] == pytest.approx(32.0, rel=0.1)
    assert [p["decrease_ha"] > 0 for p in tl["periods"]] == [True, True]
    rgba = timeline_rgba(tl["last_change"], tl["n_periods"])
    assert rgba.shape[-1] == 4 and rgba[..., 3][tl["last_change"] == 0].max() == 0
    assert count_rgba(tl["change_count"]).shape[-1] == 4
    assert len(period_palette(5)) == 5
    assert class_rgba({"decrease": tl["last_change"] == 1}).shape[-1] == 4


def test_observations_from_other_source_are_refused(tmp_path):
    """Root cause of 'item has no B02_10m asset': PC observations analysed with the CDSE profile."""
    obs = [make_scene(tmp_path, "P", "2023-01-10T05:30:00", [])]  # provider planetary-computer
    with pytest.raises(SourceMismatchError, match="Search the catalogue again"):
        check_observations_match_profile(obs, SENTINEL2_L2A_CDSE, _found(obs, "sentinel-2-l2a"))
    check_observations_match_profile(obs, SENTINEL2_L2A, _found(obs, "sentinel-2-l2a"))  # matching source: fine


def test_run_investigation_refuses_mismatched_source(tmp_path):
    roi = roi_geometry()
    o1 = make_scene(tmp_path, "A", "2023-01-10T05:30:00", [])
    o2 = make_scene(tmp_path, "B", "2024-01-12T05:30:00", [])
    p = InvestigationParams("x", roi, date(2023, 1, 1), date(2024, 2, 1), strategy="all", sensor="sentinel-2-l2a-cdse")
    with pytest.raises(SourceMismatchError):
        run_investigation(p, discovered=_found([o1, o2], "sentinel-2-l2a"), persist=False, item_loader=local_loader, same_day_loader=local_same_day)


# ---------------------------------------------------------------- v0.3.3 additions
from terramind.comparison import (CHANGE_PALETTES, animation_gif, change_boundaries, classify_delta, difference_rgba,
                                  inspect_point, intensity_rgba, observation_timeline, pixel_at)


def test_moderate_class_partitions_roi_and_keeps_strong_classes(run3):
    usable, scenes, grid = run3["loaded"]["usable"], run3["loaded"]["scenes"], run3["grid"]
    a, b = scenes[usable[0].item_id], scenes[usable[1].item_id]
    base = compare_two(a, b, grid, index="ndvi", threshold=0.2)
    mod = compare_two(a, b, grid, index="ndvi", threshold=0.2, moderate_threshold=0.05)
    assert mod["summary"]["decrease_ha"] == base["summary"]["decrease_ha"]  # strong classes unaffected
    assert mod["summary"]["increase_ha"] == base["summary"]["increase_ha"]
    assert {c["class"] for c in mod["classes"]} == {"decrease", "increase", "moderate", "unchanged", "not_comparable"}
    assert sum(c["pixels"] for c in mod["classes"]) == int(a["inside"].sum())
    assert mod["summary"]["moderate_ha"] + mod["summary"]["unchanged_ha"] == pytest.approx(base["summary"]["unchanged_ha"], abs=0.01)
    with pytest.raises(ValueError):
        compare_two(a, b, grid, threshold=0.2, moderate_threshold=0.3)


def test_palettes_distinguish_unavailable_from_unchanged(run3):
    usable, scenes, grid = run3["loaded"]["usable"], run3["loaded"]["scenes"], run3["grid"]
    cmp = compare_two(scenes[usable[1].item_id], scenes[usable[2].item_id], grid, threshold=0.2, moderate_threshold=0.1)
    for name in CHANGE_PALETTES:
        rgba = class_rgba(cmp["masks"], palette=name, show_unchanged=True)
        nc = cmp["masks"]["not_comparable"]
        un = cmp["masks"]["unchanged"]
        assert nc.any() and un.any()
        assert tuple(rgba[nc][0, :3]) != tuple(rgba[un][0, :3])
        assert tuple(rgba[cmp["masks"]["decrease"]][0, :3]) == CHANGE_PALETTES[name]["decrease"]
    hidden = class_rgba(cmp["masks"], palette=next(iter(CHANGE_PALETTES)), show_unchanged=False)
    assert hidden[cmp["masks"]["unchanged"]][:, 3].max() == 0


def test_change_boundaries_match_raster_area_and_delta(run3):
    usable, scenes, grid = run3["loaded"]["usable"], run3["loaded"]["scenes"], run3["grid"]
    cmp = compare_two(scenes[usable[0].item_id], scenes[usable[1].item_id], grid, threshold=0.2)
    polys = change_boundaries(cmp["masks"], grid, signed_delta=cmp["signed_delta"], sectors=cmp["sectors"])
    dec = [p for p in polys if p["class"] == "decrease"]
    assert len(dec) == 1
    assert dec[0]["area_ha"] == pytest.approx(cmp["summary"]["decrease_ha"], rel=0.02)
    assert dec[0]["mean_delta"] < -0.2 and dec[0]["max_delta"] <= -0.2 + 1e-6
    assert dec[0]["geometry"]["type"] in ("Polygon", "MultiPolygon")
    assert dec[0]["sector"] is not None
    assert pixel_at(grid, dec[0]["lat"], dec[0]["lon"]) is not None


def test_inspect_point_reports_values_change_and_unavailable(run3):
    usable, scenes, grid = run3["loaded"]["usable"], run3["loaded"]["scenes"], run3["grid"]
    seq = [(o.date, scenes[o.item_id]) for o in usable]
    cmp = compare_two(seq[0][1], seq[1][1], grid, threshold=0.2)
    poly = next(p for p in change_boundaries(cmp["masks"], grid, signed_delta=cmp["signed_delta"]) if p["class"] == "decrease")
    info = inspect_point(poly["lat"], poly["lon"], seq, grid, index="ndvi", threshold=0.2, before_label=seq[0][0], after_label=seq[1][0])
    assert info["status"] == "ok" and info["classification"] == "decrease"
    ndvi = next(c for c in info["changes"] if c["index"] == "ndvi")
    r, c = info["row"], info["col"]
    assert ndvi["before"] == pytest.approx(float(seq[0][1]["indices"]["ndvi"][r, c]), abs=1e-4)
    assert ndvi["abs_change"] == pytest.approx(ndvi["after"] - ndvi["before"], abs=1e-3)
    assert ndvi["pct_change"] == pytest.approx(100 * ndvi["abs_change"] / abs(ndvi["before"]), abs=0.1)
    assert len(info["series"]) == len(seq) and info["period_changes"]
    # a pixel under the cloud in scene C is unavailable, not "no change"
    cloud = seq[2][1]["inside"] & ~seq[2][1]["valid"]
    rr, cc = np.argwhere(cloud)[0]
    from rasterio.warp import transform as wt
    t = grid.transform
    lon, lat = wt(grid.crs, "EPSG:4326", [t.c + (cc + 0.5) * t.a], [t.f + (rr + 0.5) * t.e])
    info2 = inspect_point(lat[0], lon[0], seq, grid, index="ndvi", threshold=0.2, before_label=seq[1][0], after_label=seq[2][0])
    assert info2["classification"] == "not_comparable" and "masked" in info2["reason"]
    assert inspect_point(0.0, 0.0, seq, grid, index="ndvi", threshold=0.2)["status"] == "outside_grid"
    assert classify_delta(0.12, 0.2, 0.1) == "moderate" and classify_delta(None, 0.2) == "not_comparable"


def test_heatmaps_gif_timeline_and_sector_periods(run3):
    usable, scenes, grid = run3["loaded"]["usable"], run3["loaded"]["scenes"], run3["grid"]
    seq = [(o.date, scenes[o.item_id]) for o in usable]
    cmp = compare_two(seq[0][1], seq[1][1], grid, threshold=0.2)
    hi = intensity_rgba(cmp["signed_delta"], cmp["masks"]["valid"], vmax=0.5)
    df = difference_rgba(cmp["signed_delta"], cmp["masks"]["valid"], vmax=0.5)
    assert hi.shape == df.shape == (grid.height, grid.width, 4)
    dec = cmp["masks"]["decrease"]
    assert df[dec][:, 0].mean() > df[dec][:, 1].mean()  # decreases are red-ish
    gif = animation_gif([(lbl, sc["rgb"]) for lbl, sc in seq], inside=seq[0][1]["inside"])
    assert gif[:6] in (b"GIF89a", b"GIF87a")
    from PIL import Image
    from io import BytesIO
    assert Image.open(BytesIO(gif)).n_frames == len(seq)
    tl = change_timeline(seq, grid, threshold=0.2, sector_grid=(3, 3))
    assert len(tl["sector_periods"]) == 9 * (len(seq) - 1)
    assert sum(r["decrease_ha"] for r in tl["sector_periods"] if r["period"] == 1) == pytest.approx(tl["periods"][0]["decrease_ha"], abs=0.01)
    rows = observation_timeline(run3["found"], run3["chosen"], usable, run3["loaded"]["log"])
    assert [r["status"] for r in rows if r["item_id"]].count("processed") == len(usable)
