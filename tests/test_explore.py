"""Pictures, one-step analysis and the season choice. Scenes are made up; the logic is what is tested."""
from __future__ import annotations

from datetime import date
from types import SimpleNamespace

import numpy as np
import pytest

from terramind import imagery as P
from terramind import workflow
from terramind.geo import bbox_to_polygon
from terramind_api.actions import analysis_settings

HERE = (73.70, 18.57, 73.71, 18.58)


def test_frame_is_square_covers_the_box_and_has_limits():
    f = P.frame(HERE)
    x0, y0, x1, y1 = f["box"]
    assert abs((x1 - x0) - (y1 - y0)) < 1
    w, s, e, n = f["bbox"]
    assert w <= HERE[0] and s <= HERE[1] and e >= HERE[2] and n >= HERE[3]
    assert P.frame((73.7, 18.57, 73.7001, 18.5701))["side_km"] == pytest.approx(1.2, abs=0.01)
    with pytest.raises(P.NoPicture, match="Zoom in"):
        P.frame((70, 18, 73, 20))


def test_scene_names_are_checked():
    assert P.radar_scene("S1A_IW_GRDH_1SDV_20180304T005450_20180304T005515_020858_023C64_AE61").path.startswith("GRD/2018/3/4/IW/DV/S1A")
    for bad in ("../../etc/passwd", "LC08_L2SP_147047_20200101", "S2A_x"):
        with pytest.raises(P.NoPicture):
            P.optical_item(bad)
        with pytest.raises(P.NoPicture):
            P.radar_scene(bad)


def test_picture_is_stored_once(temp_db, monkeypatch):
    calls = []

    def fake(ids, grid):
        calls.append(ids)
        a = np.full((grid.height, grid.width, 4), 90, np.uint8)
        a[..., 3] = 255
        return a
    monkeypatch.setattr(P, "_optical", fake)
    f = P.frame(HERE)
    assert P.draw(["a"], f, "optical") == P.draw(["a"], f, "optical") and len(calls) == 1
    monkeypatch.setattr(P, "_optical", lambda ids, g: np.zeros((g.height, g.width, 4), np.uint8))
    with pytest.raises(P.NoPicture, match="no pixels"):
        P.draw(["b"], f, "optical")


def test_near_prefers_a_clear_image_inside_the_frame(temp_db, monkeypatch):
    from datetime import datetime

    from terramind import raster_analysis
    scene = lambda i, d, cloud: SimpleNamespace(id=i, datetime=datetime.fromisoformat(d), properties={"eo:cloud_cover": cloud, "platform": "s2"})
    items = [scene("near_but_hidden", "2020-01-10", 5), scene("clear", "2020-01-25", 20)]
    monkeypatch.setattr(raster_analysis, "clear_mask", lambda it, g, p: (np.full((120, 120), it.id == "clear"), True))
    cat = SimpleNamespace(search=lambda **k: SimpleNamespace(items=lambda: items))
    got = P.near(P.frame(HERE), "2020-01-10", catalog=cat)
    assert got["items"] == ["clear"] and got["days_from_request"] == 15
    with pytest.raises(P.NoPicture, match="covered by clouds"):
        monkeypatch.setattr(raster_analysis, "clear_mask", lambda it, g, p: (np.zeros((120, 120), bool), True))
        P.near(P.frame(HERE), "2020-02-10", catalog=cat)


def test_season_takes_months_that_are_clear_every_year(monkeypatch):
    obs = lambda *days: {"observations": [SimpleNamespace(date=d, roi_coverage_pct=100) for d in days]}
    # Clear in January and February of both years, in October of one year only
    days = [f"{y}-{m:02d}-{d:02d}" for y in (2024, 2025) for m in (1, 2) for d in (5, 15, 25)] + [f"2025-10-{d:02d}" for d in range(1, 28)]
    monkeypatch.setattr(workflow, "discover", lambda p, c: obs(*days))
    got = workflow.clearest_season(bbox_to_polygon(*HERE), date(2025, 12, 1))
    assert {1, 2} <= set(got)
    monkeypatch.setattr(workflow, "discover", lambda p, c: obs())
    assert workflow.clearest_season(bbox_to_polygon(*HERE), date(2025, 12, 1)) == []


@pytest.mark.parametrize("kinds,index,detectors", [([], "ndvi", ["index", "cnn", "sar"]), (["water"], "mndwi", ["index"]), (["building"], "ndbi", ["cnn"]), (["radar"], "ndvi", ["sar"]), (["vegetation"], "ndvi", ["index"])])
def test_settings_follow_the_kind_of_change(kinds, index, detectors):
    s = analysis_settings(kinds, 5)
    assert (s["index"], s["detectors"], s["strategy"], s["auto_season"]) == (index, detectors, "best_per_year", True)
    assert analysis_settings(kinds, 1)["auto_season"] is False
