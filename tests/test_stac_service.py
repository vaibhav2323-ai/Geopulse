"""Contract tests against trimmed REAL Planetary Computer STAC items (tests/fixtures)."""
from datetime import date
import json
from pathlib import Path

import pystac

from terramind.models import Observation
from terramind.sensors import SENTINEL2_L2A
from terramind.stac_service import (coverage_gaps, deduplicate_observations, item_to_observation, search_items,
                                    search_observations, select_observations)

FIXTURE = Path(__file__).parent / "fixtures" / "pc_sentinel2_items_akurdi.json"


def real_items():
    return json.loads(FIXTURE.read_text())["features"]


def test_real_item_maps_to_observation(akurdi):
    item = pystac.Item.from_dict(real_items()[0])
    obs = item_to_observation(item, SENTINEL2_L2A, akurdi)
    assert obs.provider == "planetary-computer"
    assert obs.collection == "sentinel-2-l2a"
    assert obs.tile_id == "43QCA"
    assert obs.crs == "EPSG:32643"
    assert obs.processing_baseline == "05.12"
    assert obs.native_resolution_m == 10.0
    assert obs.roi_coverage_pct == 100.0
    assert obs.date == "2026-03-06"
    assert set(obs.bands) == {"B02", "B03", "B04", "B08", "B11"}


def test_real_duplicates_and_split_granules(akurdi):
    obs = [item_to_observation(f, SENTINEL2_L2A, akurdi) for f in real_items()]
    unique, removed = deduplicate_observations(obs)
    ids = [o.item_id for o in unique]
    # Same acquisition published twice (R105 and R062, same footprint): keep the later generation.
    assert "S2A_MSIL2A_20260306T053251_R105_T43QCA_20260310T110618" in ids
    assert "S2A_MSIL2A_20260306T053251_R062_T43QCA_20260306T103611" not in ids
    # Same datatake split into two granules with different footprints: mosaic, keep best ROI coverage as primary.
    assert "S2C_MSIL2A_20251124T053151_R105_T43QCA_20251124T090509" in ids
    primary = next(o for o in unique if o.item_id.endswith("090509"))
    assert "same_day_mosaic" in primary.quality_flags
    assert len(primary.raw["_terramind_same_day"]) == 1
    assert len(unique) == 3 and len(removed) == 2
    assert [o.date for o in unique] == sorted(o.date for o in unique)


class FakeSearch:
    def __init__(self, items):
        self._items = items

    def items(self):
        return iter(self._items)


class FakeCatalog:
    def __init__(self, items):
        self.items = items
        self.kwargs = None

    def search(self, **kwargs):
        self.kwargs = kwargs
        return FakeSearch(self.items)


def test_search_items_sends_query_and_filters_locally(akurdi):
    items = [pystac.Item.from_dict(f) for f in real_items()]
    cat = FakeCatalog(items)
    res = search_items(cat, akurdi, date(2025, 11, 1), date(2026, 3, 31), max_cloud=10, max_items=50)
    assert cat.kwargs["collections"] == ["sentinel-2-l2a"]
    assert cat.kwargs["query"] == {"eo:cloud_cover": {"lte": 10}}
    assert cat.kwargs["datetime"] == "2025-11-01T00:00:00Z/2026-03-31T23:59:59Z"
    assert all(i.properties["eo:cloud_cover"] <= 10 for i in res)
    assert len(res) == 3


def test_search_observations_pipeline(akurdi):
    cat = FakeCatalog([pystac.Item.from_dict(f) for f in real_items()])
    found = search_observations(cat, akurdi, date(2025, 11, 1), date(2026, 3, 31), max_cloud=100)
    assert found["catalogue_count"] == 5
    assert len(found["observations"]) == 3


def _obs(d, cloud):
    return Observation("x", "c", f"id-{d}", f"{d}T05:00:00Z", cloud_cover_pct=cloud, roi_coverage_pct=100)


