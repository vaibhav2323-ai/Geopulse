"""The five-year check of a whole area, on generated scenes."""
from __future__ import annotations

from datetime import date

import pytest
from rasterio.warp import transform_geom

from synthetic import EPSG, ORIGIN_X, ORIGIN_Y, RES, local_loader, local_same_day, make_scene, roi_geometry
from terramind import area_history, event_engine, stac_service
from terramind.sensors import get_profile

LASTS, FIELD = (30, 60, 30, 60), (120, 150, 120, 150)


def shape(box):
    r0, r1, c0, c1 = box
    x0, x1, y0, y1 = ORIGIN_X + c0 * RES, ORIGIN_X + c1 * RES, ORIGIN_Y - r1 * RES, ORIGIN_Y - r0 * RES
    return transform_geom(f"EPSG:{EPSG}", "EPSG:4326", {"type": "Polygon", "coordinates": [[[x0, y0], [x1, y0], [x1, y1], [x0, y1], [x0, y0]]]})


@pytest.fixture
def area(temp_db):
    from test_linking_methods import det

    roi_id = temp_db.save_roi("Fields", roi_geometry())
    roi_id = roi_id["roi_id"] if isinstance(roi_id, dict) else roi_id
    ids = []
    for box in (LASTS, FIELD):
        d = det(0, 0, day="2022-02-15", before="2021-08-15", cat="vegetation_loss_signal", index="ndvi") | {"geometry": shape(box), "area_ha": 9.0, "direction": "decrease"}
        ev = event_engine.new_event(d, roi_id, "Fields", {"run_id": "RUN-1"})
        temp_db.upsert_change_event(ev)
        ids.append(ev["event_id"])
    return roi_id, ids


def check(roi_id, scenes, monkeypatch, **kw):
    monkeypatch.setattr(stac_service, "search_observations", lambda cat, g, s, e, **k: {"observations": [o for o in scenes if s.isoformat() <= o.date <= e.isoformat()], "catalogue_count": len(scenes)})
    return area_history.check_area(roi_id, catalog=object(), item_loader=local_loader, same_day_loader=local_same_day, today=date(2024, 1, 1), **kw)


def test_lasting_loss_and_yearly_harvest_are_told_apart(temp_db, tmp_path, area, monkeypatch):
    roi_id, (cut, field) = area
    scenes = []
    for y in range(2019, 2024):
        for m in (2, 5, 8, 11):
            boxes = ([LASTS] if (y, m) >= (2022, 2) else []) + ([FIELD] if m == 2 else [])         # the field is bare every February
            scenes.append(make_scene(tmp_path, f"S{y}{m:02}", f"{y}-{m:02}-15T05:30:00", boxes, profile=get_profile("sentinel-2-l2a-aws")))
    got = check(roi_id, scenes, monkeypatch)
    assert got["images"] == 20 and got["events"] == 2 and got["kinds"] == {"lasting": 1, "yearly": 1}
    kinds = {i: temp_db.get_change_event(i)["persistence"] for i in (cut, field)}
    assert kinds[cut]["kind"] == "lasting" and kinds[field]["kind"] == "yearly" and kinds[cut]["images"] == 20
    assert area_history.summary(got) == "Five-year check on 20 images: 1 lasting, 1 part of the yearly cycle"


def test_images_that_cannot_be_read_are_an_error(temp_db, tmp_path, area, monkeypatch):
    scene = make_scene(tmp_path, "OTHER", "2022-02-15T05:30:00", [])          # bands under other names than this archive uses
    with pytest.raises(ValueError, match="None of the 1 images could be used: "):
        check(area[0], [scene], monkeypatch)


def test_without_images_or_with_a_large_area_it_says_so_and_changes_nothing(temp_db, area, monkeypatch):
    roi_id, ids = area
    with pytest.raises(ValueError, match="No usable image"):
        check(roi_id, [], monkeypatch)
    monkeypatch.setattr(area_history, "MAX_KM2", 0.1)
    with pytest.raises(ValueError, match="covers areas up to"):
        check(roi_id, [], monkeypatch)
    assert all(not temp_db.get_change_event(i).get("persistence") for i in ids)
    assert check("no such area", [], monkeypatch) == {"images": 0, "events": 0, "kinds": {}}
