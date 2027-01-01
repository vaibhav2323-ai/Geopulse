"""The copy to PostGIS, run against a real server named in GEOPULSE_TEST_POSTGRES (automatic checks start one)."""
import os
from pathlib import Path
import subprocess
import sys

import pytest

from terramind import event_store

DSN = os.environ.get("GEOPULSE_TEST_POSTGRES")
SCRIPT = Path(__file__).parents[1] / "scripts" / "migrate_to_postgis.py"
pytestmark = pytest.mark.skipif(not DSN, reason="GEOPULSE_TEST_POSTGRES is not set")


def run(db, *args):
    return subprocess.run([sys.executable, str(SCRIPT), "--from", str(db), "--to", DSN, *args], capture_output=True, text=True, timeout=120)


def test_copy_is_complete_and_differences_are_noticed(tmp_path, monkeypatch):
    import psycopg

    db = tmp_path / "events.sqlite"
    monkeypatch.setattr(event_store, "DB_PATH", db)
    event_store.init_db()
    square = {"type": "Polygon", "coordinates": [[[73.0, 18.0], [73.1, 18.0], [73.1, 18.1], [73.0, 18.1], [73.0, 18.0]]]}
    event_store.save_roi("Área 'ünï' \\ tab\there", square)
    r = run(db, "--replace")
    assert r.returncode == 0 and "All tables are identical" in r.stdout, r.stdout + r.stderr
    assert run(db).returncode != 0          # an earlier copy is never overwritten by accident
    with psycopg.connect(DSN) as pg:
        assert pg.execute("SELECT name, round((ST_Area(geom::geography)/1e6)::numeric) FROM geopulse.tm_rois").fetchone() == ("Área 'ünï' \\ tab\there", 117)
        pg.execute("UPDATE geopulse.tm_rois SET name='changed'")
    r = run(db, "--check-only")
    assert r.returncode == 1 and "FAILED: tm_rois" in r.stdout