def test_select_observations_strategies():
    obs = [_obs("2022-01-05", 5), _obs("2022-02-10", 1), _obs("2022-05-01", 3), _obs("2023-01-03", 0.5), _obs("2023-07-07", 9)]
    q = select_observations(obs, "best_per_quarter", 10)
    assert [o.date for o in q] == ["2022-02-10", "2022-05-01", "2023-01-03", "2023-07-07"]
    y = select_observations(obs, "best_per_year", 10)
    assert [o.date for o in y] == ["2022-02-10", "2023-01-03"]
    s = select_observations(obs, "all", 10, season_months=[1, 2])
    assert [o.date for o in s] == ["2022-01-05", "2022-02-10", "2023-01-03"]
    capped = select_observations(obs, "all", 3)
    assert capped[0].date == "2022-01-05" and capped[-1].date == "2023-07-07" and len(capped) == 3


def test_coverage_gaps():
    obs = [_obs("2022-01-05", 5), _obs("2022-08-01", 3)]
    assert coverage_gaps(obs, date(2022, 1, 1), date(2022, 12, 31)) == ["2022-Q2", "2022-Q4"]
    assert "2022-02" in coverage_gaps(obs, date(2022, 1, 1), date(2022, 3, 31), "month")


def test_auto_selection_skips_slivers_and_prefers_full_coverage():
    """v0.6.0 regression (Navi Mumbai, 2024-Q2): a 0 % cloud scene covering 0.18 % of the ROI must not be chosen."""
    from terramind.models import Observation

    def ob(i, d, cloud, cov):
        return Observation(item_id=i, provider="planetary-computer", collection="sentinel-2-l2a", platform="sentinel-2a",
                           acquired_at=f"{d}T05:30:00", cloud_cover_pct=cloud, roi_coverage_pct=cov)
    obs = [ob("sliver", "2024-04-13", 0.0, 0.18), ob("full", "2024-05-20", 4.0, 100.0), ob("partial", "2024-06-01", 0.0, 90.0),
           ob("only-sliver", "2024-08-01", 0.0, 2.6)]
    q = select_observations(obs, "best_per_quarter", 10)
    assert [o.item_id for o in q] == ["full"]  # Q2 → full beats partial and sliver; Q3 has only a sliver → gap
    assert [o.item_id for o in select_observations(obs, "all", 10)] == ["full", "partial"]
    assert len(select_observations(obs, "all", 10, min_coverage_pct=0)) == 4


def test_truncation_is_judged_before_the_local_cloud_filter(akurdi):
    """v0.6.0 regression: the catalogue returned max_items, the local re-filter dropped some, and the search was wrongly
    reported as complete (Navi Mumbai 500 → 492), hiding that the oldest scenes were cut off."""
    items = [pystac.Item.from_dict(f) for f in real_items()]
    res = search_observations(FakeCatalog(items), akurdi, date(2025, 11, 1), date(2026, 3, 31), max_cloud=10,
                              max_items=len(items))
    assert res["catalogue_count"] < len(items)  # some items were above the cloud limit
    assert res["truncated"] is True
    res2 = search_observations(FakeCatalog(items), akurdi, date(2025, 11, 1), date(2026, 3, 31), max_cloud=10,
                               max_items=len(items) + 1)
    assert res2["truncated"] is False


def test_a_season_is_asked_for_at_the_source_and_long_periods_are_not_cut(monkeypatch):
    """Navi Mumbai 2018-2026, January to March: the newest 500 images hid the older years."""
    from terramind.aws_service import AwsCatalog

    asked = []
    c = AwsCatalog(session=object())
    monkeypatch.setattr(c, "_list_scenes", lambda tile, y, m: asked.append((y, m)) or [])
    roi = {"type": "Polygon", "coordinates": [[[73.05, 18.98], [73.06, 18.98], [73.06, 18.99], [73.05, 18.99], [73.05, 18.98]]]}
    found = search_observations(c, roi, date(2018, 1, 1), date(2026, 12, 20), months=[1, 2, 3])
    assert set(asked) == {(y, m) for y in range(2018, 2027) for m in (1, 2, 3)}
    assert not found["truncated"]
    assert coverage_gaps([], date(2024, 1, 1), date(2024, 12, 31), "month", [1, 2]) == ["2024-01", "2024-02"]
