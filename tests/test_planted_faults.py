"""Behaviour that no test of version 1.2.0 protected. Most were found by planting 14 faults in the code that passed unnoticed."""
import importlib.util
import sqlite3
from pathlib import Path

import numpy as np
import pytest


def _backup_script():
    spec = importlib.util.spec_from_file_location("backup_script", Path(__file__).resolve().parents[1] / "scripts" / "backup.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def test_a_damaged_backup_is_refused_and_removed(tmp_path):
    b, db, folder = _backup_script(), tmp_path / "a.sqlite", tmp_path / "backups"
    c = sqlite3.connect(db)
    c.execute("CREATE TABLE t(a INTEGER, b TEXT)")
    c.executemany("INSERT INTO t VALUES (?,?)", [(i, "x" * 200) for i in range(2000)])
    c.execute("CREATE INDEX i ON t(a)")
    c.commit(); c.close()
    good = b.backup(db, folder, 3)
    assert sqlite3.connect(good).execute("SELECT count(*) FROM t").fetchone()[0] == 2000
    raw = bytearray(db.read_bytes())
    raw[len(raw) // 2: len(raw) // 2 + 3000] = b"\x07" * 3000
    db.write_bytes(raw)
    with pytest.raises((RuntimeError, sqlite3.DatabaseError)):
        b.backup(db, folder, 3)
    assert list(folder.iterdir()) == [good]


def test_radar_noise_is_smoothed_and_an_edge_stays():
    from terramind.sar_service import lee_filter

    speckle = np.random.default_rng(1).gamma(4.4, 1 / 4.4, (80, 80))
    ground = np.where(np.arange(80) < 40, 0.05, 0.5)[None, :]
    out = lee_filter(ground * speckle)
    for part, level in ((slice(5, 35), 0.05), (slice(45, 75), 0.5)):
        assert out[:, part].std() < 0.5 * (ground * speckle)[:, part].std()
        assert out[:, part].mean() == pytest.approx(level, rel=0.05)


def test_the_forecast_range_holds_four_of_five_outcomes():
    from terramind.forecasting import half_width

    errors = np.random.default_rng(2).normal(0, 0.1, 2000)
    width = half_width([(91, e, 0.0) for e in errors[:1000]], 91)
    assert np.mean(np.abs(errors[1000:]) <= width) == pytest.approx(0.80, abs=0.04)


def test_servers_that_start_together_create_one_first_account(temp_db, monkeypatch, tmp_path):
    """Found in the staging drill: on an empty PostgreSQL the slower server crashed."""
    import threading

    from terramind import accounts

    monkeypatch.setenv("GEOPULSE_ADMIN_USER", "admin")
    monkeypatch.setenv("GEOPULSE_ADMIN_PASSWORD", "a-long-first-pass-7")
    gate, errors = threading.Barrier(6), []

    def start():
        gate.wait()
        try:
            accounts.bootstrap(tmp_path)
        except Exception as exc:
            errors.append(exc)

    threads = [threading.Thread(target=start) for _ in range(6)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert not errors and [u["username"] for u in accounts.list_users()] == ["admin"]
