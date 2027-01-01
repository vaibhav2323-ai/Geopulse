"""Moves GeoPulse between SQLite and PostgreSQL with PostGIS, in both directions, and proves that nothing was lost.

  to PostgreSQL:   migrate_to_postgis.py --to "postgresql://user@host/dbname" [--from data/events.sqlite] [--replace]
  back to SQLite:  migrate_to_postgis.py --to "postgresql://…" --back new_folder/events.sqlite
  only compare:    migrate_to_postgis.py --to "postgresql://…" --check-only

The side that is read is never changed. The tables are those the application itself creates, so after the copy GeoPulse runs on the other database when
GEOPULSE_DATABASE_URL is set (or removed). The shared workspace is the schema `geopulse`, every private project a schema of its own. Every table is
compared by its number of rows and a checksum over all values; when one differs, that database is rolled back and the script ends with an error.
Stop the server and the worker first, so that nothing is written between the copy and the switch. Results folders are files and stay where they are."""
from __future__ import annotations

import argparse
import hashlib
import os
from pathlib import Path
import re
import sqlite3
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import psycopg
from psycopg import sql

from terramind import db, event_store, migrations

NUMBERED = ("tm_events", "tm_jobs", "gp_documents")         # tables whose SQLite row number is used as a key
I = sql.Identifier


def tables(src: sqlite3.Connection) -> dict[str, list[str]]:
    """Ordinary tables with their columns, a table after the ones it points to. Search and box tables are left out: each database builds its own."""
    rows = src.execute("SELECT name, sql FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name").fetchall()
    virtual = [n for n, s in rows if (s or "").upper().startswith("CREATE VIRTUAL")]
    left = [n for n, _ in rows if n not in virtual and not any(re.fullmatch(re.escape(v) + r"_\w+", n) for v in virtual)]
    needs = {t: {r[2] for r in src.execute(f'PRAGMA foreign_key_list("{t}")')} - {t} for t in left}
    out: dict[str, list[str]] = {}
    while left:
        t = next(t for t in left if needs[t] <= set(out))
        left.remove(t)
        out[t] = (["rowid"] if t in NUMBERED else []) + [r[1] for r in src.execute(f'PRAGMA table_info("{t}")')]
    return out


def checksum(rows) -> tuple[int, str]:
    """Number of rows and a checksum that does not depend on their order."""
    n, total = 0, 0
    for r in rows:
        h = hashlib.sha256()
        for v in r:
            v = float(v) + 0.0 if isinstance(v, (int, float)) else bytes(v) if isinstance(v, (bytes, memoryview)) else v      # 3 and 3.0 are the same number
            h.update((v.hex() if isinstance(v, (bytes, float)) else repr(v)).encode() + b"\x1f")
        n, total = n + 1, (total + int.from_bytes(h.digest()[:16], "big")) % (1 << 128)
    return n, f"{total:032x}"


def read_lite(src: sqlite3.Connection, t: str, cols: list[str]):
    return src.execute(f'SELECT {", ".join(chr(34) + c + chr(34) for c in cols)} FROM "{t}"')


def read_pg(pg: psycopg.Connection, schema: str, t: str, cols: list[str]):
    with pg.cursor(f"read_{t}") as cur:         # reads in steps, so a large table needs little memory
        cur.itersize = 2000
        yield from cur.execute(sql.SQL("SELECT {} FROM {}").format(sql.SQL(", ").join(map(I, cols)), I(schema, t)))


def compare(src, pg, schema: str, todo: dict[str, list[str]]) -> list[str]:
    wrong = []
    for t, cols in todo.items():
        a, b = checksum(read_lite(src, t, cols)), checksum(read_pg(pg, schema, t, cols))
        print(f"  {t:<22}{a[0]:>9}{b[0]:>9}  {'same' if a == b else 'DIFFERENT'}")
        if a != b:
            wrong.append(t)
    for t in ("tm_events", "tm_rois", "gp_monitors"):
        n = pg.execute(sql.SQL("SELECT COUNT(*) FROM {} WHERE geometry_geojson LIKE '{{%' AND (geom IS NULL OR ST_IsEmpty(geom))").format(I(schema, t))).fetchone()[0]
        if n:
            wrong.append(f"{t}: {n} outlines could not be read")
    return wrong


def fill_pg(src, pg, schema: str, todo: dict[str, list[str]]) -> None:
    for t in reversed(list(todo)):
        pg.execute(sql.SQL("DELETE FROM {}").format(I(schema, t)))
    for t, cols in todo.items():
        with pg.cursor().copy(sql.SQL("COPY {} ({}) FROM STDIN").format(I(schema, t), sql.SQL(", ").join(map(I, cols)))) as out:
            for r in read_lite(src, t, cols):
                out.write_row(r)
        for (c,) in pg.execute("SELECT column_name FROM information_schema.columns WHERE table_schema=%s AND table_name=%s AND is_identity='YES'", (schema, t)).fetchall():
            pg.execute(sql.SQL("SELECT setval(pg_get_serial_sequence({}, {}), COALESCE(MAX({}), 0) + 1, false) FROM {}").format(sql.Literal(f'"{schema}"."{t}"'), sql.Literal(c), I(c), I(schema, t)))
        pg.execute(sql.SQL("ANALYZE {}").format(I(schema, t)))


