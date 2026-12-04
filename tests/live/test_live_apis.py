"""Optional live integration tests. Run on a networked machine with:
    set TERRAMIND_LIVE_TESTS=1            (Windows)   |   export TERRAMIND_LIVE_TESTS=1   (macOS/Linux)
    python -m pytest tests/live -v
Bhoonidhi tests additionally need BHOONIDHI_USER_ID and BHOONIDHI_PASSWORD in the environment/.env.
Copernicus pixel and login tests need CDSE_S3_ACCESS_KEY/CDSE_S3_SECRET_KEY and CDSE_USERNAME/CDSE_PASSWORD.
"""
from datetime import date
import os

import pytest

pytestmark = pytest.mark.live
AKURDI = {"type": "Polygon", "coordinates": [[[73.75, 18.63], [73.80, 18.63], [73.80, 18.68], [73.75, 18.68], [73.75, 18.63]]]}


def test_planetary_computer_search_and_read():
    from terramind.raster_analysis import load_scene, make_grid
    from terramind.sensors import SENTINEL2_L2A
    from terramind.stac_service import observation_to_item, open_catalog, search_observations

    found = search_observations(open_catalog(), AKURDI, date(2025, 10, 1), date(2026, 1, 31), max_cloud=10, max_items=100)
    assert found["observations"], "no Sentinel-2 items returned"
    obs = found["observations"][0]
    scene = load_scene(observation_to_item(obs), make_grid(AKURDI, 20.0), SENTINEL2_L2A, ("ndvi",), AKURDI)
    assert scene["clear_fraction"] > 0
    med = scene["index_stats"]["ndvi"]["median"]
    assert med is not None and -1 <= med <= 1


def test_bhoonidhi_auth_and_search():
    from terramind.bhoonidhi_service import LISS4_COLLECTIONS, authenticate, logout, search_liss4
    from terramind.config import load_dotenv

    load_dotenv()
    user, pwd = os.environ.get("BHOONIDHI_USER_ID"), os.environ.get("BHOONIDHI_PASSWORD")
    if not user or not pwd:
        pytest.skip("BHOONIDHI_USER_ID / BHOONIDHI_PASSWORD not set")
    sess = authenticate(user, pwd)
    feats = search_liss4(sess.access_token, AKURDI, date(2022, 1, 1), date.today(), online_only=False, limit=50, collections=LISS4_COLLECTIONS)
    assert isinstance(feats, list)
    logout(sess.refresh_token or "")


def test_ohsome_v2():
    from terramind.config import load_dotenv
    from terramind.ohsome_service import feature_length_series

    load_dotenv()
    key = os.environ.get("OHSOME_API_KEY")
    if not key:
        pytest.skip("OHSOME_API_KEY not set")
    res = feature_length_series(AKURDI, date(2020, 1, 1), date(2024, 1, 1), api_key=key)
    assert res["series"]


def test_copernicus_public_search():
    from terramind import copernicus_service as cdse
    from terramind.sensors import SENTINEL2_L2A_CDSE
    from terramind.stac_service import search_observations

    cat = cdse.open_catalog()
    found = search_observations(cat, AKURDI, date(2025, 1, 1), date(2025, 2, 28), profile=SENTINEL2_L2A_CDSE, max_cloud=20, max_items=50)
    assert found["observations"], "no CDSE Sentinel-2 items returned"
    assert cdse.product_id_from_item(found["observations"][0].raw)


def test_copernicus_s3_pixel_read():
    from terramind import copernicus_service as cdse
    from terramind.config import load_dotenv
    from terramind.raster_analysis import load_scene, make_grid
    from terramind.sensors import SENTINEL2_L2A_CDSE
    from terramind.stac_service import observation_to_item, search_observations

    load_dotenv()
    if not cdse.credential_status()["s3_keys"]:
        pytest.skip("CDSE_S3_ACCESS_KEY / CDSE_S3_SECRET_KEY not set")
    found = search_observations(cdse.open_catalog(), AKURDI, date(2025, 1, 1), date(2025, 2, 28), profile=SENTINEL2_L2A_CDSE, max_cloud=5, max_items=50)
    scene = load_scene(observation_to_item(found["observations"][0]), make_grid(AKURDI, 20.0), SENTINEL2_L2A_CDSE, ("ndvi",), AKURDI)
    med = scene["index_stats"]["ndvi"]["median"]
    assert med is not None and -1 <= med <= 1


def test_copernicus_login():
    from terramind import copernicus_service as cdse
    from terramind.config import load_dotenv

    load_dotenv()
    if not cdse.credential_status()["account"]:
        pytest.skip("CDSE_USERNAME / CDSE_PASSWORD not set")
    assert cdse.token_from_env().valid
