import os
import sys
from pathlib import Path

import pytest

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
