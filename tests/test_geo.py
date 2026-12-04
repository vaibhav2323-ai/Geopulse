import pytest

from terramind.geo import (ROIError, area_km2, bbox_to_polygon, coverage_pct, geometry_distance_m, geometry_iou,
                           normalize_geometry, union_geometries, utm_epsg)


def test_bbox_polygon_and_area(akurdi):
    poly = bbox_to_polygon(73.75, 18.63, 73.80, 18.68)
    assert poly == akurdi
    # 0.05 deg x 0.05 deg at ~18.65 N is ~5.27 km x 5.55 km
    assert 28 < area_km2(poly) < 30


def test_bbox_rejects_inverted():
    with pytest.raises(ROIError):
        bbox_to_polygon(73.8, 18.6, 73.7, 18.7)


def test_normalize_feature_collection_union(akurdi):
    fc = {"type": "FeatureCollection", "features": [{"type": "Feature", "geometry": akurdi, "properties": {}}]}
    geom = normalize_geometry(fc)
    assert geom["type"] == "Polygon"
    assert round(area_km2(geom), 3) == round(area_km2(akurdi), 3)


def test_normalize_rejects_points_and_bad_json():
    with pytest.raises(ROIError):
        normalize_geometry({"type": "Point", "coordinates": [73.7, 18.6]})
    with pytest.raises(ROIError):
        normalize_geometry("not json")


def test_utm_zone_selection():
    assert utm_epsg(73.77, 18.65) == 32643
    assert utm_epsg(-73.97, 40.76) == 32618
    assert utm_epsg(-63.0, -9.7) == 32720


def test_iou_distance_and_coverage(akurdi):
    left = bbox_to_polygon(73.75, 18.63, 73.775, 18.68)
    right = bbox_to_polygon(73.775, 18.63, 73.80, 18.68)
    assert geometry_iou(left, akurdi) == pytest.approx(0.5, abs=0.01)
    assert geometry_iou(left, right) == pytest.approx(0.0, abs=1e-6)
    assert geometry_distance_m(left, right) < 1.0
    assert coverage_pct(akurdi, left) == pytest.approx(50.0, abs=0.1)
    merged = union_geometries([left, right])
    assert area_km2(merged) == pytest.approx(area_km2(akurdi), rel=1e-3)


def test_invalid_and_self_touching_polygons_do_not_break_metrics():
    """Regression (live dashboard run, 4 Dec 2026): GEOS TopologyException 'non-noded intersection'
    during event association. Invalid / self-touching rings must be repaired, not crash."""
    from terramind.geo import geometry_distance_m, geometry_iou, make_valid_geom, overlap_fraction_of_smaller, union_geometries
    from shapely.geometry import shape

    bowtie = {"type": "Polygon", "coordinates": [[[73.750, 18.630], [73.752, 18.632], [73.752, 18.630], [73.750, 18.632], [73.750, 18.630]]]}
    # two squares touching at one vertex, written as a single ring (self-touching, invalid)
    touch = {"type": "Polygon", "coordinates": [[[73.750, 18.630], [73.751, 18.630], [73.751, 18.631], [73.752, 18.631], [73.752, 18.632],
                                                 [73.751, 18.632], [73.751, 18.631], [73.750, 18.631], [73.750, 18.630]]]}
    square = {"type": "Polygon", "coordinates": [[[73.7505, 18.6305], [73.7515, 18.6305], [73.7515, 18.6315], [73.7505, 18.6315], [73.7505, 18.6305]]]}
    assert not shape(bowtie).is_valid
    assert make_valid_geom(shape(bowtie)).is_valid
    for g in (bowtie, touch):
        assert 0.0 <= geometry_iou(g, square) <= 1.0
        assert 0.0 <= overlap_fraction_of_smaller(g, square) <= 1.0
        assert geometry_distance_m(g, square) >= 0.0
        assert shape(union_geometries([g, square])).is_valid


def test_diagonal_pixel_detections_associate_without_topology_errors(tmp_path):
    """8-connected checkerboard-like change patches -> polygons with vertex-touching rings -> association."""
    import numpy as np
    from rasterio.transform import from_origin

    from terramind.change_analysis import extract_detections
    from terramind.event_engine import process_detections
    from terramind.models import Observation
    from terramind.raster_analysis import Grid
    from rasterio.crs import CRS

    grid = Grid(CRS.from_epsg(32643), from_origin(370000.0, 2066000.0, 10.0, 10.0), 60, 60, 100.0)
    signed = np.zeros((60, 60), dtype=np.float32)
    for r in range(10, 40):
        for c in range(10, 40):
            if (r + c) % 2 == 0 or (r // 3 + c // 3) % 2 == 0:
                signed[r, c] = -0.5
    valid = np.ones_like(signed, dtype=bool)
    comp = {"index": "ndvi", "threshold": 0.2, "signed_delta": signed, "loss_mask": signed <= -0.2, "gain_mask": signed >= 0.2}
    mk = lambda i, d: Observation(provider="planetary-computer", collection="sentinel-2-l2a", item_id=i, acquired_at=d + "T05:30:00Z",
                                  platform="Sentinel-2B", sensor="msi", native_resolution_m=10.0)
    dets = extract_detections(comp, grid, mk("a", "2023-01-10"), mk("b", "2024-01-10"), clear_before=1.0, clear_after=1.0, min_pixels=1)
    assert dets
    first = process_detections(dets, [], roi_id=None, roi_name="t", provenance={})
    events = list(first["events"].values())
    dets2 = extract_detections(comp, grid, mk("b", "2024-01-10"), mk("c", "2025-01-10"), clear_before=1.0, clear_after=1.0, min_pixels=1)
    second = process_detections(dets2, events, roi_id=None, roi_name="t", provenance={})
    assert second["updated"] or second["created"]
