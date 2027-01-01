"""The database layer: one SQL text for two databases, locks over processes, limits shared by servers."""
import os
from pathlib import Path
import subprocess
import sys
import threading
import time

import pytest

from terramind import db

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize("given, expected", [
    ("SELECT a FROM t WHERE a=? AND b LIKE ?", "SELECT a FROM t WHERE a=%s AND b ILIKE %s"),
    ("SELECT 'what? 100% LIKE this' FROM t", "SELECT 'what? 100%% LIKE this' FROM t"),
    ("INSERT OR IGNORE INTO t VALUES (?)", "INSERT INTO t VALUES (%s) ON CONFLICT DO NOTHING"),
    ("SELECT x FROM t WHERE x IS ? ORDER BY x DESC", "SELECT x FROM t WHERE x IS NOT DISTINCT FROM %s ORDER BY x DESC NULLS LAST"),
    ("SELECT 1 WHERE a IN ()", "SELECT 1 WHERE a IN (NULL)"),
    ("WHERE id IN (SELECT value FROM json_each(?))", "WHERE id IN (SELECT value FROM jsonb_array_elements_text(CAST(%s AS jsonb)) AS value)"),
])
def test_translation(given, expected):
    assert db.to_postgres(given) == expected


def test_row_works_like_the_sqlite_one():
    r = db._row_class(("a", "b"))((1, "x"))
    assert r[0] == r["a"] == 1 and dict(r) == {"a": 1, "b": "x"} and tuple(r) == (1, "x") and dict([r]) == {1: "x"}
    with pytest.raises(KeyError):
        r["c"]


def test_a_failed_change_leaves_nothing_behind(temp_db):
    with pytest.raises(RuntimeError):
        with temp_db._connect() as c:
            c.execute("INSERT INTO tm_meta(key, value) VALUES ('k', 'v')")
            raise RuntimeError
    with temp_db._connect() as c:
        assert c.execute("SELECT COUNT(*) FROM tm_meta WHERE key='k'").fetchone()[0] == 0


def test_kept_results_end_with_a_change_and_only_then(temp_db):
    from terramind import memo

    a = memo.stamp()
    assert temp_db.claim_job("w") is None and memo.stamp() == a      # an idle worker that looks for work does not empty the caches of the web servers
    with temp_db._connect_side() as c:
        c.execute("INSERT INTO gp_limits(key, slot, n) VALUES ('x', 1, 1)")
    assert memo.stamp() == a
    temp_db.save_roi("x", {"type": "Polygon", "coordinates": []})
    assert memo.stamp() != a


def test_lock_holds_over_processes_and_ends_with_them(temp_db, tmp_path):
    code = (f"import sys, time; sys.path.insert(0, {str(ROOT)!r})\nfrom pathlib import Path\nfrom terramind import db\n"
            + (f"db.main_schema = lambda: {db.main_schema()!r}\n" if db.postgres() else "") +
            f"with db.lock('a', Path({str(temp_db.DB_PATH)!r}), None):\n    print('held', flush=True); time.sleep(60)")
    p = subprocess.Popen([sys.executable, "-c", code], stdout=subprocess.PIPE, text=True)
    try:
        assert p.stdout.readline().strip() == "held"
        with temp_db.lock("a", wait=False) as got:
            assert not got
        with temp_db.lock("b", wait=False) as other:
            assert other
        p.kill()
        p.wait()
        t = time.time()
        with temp_db.lock("a") as got:
            assert got and time.time() - t < 5
    finally:
        p.kill()


def test_writers_of_neighbouring_events_do_not_block_each_other_for_ever(temp_db):
    """Each save also rewrites the relations of its neighbours, the classic way to a deadlock."""
    from test_intelligence import add, box

    events = [add(temp_db, f"D{i}", box(10 + i * 0.001, 50), "2023-01-01", "2023-06-01") for i in range(6)]
    errors = []

    def work(mine):
        try:
            for _ in range(5):
                for e in mine:
                    temp_db.upsert_change_event(e)
        except Exception as exc:
            errors.append(exc)
    ts = [threading.Thread(target=work, args=(events[i::3] + events[:i],)) for i in range(3)]
    [t.start() for t in ts]
    [t.join(60) for t in ts]
    assert not errors and temp_db.count_change_events() == 6


def test_limits_are_shared_by_all_servers_and_slide(temp_db):
    from terramind_api.web import SharedLimiter

    a, b = SharedLimiter(), SharedLimiter()         # two servers
    t = 1_000_000 * 60.0
    assert [s.wait(("sign-in", "1.2.3.4"), 4, 60, t + i) > 0 for i, s in enumerate((a, b, a, b, a, b))] == [False] * 4 + [True] * 2
    assert a.wait(("sign-in", "5.6.7.8"), 4, 60, t) == 0
    assert b.wait(("sign-in", "1.2.3.4"), 4, 60, t + 61) > 0        # most of the last minute still counts
    assert b.wait(("sign-in", "1.2.3.4"), 4, 60, t + 119) == 0
    got = []
    ts = [threading.Thread(target=lambda s=s: got.append(s.wait(("heavy", "ann"), 10, 60, t))) for s in (a, b) * 12]
    [x.start() for x in ts]
    [x.join() for x in ts]
    assert sum(g == 0 for g in got) == 10


@pytest.mark.skipif(not db.postgres() and os.environ.get("GEOPULSE_TEST_BACKEND") != "postgres", reason="PostgreSQL only")
def test_outlines_become_real_geometry(temp_db):
    from test_intelligence import add, box

    ev = add(temp_db, "D1", box(10, 50), "2023-01-01", "2023-06-01")
    with temp_db._connect() as c:
        ha = c.execute("SELECT ST_Area(geom::geography)/10000 FROM tm_events WHERE event_id=?", (ev["event_id"],)).fetchone()[0]
        plan = "\n".join(r[0] for r in c.execute("EXPLAIN SELECT 1 FROM tm_events WHERE geom && ST_MakeEnvelope(0, 0, 1, 1, 4326)"))
        c.execute("SET LOCAL enable_seqscan=off")
        plan = "\n".join(r[0] for r in c.execute("EXPLAIN SELECT 1 FROM tm_events WHERE geom && ST_MakeEnvelope(0, 0, 1, 1, 4326)"))
    assert 2.5 < ha < 4 and "idx_tm_events_geom" in plan
