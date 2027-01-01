import os
import sys
from pathlib import Path

import pytest

os.environ.setdefault("GEOPULSE_AUTH", "off")                         # sign-in has its own tests in test_platform.py
os.environ.setdefault("GEOPULSE_LLM_URL", "http://127.0.0.1:9")      # unit tests never use a running AI model
os.environ.setdefault("GEOPULSE_EMBED_URL", "http://127.0.0.1:9")
os.environ.setdefault("GEOPULSE_ONLINE_GEOCODER", "0")

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

AKURDI = {"type": "Polygon", "coordinates": [[[73.75, 18.63], [73.80, 18.63], [73.80, 18.68], [73.75, 18.68], [73.75, 18.63]]]}


@pytest.fixture
def temp_db(tmp_path, monkeypatch):
    from terramind import event_store

    monkeypatch.setattr(event_store, "DB_PATH", tmp_path / "events.sqlite")
    event_store.init_db()
    return event_store


@pytest.fixture(autouse=True)
def fresh_limits():
    """Request limits count per process; a test must not use up those of the next one."""
    import sys

    yield
    if "terramind_api.web" in sys.modules:
        sys.modules["terramind_api.web"].LIMITER.clear()
    if "terramind_api.auth" in sys.modules:
        sys.modules["terramind_api.auth"]._LOCAL_PROJECT["id"] = None


@pytest.fixture
def akurdi():
    return dict(AKURDI)


def pytest_collection_modifyitems(config, items):
    if os.environ.get("TERRAMIND_LIVE_TESTS") == "1":
        return
    skip = pytest.mark.skip(reason="live API test: set TERRAMIND_LIVE_TESTS=1 to run against real services")
    for item in items:
        if "live" in item.keywords:
            item.add_marker(skip)