def fill_lite(dst: sqlite3.Connection, pg, schema: str, todo: dict[str, list[str]]) -> None:
    for t in reversed(list(todo)):
        dst.execute(f'DELETE FROM "{t}"')
    for t, cols in todo.items():
        dst.executemany(f'INSERT INTO "{t}"({", ".join(chr(34) + c + chr(34) for c in cols)}) VALUES ({",".join("?" * len(cols))})', read_pg(pg, schema, t, cols))


def has_rows(pg, schema: str) -> bool:
    there = pg.execute("SELECT to_regclass(%s)", (f'"{schema}".tm_events',)).fetchone()[0]
    return bool(there) and any(pg.execute(sql.SQL("SELECT EXISTS (SELECT 1 FROM {})").format(I(schema, t))).fetchone()[0] for t in ("tm_events", "tm_rois", "tm_jobs", "gp_users"))


def create(path: Path, project: str | None, postgres: bool) -> None:
    """Empty tables, made by the application's own code."""
    url, before = os.environ.pop(db.URL_ENV, ""), (event_store.DB_PATH, event_store.PROJECT.set(project))
    event_store.DB_PATH = path if project is None else path.parents[2] / path.name
    if postgres:
        os.environ[db.URL_ENV] = url
    try:
        event_store.init_db()
    finally:
        os.environ[db.URL_ENV] = url
        event_store.DB_PATH = before[0]
        event_store.PROJECT.reset(before[1])


def move(path: Path, project: str | None, a) -> bool:
    t0, schema = time.monotonic(), db.schema(project)
    if a.back:
        create(path, project, postgres=False)
    lite = sqlite3.connect(path) if a.back else sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    try:
        if not a.back:
            v = migrations.current_version(lite)
            if v != migrations.LATEST:
                sys.exit(f"{path} has version {v} of the tables, this program needs {migrations.LATEST}. Start GeoPulse once with this database, then try again.")
            lite.execute("BEGIN")       # one consistent state
        todo = tables(lite)
        with psycopg.connect(db.url()) as pg:       # commits at the end, rolls back on an error
            print(f"{project or 'shared workspace'}: {'PostgreSQL to SQLite' if a.back else 'SQLite to PostgreSQL'}, schema {schema}\n  {'table':<22}{'SQLite':>9}{'PostGIS':>9}")
            if a.back:
                fill_lite(lite, pg, schema, todo)
            elif not a.check_only:
                if has_rows(pg, schema) and not a.replace:
                    sys.exit(f"The schema {schema} holds data already. Use --replace to write it again.")
                pg.commit()
                create(path, project, postgres=True)
                fill_pg(lite, pg, schema, todo)
            wrong = compare(lite, pg, schema, todo)
            if wrong:
                pg.rollback()
                lite.rollback()
            elif a.back:
                lite.commit()
    finally:
        lite.close()
    print(f"  {'FAILED: ' + ', '.join(wrong) if wrong else 'All tables are identical.'} {time.monotonic() - t0:.1f} s\n")
    return not wrong


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--from", dest="source", default=os.environ.get("TERRAMIND_DB_PATH", "data/events.sqlite"))
    p.add_argument("--to", default=os.environ.get(db.URL_ENV) or os.environ.get("GEOPULSE_POSTGRES_URL"), help="or set GEOPULSE_DATABASE_URL, so that a password is not in the command history")
    p.add_argument("--replace", action="store_true", help="write over the rows an earlier copy left in PostgreSQL")
    p.add_argument("--check-only", action="store_true", help="compare both sides without writing")
    p.add_argument("--back", type=Path, help="write a new SQLite database from PostgreSQL; the file must not exist")
    a = p.parse_args()
    if not a.to:
        sys.exit("Name the PostgreSQL database with --to or GEOPULSE_DATABASE_URL.")
    os.environ[db.URL_ENV] = a.to
    if a.back:
        if a.back.exists():
            sys.exit(f"{a.back} exists already. Choose a new file.")
        with psycopg.connect(a.to) as pg:
            pids = [r[0] for r in pg.execute(sql.SQL("SELECT project_id FROM {} ORDER BY 1").format(I(db.schema(None), "gp_projects")))]
        todo = [(a.back, None)] + [(a.back.parent / "projects" / p / a.back.name, p) for p in pids]
    else:
        src = Path(a.source)
        if not src.is_file():
            sys.exit(f"There is no database at {src}.")
        todo = [(src, None)] + [(f, f.parent.name) for f in sorted((src.parent / "projects").glob(f"PRJ-*/{src.name}"))]
    try:
        return 0 if all([move(f, pid, a) for f, pid in todo]) else 1
    finally:
        db.close_pool()


if __name__ == "__main__":
    sys.exit(main())
