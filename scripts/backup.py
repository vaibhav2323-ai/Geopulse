"""Consistent copy of the running database (SQLite online backup), checked after writing.
usage: backup.py [--every-hours 24] [--keep 7]   Without --every-hours it runs once."""
import argparse, os, sqlite3, time
from datetime import datetime, timezone
from pathlib import Path


def backup(db: Path, folder: Path, keep: int) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    out = folder / f"events_{datetime.now(timezone.utc):%Y%m%dT%H%M%SZ}.sqlite"
    part = out.with_suffix(".part")          # gets its final name only after the check, so that a damaged copy is never taken for a good one
    try:
        src, dst = sqlite3.connect(db), sqlite3.connect(part)
        try:
            src.backup(dst)
            if dst.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                raise RuntimeError("the backup failed its integrity check")
        finally:
            src.close(); dst.close()
        part.replace(out)
    finally:
        part.unlink(missing_ok=True)
    for old in sorted(folder.glob("events_*.sqlite"))[:-keep]:
        old.unlink()
    return out


if __name__ == "__main__":
    a = argparse.ArgumentParser()
    a.add_argument("--every-hours", type=float); a.add_argument("--keep", type=int, default=7)
    a = a.parse_args()
    db = Path(os.environ.get("TERRAMIND_DB_PATH", "data/events.sqlite"))
    while True:
        try:
            print("Backup written:", backup(db, db.parent / "backups", max(1, a.keep)), flush=True)
            for p in sorted((db.parent / "projects").glob("PRJ-*/events.sqlite")):      # every private project has its own database
                print("Backup written:", backup(p, db.parent / "backups" / p.parent.name, max(1, a.keep)), flush=True)
        except Exception as exc:
            print("Backup failed:", exc, flush=True)
            if not a.every_hours:
                raise SystemExit(1)
        if not a.every_hours:
            break
        time.sleep(a.every_hours * 3600)
