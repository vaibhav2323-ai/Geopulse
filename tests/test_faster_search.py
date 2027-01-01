"""The faster search must give the same result as doing every step one after the other."""
from datetime import date
import time

import numpy as np
import pytest
from rasterio.crs import CRS
from rasterio.transform import from_origin

from terramind import db, rag, sar_service, workflow
from terramind.detectors import update_series
from terramind.raster_analysis import Grid, load_scene, roi_mask
from terramind.geo import to_wgs84_geojson
from terramind.learned_change import read_stack, stack_from_scene
from terramind.sensors import SENTINEL2_L2A

PUNE = {"type": "Polygon", "coordinates": [[[73.7, 18.5], [73.8, 18.5], [73.8, 18.6], [73.7, 18.6], [73.7, 18.5]]]}
OSLO = {"type": "Polygon", "coordinates": [[[10.7, 60.1], [10.8, 60.1], [10.8, 60.2], [10.7, 60.2], [10.7, 60.1]]]}


def product(hhmmss: str) -> str:
    return f"GRD/2025/1/18/IW/DV/S1A_IW_GRDH_1SDV_20250118T{hhmmss}_20250118T{hhmmss}_057000_070000_ABCD"


def test_only_products_from_a_possible_time_of_day_are_opened():
    assert sar_service.can_pass(product("005900"), PUNE)       # 05:54 local solar time
    assert sar_service.can_pass(product("130500"), PUNE)       # 18:00
    assert not sar_service.can_pass(product("070000"), PUNE)   # 11:55
    assert sar_service.can_pass(product("110000"), OSLO)       # far north nothing is left out


def test_anchor_is_still_the_earliest_day_with_a_full_scene():
    class Fake(sar_service.SarCatalog):
        def __init__(self):
            pass

        def scenes_on(self, d, geometry, near_time=None):
            if d.day == 2:
                time.sleep(0.05)      # the earlier day answers last
            cov = {2: 99.5, 3: 100.0}.get(d.day, 50.0)
            return [sar_service.SarScene(f"P{d.day}", "x", d.isoformat(), "005900", "S1A", 1, "descending", cov)]
    assert Fake().find_anchor(PUNE, date(2025, 1, 1)).product_id == "P2"


@pytest.fixture
def radar(monkeypatch):
    calls = []

    def fake(dates, grid, geometry, *, catalog, first_last, say, composites):
        calls.append((list(dates), catalog, composites))
        say("Radar")
        composites[tuple(dates)] = 1
        return {"status": "ok", "dates": list(dates), "pairs": []}
    monkeypatch.setattr(workflow, "run_sar", fake)
    return calls


def test_radar_read_ahead_is_used_once_when_every_image_is_usable(radar):
    a = workflow._RadarAhead(["2024-01-01", "2025-01-01"], None, PUNE, object(), False)
    assert a.result(["2024-01-01", "2025-01-01"], lambda m: None)["dates"] == ["2024-01-01", "2025-01-01"]
    a.close()
    assert len(radar) == 1


def test_radar_is_worked_out_again_when_an_image_was_too_cloudy(radar):
    a = workflow._RadarAhead(["2023-01-01", "2024-01-01", "2025-01-01"], None, PUNE, object(), False)
    assert a.result(["2023-01-01", "2025-01-01"], lambda m: None)["dates"] == ["2023-01-01", "2025-01-01"]
    a.close()
    assert len(radar) == 2 and radar[0][1] is radar[1][1] and radar[0][2] is radar[1][2]     # what was read is kept


def test_a_failed_read_ahead_is_tried_again_and_a_cancelled_job_stops_it(monkeypatch):
    n = []

    def flaky(dates, *a, say, **k):
        n.append(1)
        if len(n) == 1:
            raise TimeoutError("lost connection")
        return {"status": "ok", "pairs": []}
    monkeypatch.setattr(workflow, "run_sar", flaky)
    a = workflow._RadarAhead(["2024-01-01"], None, PUNE, object(), False)
    assert a.result(["2024-01-01"], lambda m: None)["status"] == "ok" and len(n) == 2
    a.close()
    with pytest.raises(workflow._Stopped):
        a._note("next step")


def test_bands_read_once_give_the_network_the_same_input(tmp_path, akurdi):
    from synthetic import local_loader, make_scene
    from terramind.raster_analysis import make_grid

    item = local_loader(make_scene(tmp_path, "S1", "2023-01-10T05:30:00", [(60, 100, 60, 100)], cloud_box=(150, 190, 150, 190)))
    grid = make_grid(akurdi, 10.0)
    x, ok = read_stack(item, grid, SENTINEL2_L2A, akurdi)
    x2, ok2 = stack_from_scene(load_scene(item, grid, SENTINEL2_L2A, ("ndvi", "ndbi", "mndwi"), akurdi, keep_bands=True))
    assert np.array_equal(x, x2, equal_nan=True) and np.array_equal(ok, ok2) and ok.any() and not ok.all()
    assert "bands" not in load_scene(item, grid, SENTINEL2_L2A, ("ndvi",), akurdi)


def test_event_series_from_the_cells_around_the_outline_equals_the_whole_grid():
    from shapely.geometry import Polygon

    grid = Grid(CRS.from_epsg(32643), from_origin(365000, 2060000, 10, 10), 120, 90, 100.0)
    shape = Polygon([(365400, 2059700), (365700, 2059650), (365650, 2059300), (365420, 2059400)])
    event = {"geometry": to_wgs84_geojson(shape, 32643)}
    rng = np.random.default_rng(1)
    v, ok = rng.normal(size=(90, 120)).astype(np.float32), rng.random((90, 120)) > 0.2
    v[::7, ::5] = np.nan
    update_series(event, {"ndvi": [("2024-01-01", v, ok)]}, grid)
    m = roi_mask(event["geometry"], grid) & ok & np.isfinite(v)
    row = event["observation_series"]["ndvi"][0]
    assert row["pixels"] == m.sum() and row["mean"] == round(float(v[m].mean()), 4) and row["std"] == round(float(v[m].std()), 4)


def test_words_that_stand_everywhere_cost_nothing_but_are_still_found(temp_db):
    """PostgreSQL leaves very frequent words out while a rarer word of the question is found. The best record stays first, and nothing is lost when all words are wanted."""
    for i in range(30):
        rag.put("document", f"n{i}", f"Site {i}", "New construction was seen here." + (" The bridge is closed." if i == 7 else ""), "s")
    with temp_db._connect() as c:
        row = {r["ref_id"]: r["rowid"] for r in c.execute("SELECT rowid, ref_id FROM gp_documents").fetchall()}
        assert list(db.search_words(c, ["construction", "bridge"]))[0] == row["n7"]
        assert len(list(db.search_words(c, ["construction", "bridge"], every=True))) == 30
        assert len(list(db.search_words(c, ["construction"]))) == len(list(db.search_words(c, ["construction", "nowhere"]))) == 30
        assert list(db.search_words(c, ["nowhere"])) == []
