"""Regression: stored Planetary Computer items carry SAS tokens from search time; re-signing must replace them.

planetary_computer.sign() skips URLs that already have st/se/sp, so before the fix an analysis started more than about
an hour after the search failed on every image with "Read failed" (team laptop, 4 Dec 2026)."""

import planetary_computer

from terramind.models import Observation
from terramind.stac_service import _strip_sas, observation_to_item, same_day_items

BLOB = "https://sentinel2l2a01.blob.core.windows.net/sentinel2-l2/43/Q/CA/B04.tif"
OLD = BLOB + "?st=2026-12-04T06%3A00%3A00Z&se=2026-12-04T07%3A00%3A00Z&sp=rl&sv=2024&sr=c&sig=abc"


def _raw():
    return {"type": "Feature", "stac_version": "1.0.0", "id": "S2_TEST", "collection": "sentinel-2-l2a",
            "geometry": {"type": "Point", "coordinates": [73.7, 18.6]}, "bbox": [73.7, 18.6, 73.7, 18.6],
            "properties": {"datetime": "2024-01-12T05:30:00Z"}, "links": [],
            "assets": {"B04": {"href": OLD}, "thumb": {"href": "https://example.org/x.png?keep=1"}}}


def _obs(raw):
    return Observation(provider="planetary-computer", collection="sentinel-2-l2a", item_id="S2_TEST",
                       acquired_at="2024-01-12T05:30:00Z", platform="sentinel-2a",
                       sensor="msi", native_resolution_m=10, raw=raw)


def test_strip_sas_removes_only_blob_tokens():
    out = _strip_sas(_raw())
    assert out["assets"]["B04"]["href"] == BLOB
    assert out["assets"]["thumb"]["href"].endswith("?keep=1")
    assert _raw()["assets"]["B04"]["href"] == OLD  # input untouched


def test_resigning_a_stored_item_gets_a_fresh_token(monkeypatch):
    seen = []

    def fake_sign(item):
        for a in item.assets.values():
            seen.append(a.href)
            if "blob.core.windows.net" in a.href and "?" not in a.href:
                a.href += "?se=fresh&sig=new"
        return item

    monkeypatch.setattr(planetary_computer, "sign", fake_sign)
    raw = _raw()
    raw["_terramind_same_day"] = [_raw()]
    obs = _obs(raw)
    item = observation_to_item(obs)
    assert item.assets["B04"].href == BLOB + "?se=fresh&sig=new"
    assert BLOB in seen and OLD not in seen
    assert same_day_items(obs)[0].assets["B04"].href == BLOB + "?se=fresh&sig=new"
