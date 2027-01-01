"""The move to PostgreSQL and back, run against a real server named in GEOPULSE_TEST_POSTGRES (automatic checks start one)."""
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import uuid

import pytest

from terramind import event_store, projects, rag

DSN = os.environ.get("GEOPULSE_TEST_POSTGRES")
SCRIPT = Path(__file__).parents[1] / "scripts" / "migrate_to_postgis.py"
pytestmark = [pytest.mark.skipif(not DSN, reason="GEOPULSE_TEST_POSTGRES is not set"), pytest.mark.skipif(os.environ.get("GEOPULSE_TEST_BACKEND") == "postgres", reason="starts from SQLite")]
SQUARE = {"type": "Polygon", "coordinates": [[[73.0, 18.0], [73.1, 18.0], [73.1, 18.1], [73.0, 18.1], [73.0, 18.0]]]}
NAME = "Área 'ünï' \\ tab\there"


@pytest.fixture
def schema():
    import psycopg

    name = "copy_" + uuid.uuid4().hex[:10]
    yield name
    with psycopg.connect(DSN, autocommit=True) as c:
        for (s,) in c.execute("SELECT nspname FROM pg_namespace WHERE starts_with(nspname, %s)", (name,)).fetchall():
            c.execute(f'DROP SCHEMA "{s}" CASCADE')


def test_there_and_back_is_complete_and_differences_are_noticed(tmp_path, monkeypatch, schema):
    import psycopg
    from test_intelligence import add, box

    def run(*args):
        return subprocess.run([sys.executable, str(SCRIPT), "--from", str(tmp_path / "events.sqlite"), "--to", DSN, *args], capture_output=True, text=True, timeout=120, env=os.environ | {"GEOPULSE_DATABASE_SCHEMA": schema})

    monkeypatch.setattr(event_store, "DB_PATH", tmp_path / "events.sqlite")
    event_store.init_db()
    event_store.save_roi(NAME, SQUARE)
    gone = add(event_store, "D1", box(73.01, 18.01), "2024-01-01", "2024-06-01")
    add(event_store, "D2", box(73.02, 18.02), "2024-01-01", "2024-06-01")
    with event_store._connect() as c:
        c.execute("DELETE FROM tm_events WHERE event_id=?", (gone["event_id"],))       # leaves a gap in the row numbers, which must survive
    rag.put("document", "d1", "Quarry permit", "The quarry near the river was approved.", "test")
    pid = projects.create("Private one", {"user_id": "local", "username": "local", "role": "admin"})["project_id"]
    with projects.use(pid):
        event_store.save_roi("inside the project", SQUARE)

    r = run()
    assert r.returncode == 0 and r.stdout.count("All tables are identical") == 2, r.stdout + r.stderr
    assert "holds data already" in run().stderr                          # an earlier copy is never overwritten by accident
    assert run("--replace").returncode == 0
    with psycopg.connect(DSN) as pg:
        assert pg.execute(f"SELECT name, round((ST_Area(geom::geography)/1e6)::numeric) FROM {schema}.tm_rois").fetchone() == (NAME, 117)
        assert pg.execute(f"SELECT name FROM {schema}_{pid.lower().replace('-', '_')}.tm_rois").fetchone() == ("inside the project",)
        next_id = pg.execute(f"INSERT INTO {schema}.gp_notifications(created_at, kind, title, body) VALUES ('2026', 'x', 't', 'b') RETURNING id").fetchone()[0]
        assert next_id == 1                                              # new rows go on after the copied ones
        pg.rollback()

    back = tmp_path / "back" / "events.sqlite"
    r = run("--back", str(back))
    assert r.returncode == 0 and r.stdout.count("All tables are identical") == 2, r.stdout + r.stderr
    with sqlite3.connect(tmp_path / "events.sqlite") as a, sqlite3.connect(back) as b:
        q = "SELECT rowid, event_id, doc_json FROM tm_events"
        assert a.execute(q).fetchall() == b.execute(q).fetchall() != []
        assert b.execute("SELECT COUNT(*) FROM gp_documents_fts WHERE gp_documents_fts MATCH 'quarry'").fetchone()[0] == 1       # the search index was built again
        assert b.execute("SELECT COUNT(*) FROM tm_events_rtree").fetchone()[0] == 1
    assert "exists already" in run("--back", str(back)).stderr

    with psycopg.connect(DSN) as pg:
        pg.execute(f"UPDATE {schema}.tm_rois SET name='changed'")
    r = run("--check-only")
    assert r.returncode == 1 and "FAILED: tm_rois" in r.stdout
