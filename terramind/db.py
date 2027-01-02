"""One way to talk to both databases: SQLite for a single computer, PostgreSQL with PostGIS for servers.

`GEOPULSE_DATABASE_URL` chooses. Empty means SQLite files. With `postgresql://…` the shared workspace lives in the schema `geopulse` and every
private project in a schema of its own, so a query can never return rows of another project, exactly as with one SQLite file per project.

The application writes its SQL once, in the dialect both understand (`ON CONFLICT`, `RETURNING`, `FILTER`, `NULLS FIRST`). `to_postgres` changes the
few things that differ: the placeholder, `LIKE`, lists given as JSON. What cannot be said in both is a function here: `in_box`, `days_between`, `lock`."""
from __future__ import annotations

import atexit
from contextlib import contextmanager
from functools import lru_cache
import hashlib
import json
import math
import os
from pathlib import Path
import re
import sqlite3
import threading
from typing import Any, Callable, Iterator

URL_ENV = "GEOPULSE_DATABASE_URL"
TABLE_OF_WRITES = "gp_writes"                       # a sequence per schema that counts commits, see `stamp`
main_schema: Callable[[], str] = lambda: os.environ.get("GEOPULSE_DATABASE_SCHEMA", "geopulse")
_pool = None
_pool_lock = threading.Lock()

try:
    import psycopg
    IntegrityError: tuple = (sqlite3.IntegrityError, psycopg.errors.IntegrityError)
    Unavailable: tuple = (sqlite3.OperationalError, psycopg.OperationalError)
except ImportError:         # a single computer with SQLite does not need the PostgreSQL driver
    psycopg = None
    IntegrityError, Unavailable = (sqlite3.IntegrityError,), (sqlite3.OperationalError,)


def url() -> str:
    return os.environ.get(URL_ENV, "").strip()


def postgres() -> bool:
    return url().startswith(("postgres://", "postgresql://"))


def schema(project: str | None) -> str:
    return main_schema() + ("_" + project.lower().replace("-", "_") if project else "")


# ---------------------------------------------------------------- SQLite

class _Sqlite(sqlite3.Connection):
    """`with conn:` commits or rolls back (as in sqlite3) and also closes, so worker processes do not collect open files."""
    dialect = "sqlite"

    def __exit__(self, *exc):
        try:
            return super().__exit__(*exc)
        finally:
            self.close()

    def begin_write(self) -> None:
        """From here on no other process can write before this transaction ends."""
        self.execute("BEGIN IMMEDIATE")

    def healthy(self) -> bool:
        return self.execute("PRAGMA quick_check(1)").fetchone()[0] == "ok"


def sqlite(path: Path) -> _Sqlite:
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, timeout=30, factory=_Sqlite)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA synchronous = NORMAL")
    return conn


# ---------------------------------------------------------------- PostgreSQL

class Row(tuple):
    """Like sqlite3.Row: read by position or by name, `dict(row)` works."""
    __slots__ = ()
    _at: dict[str, int] = {}

    def __getitem__(self, k):
        return tuple.__getitem__(self, self._at[k] if isinstance(k, str) else k)

    def keys(self):
        return list(self._at)


@lru_cache(maxsize=1000)
def _row_class(names: tuple[str, ...]) -> type[Row]:
    return type("Row", (Row,), {"__slots__": (), "_at": {n: i for i, n in reversed(list(enumerate(names)))}})


def _rows(cursor):
    d = cursor.description
    return _row_class(tuple(c.name for c in d)) if d else tuple


_LITERAL = re.compile(r"('(?:[^']|'')*')")


@lru_cache(maxsize=2000)
def to_postgres(q: str) -> str:
    """The statement for PostgreSQL. Text in quotes stays as it is."""
    out = []
    for i, part in enumerate(_LITERAL.split(q)):
        part = part.replace("%", "%%")
        if i % 2 == 0:
            part = part.replace("json_each(?)", "jsonb_array_elements_text(CAST(? AS jsonb)) AS value")
            part = re.sub(r"\bLIKE\b", "ILIKE", part)
            part = re.sub(r"\bIS \?", "IS NOT DISTINCT FROM ?", part)
            part = re.sub(r"\bDESC\b(?! NULLS)", "DESC NULLS LAST", part)       # SQLite counts "no value" as the smallest
            part = re.sub(r"\bAS REAL\b", "AS DOUBLE PRECISION", part)
            part = part.replace(" IN ()", " IN (NULL)").replace("?", "%s")
        out.append(part)
    q = "".join(out)
    if re.match(r"\s*INSERT OR IGNORE INTO", q):
        q = re.sub(r"INSERT OR IGNORE INTO", "INSERT INTO", q, count=1) + " ON CONFLICT DO NOTHING"
    return q


def _arg(v):
    return int(v) if isinstance(v, bool) else v.replace("\x00", "") if isinstance(v, str) and "\x00" in v else v


_WRITES = re.compile(r"\s*(INSERT|UPDATE|DELETE|WITH .*(INSERT|UPDATE|DELETE))\b", re.I | re.S)


class _Postgres:
    """The part of sqlite3.Connection that GeoPulse uses, on a connection of the pool."""
    dialect = "postgres"

    def __init__(self, name: str):
        self.schema, self.raw, self.wrote, self.quiet = name, pool().getconn(), False, False
        try:
            if getattr(self.raw, "geopulse_schema", None) != name:
                self.raw.execute(psycopg.sql.SQL("SET search_path TO {}, public").format(psycopg.sql.Identifier(name)))
                self.raw.commit()
                self.raw.geopulse_schema = name
        except BaseException:
            self.close()
            raise

    def execute(self, q: str, args=()):
        cur = self.raw.execute(to_postgres(q), [_arg(v) for v in args])
        self.wrote = self.wrote or cur.rowcount > 0 and bool(_WRITES.match(q))      # looking for a job in an empty queue is not a change
        return cur

    def executemany(self, q: str, rows):
        rows = [[_arg(v) for v in r] for r in rows]
        cur = self.raw.cursor()
        if rows:
            self.wrote = True
            cur.executemany(to_postgres(q), rows)
        return cur

    def begin_write(self) -> None:
        """One writer per schema at a time, as in SQLite. Readers never wait. The lock ends with the transaction."""
        self.raw.execute("SELECT pg_advisory_xact_lock(%s)", [_key(self.schema + ":write")])

    def healthy(self) -> bool:
        return self.raw.execute("SELECT COUNT(*) FROM pg_index WHERE NOT indisvalid AND indrelid IN (SELECT oid FROM pg_class WHERE relnamespace=%s::regnamespace)", [f'"{self.schema}"']).fetchone()[0] == 0

    def commit(self) -> None:
        self.raw.commit()
        if self.wrote and not self.quiet:
            self.wrote = False
            try:
                self.raw.execute(f"SELECT nextval('{TABLE_OF_WRITES}')")
            except psycopg.errors.UndefinedTable:
                pass
            self.raw.commit()

    def rollback(self) -> None:
        self.wrote = False
        self.raw.rollback()

    def close(self) -> None:
        raw, self.raw = self.raw, None
        if raw is not None:
            pool().putconn(raw)         # an open transaction is rolled back by the pool

    def __enter__(self):
        return self

    def __exit__(self, kind, *_):
        try:
            self.rollback() if kind else self.commit()
        finally:
            self.close()
        return False

    def __del__(self):
        if getattr(self, "raw", None) is not None:
            self.close()


def connect_side(path: Path):
    """Limits, live workers and load (migrations.SIDE). Nothing written here counts as a change of the data."""
    from . import migrations

    if postgres():
        c = _Postgres(main_schema())
        c.quiet = True
        mark = c.schema
    else:
        c = sqlite(path.with_name("live.sqlite"))
        c.execute("PRAGMA synchronous = OFF")       # losing the last second of counters in a power cut does not matter
        mark = str(path.parent)
    if mark not in _side_ready:
        try:
            if c.dialect == "sqlite":
                c.execute("PRAGMA journal_mode = WAL")
            else:
                c.begin_write()
            migrations.side(c)
        except BaseException:
            c.close()
            raise
        _side_ready.add(mark)
    return c


_side_ready: set[str] = set()


def _key(name: str) -> int:
    return int.from_bytes(hashlib.sha256(name.encode()).digest()[:8], "big", signed=True)


def _configure(conn) -> None:
    from psycopg.types.numeric import FloatLoader

    conn.adapters.register_loader("numeric", FloatLoader)       # AVG and SUM of whole numbers arrive as numeric
    conn.row_factory = _rows


def pool():
    """One pool per process. GEOPULSE_DATABASE_POOL is the most connections it opens; a request that finds none waits up to 30 s."""
    global _pool
    if _pool is None:
        with _pool_lock:
            if _pool is None:
                if psycopg is None:
                    raise RuntimeError("PostgreSQL needs the driver: pip install 'psycopg[binary]' psycopg-pool")
                from psycopg_pool import ConnectionPool

                atexit.register(close_pool)
                _pool = ConnectionPool(url(), min_size=1, max_size=int(os.environ.get("GEOPULSE_DATABASE_POOL", "20")), timeout=30, max_idle=300, configure=_configure,
                                       check=ConnectionPool.check_connection, open=True, name="geopulse", kwargs={"connect_timeout": 10, "application_name": "geopulse"})
    return _pool


def connections() -> dict | None:
    """How many connections of the PostgreSQL server are open, over all its programs, and how this process uses its pool. None with SQLite, which has no server."""
    if not postgres():
        return None
    with pool().connection() as c:
        used, most = c.execute("SELECT (SELECT COUNT(*) FROM pg_stat_activity WHERE backend_type='client backend'), current_setting('max_connections')::int").fetchone()[:2]
    s = pool().get_stats()
    return {"open": used, "most": most, "pool_open": s.get("pool_size", 0), "pool_most": s.get("pool_max", 0), "waiting": s.get("requests_waiting", 0)}


def close_pool() -> None:
    global _pool
    if _pool is not None:
        _pool.close()
        _pool = None


def connect(path: Path, project: str | None):
    return _Postgres(schema(project)) if postgres() else sqlite(path)


# ---------------------------------------------------------------- what the two databases say differently

def in_box(column: str, bbox) -> tuple[str, list]:
    """`column` holds the row number of an event whose box touches west, south, east, north. Uses the R-tree of SQLite or the GiST index of PostGIS."""
    w, s, e, n = bbox
    if postgres():
        return f"{column} IN (SELECT rowid FROM tm_events WHERE geom && ST_MakeEnvelope(?, ?, ?, ?, 4326))", [float(w), float(s), float(e), float(n)]
    return f"{column} IN (SELECT id FROM tm_events_rtree WHERE max_lon>=? AND min_lon<=? AND max_lat>=? AND min_lat<=?)", [w, e, s, n]


def json_parts(column: str, paths: list[str]) -> str:
    """The named parts of a JSON column as one JSON list ("a" or "a.b"), taken out by the database. Large outlines stay there."""
    if postgres():
        return "CAST(jsonb_build_array(" + ", ".join(f"CAST({column} AS jsonb) #> '{{{p.replace('.', ',')}}}'" for p in paths) + ") AS text)"
    return f"json_extract({column}, " + ", ".join(f"'$.{p}'" for p in paths) + ")"


def days_between(a: str, b: str) -> str:
    """Days from date column a to date column b."""
    return f"(CAST({b} AS date)-CAST({a} AS date))" if postgres() else f"(julianday({b})-julianday({a}))"


def seconds_between(a: str, b: str) -> str:
    return f"EXTRACT(EPOCH FROM CAST({b} AS timestamptz)-CAST({a} AS timestamptz))" if postgres() else f"((julianday({b})-julianday({a}))*86400)"


def skip_locked() -> str:
    """Added to the query that picks a row to claim: in PostgreSQL several workers then take different rows instead of waiting for the same one."""
    return " FOR UPDATE SKIP LOCKED" if postgres() else ""


def size_bytes(project: str | None) -> int:
    """Space the tables and indexes of a project take in PostgreSQL. SQLite databases are files and are counted as such."""
    if not postgres():
        return 0
    with _Postgres(main_schema()) as c:
        return int(c.raw.execute("SELECT COALESCE(SUM(pg_total_relation_size(c.oid)), 0) FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace WHERE n.nspname=%s AND c.relkind='r'", [schema(project)]).fetchone()[0])


def stamp(path: Path, project: str | None) -> tuple:
    """Changes with every write to the project's database, by any process on any server."""
    if postgres():
        with _Postgres(schema(project)) as c:
            return (c.schema, c.raw.execute(f"SELECT last_value FROM {TABLE_OF_WRITES}").fetchone()[0])
    out: list[Any] = [str(path)]
    for f in (path, path.with_name(path.name + "-wal")):
        try:
            s = f.stat()
            out += [s.st_mtime_ns, s.st_size]
        except OSError:
            out += [0, 0]
    return tuple(out)


@contextmanager
def lock(name: str, path: Path, project: str | None, *, wait: bool = True) -> Iterator[bool]:
    """Only one holder at a time, over all threads, processes and (with PostgreSQL) servers. Ends by itself when the process dies.
    Yields False when `wait` is off and somebody else holds it."""
    if postgres():
        c = psycopg.connect(url(), autocommit=True, application_name="geopulse-lock")       # not from the pool: a long wait must not block requests
        try:
            k = _key(f"{schema(project)}:{name}")
            got = c.execute("SELECT pg_try_advisory_lock(%s)", [k]).fetchone()[0]
            if not got and wait:
                c.execute("SELECT pg_advisory_lock(%s)", [k])
                got = True
            yield got
        finally:
            c.close()
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    c = sqlite3.connect(path.with_name(f".{re.sub(r'[^a-z0-9]', '_', name.lower())}.lock"), timeout=3600 if wait else 0, isolation_level=None)
    try:
        try:
            c.execute("BEGIN EXCLUSIVE")
            got = True
        except sqlite3.OperationalError:
            if wait:
                raise
            got = False
        yield got
    finally:
        c.close()


# ---------------------------------------------------------------- tables

def ddl(stmt: str) -> str | None:
    """A CREATE or ALTER statement of the SQLite schema for PostgreSQL. Search and box tables and triggers return None: see `EXTRA`."""
    s = stmt.strip()
    if re.match(r"CREATE (VIRTUAL TABLE|TRIGGER)|INSERT INTO tm_events_rtree", s):
        return None
    s = re.sub(r"\bINTEGER PRIMARY KEY AUTOINCREMENT\b", "BIGINT GENERATED BY DEFAULT AS IDENTITY PRIMARY KEY", s)
    s = re.sub(r"\bTEXT NOT NULL UNIQUE COLLATE NOCASE\b", "CITEXT NOT NULL UNIQUE", s)
    s = re.sub(r"\)\s*WITHOUT ROWID", ")", s)
    if s.startswith(("CREATE TABLE", "ALTER TABLE")):
        s = re.sub(r"\bINTEGER\b", "BIGINT", s)
        s = re.sub(r"\bREAL\b", "DOUBLE PRECISION", s)
        s = re.sub(r"\bBLOB\b", "BYTEA", s)
        s = re.sub(r"\bTEXT\b", 'TEXT COLLATE "C"', s)          # the same order and comparison of text as SQLite
        s = re.sub(r"\b(ADD COLUMN|CREATE TABLE) (?!IF)", r"\1 IF NOT EXISTS ", s)
    return re.sub(r"\bDESC\b(?! NULLS)", "DESC NULLS LAST", s)


_GEOM = "geometry(Geometry, 4326) GENERATED ALWAYS AS (CASE WHEN geometry_geojson LIKE '{%' THEN ST_SetSRID(ST_GeomFromGeoJSON(geometry_geojson), 4326) END) STORED"
_WORDS = "regexp_replace({}, '[^[:alnum:]]+', ' ', 'g')"
_IDENTITY = "BIGINT GENERATED BY DEFAULT AS IDENTITY UNIQUE"
# What PostgreSQL needs besides the tables of each version. SQLite numbers every row by itself; here that number is a column.
EXTRA: dict[int, list[str]] = {
    2: [f"CREATE SEQUENCE IF NOT EXISTS {TABLE_OF_WRITES}", f"ALTER TABLE tm_events ADD COLUMN IF NOT EXISTS rowid {_IDENTITY}", f"ALTER TABLE tm_jobs ADD COLUMN IF NOT EXISTS rowid {_IDENTITY}",
        f"ALTER TABLE tm_events ADD COLUMN IF NOT EXISTS geom {_GEOM}", "CREATE INDEX IF NOT EXISTS idx_tm_events_geom ON tm_events USING gist (geom)",
        f"ALTER TABLE tm_rois ADD COLUMN IF NOT EXISTS geom {_GEOM}", "CREATE INDEX IF NOT EXISTS idx_tm_rois_geom ON tm_rois USING gist (geom)"],
    3: [f"ALTER TABLE gp_documents ADD COLUMN rowid {_IDENTITY}",
        f"ALTER TABLE gp_documents ADD COLUMN words tsvector GENERATED ALWAYS AS (setweight(to_tsvector('pg_catalog.english', {_WORDS.format('title')}), 'A') || setweight(to_tsvector('pg_catalog.english', {_WORDS.format('text')}), 'B')) STORED",
        "CREATE INDEX idx_gp_documents_words ON gp_documents USING gin (words)",
        f"ALTER TABLE gp_monitors ADD COLUMN geom {_GEOM}"],
    4: ["""CREATE OR REPLACE FUNCTION gp_event_deleted() RETURNS trigger LANGUAGE plpgsql SET search_path FROM CURRENT AS $$ BEGIN
           DELETE FROM gp_event_index WHERE id = old.rowid; DELETE FROM gp_run_events WHERE event_id = old.event_id;
           DELETE FROM gp_detections WHERE event_id = old.event_id; DELETE FROM gp_relations WHERE a = old.event_id OR b = old.event_id; RETURN NULL; END $$""",
        "CREATE TRIGGER gp_event_index_ad AFTER DELETE ON tm_events FOR EACH ROW EXECUTE FUNCTION gp_event_deleted()"],
}


def create_schema(project: str | None) -> None:
    """Schema and extensions. The extensions need rights that a normal account lacks, so an administrator may install them beforehand."""
    name = schema(project)
    with psycopg.connect(url()) as c:
        c.execute("SELECT pg_advisory_xact_lock(%s)", [_key("geopulse:create")])
        for ext in ("postgis", "citext"):
            if not c.execute("SELECT 1 FROM pg_extension WHERE extname=%s", [ext]).fetchone():
                c.execute(f"CREATE EXTENSION IF NOT EXISTS {ext}")
        c.execute(psycopg.sql.SQL("CREATE SCHEMA IF NOT EXISTS {}").format(psycopg.sql.Identifier(name)))


def drop_schema(project: str) -> None:
    """Removes a private project's tables for good. The shared workspace cannot be dropped this way."""
    if not project:
        raise ValueError("Only a private project can be removed.")
    with psycopg.connect(url()) as c:
        c.execute(psycopg.sql.SQL("DROP SCHEMA IF EXISTS {} CASCADE").format(psycopg.sql.Identifier(schema(project))))


# Word search. SQLite: FTS5 with BM25. PostgreSQL has no BM25, so the same idea is written out: a rare word counts more than a frequent one,
# repeated words count less each time, long records count less. A word that stands in more than half of the records ("construction") gets a weight near zero,
# but reading and ranking its records took nearly all the time. So such words are left out as long as the question holds a rarer one that is found.
_PG_COUNT = """SELECT w, CAST(CAST(t AS tsquery) AS text), (SELECT COUNT(*) FROM gp_documents d WHERE d.words @@ t) n
    FROM (SELECT w, plainto_tsquery('pg_catalog.english', w) t FROM unnest(CAST(%s AS text[])) w) q WHERE numnode(t) > 0"""
_PG_SEARCH = """SELECT d.rowid FROM gp_documents d WHERE d.words @@ CAST(%s AS tsquery)
    ORDER BY (SELECT SUM(x.idf * ts_rank('{0,0,0.5,1}', d.words, CAST(x.t AS tsquery), 1)) FROM unnest(CAST(%s AS text[]), CAST(%s AS float8[])) AS x(t, idf)) DESC, d.rowid"""


def _pg_words(conn, words: list[str], every: bool) -> Iterator[int]:
    n = conn.raw.execute("SELECT COUNT(*) FROM gp_documents").fetchone()[0]
    found = {t: k for _, t, k in conn.raw.execute(_PG_COUNT, [words]).fetchall() if k}        # two forms of one word are one
    if not found:
        return iter(())
    few = n if every else max(0.5 * n, min(found.values()))
    use = {t: math.log(1 + (n - k + 0.5) / (k + 0.5)) for t, k in found.items() if k <= few}
    return (r[0] for r in conn.raw.execute(_PG_SEARCH, [" | ".join(f"({t})" for t in use), list(use), list(use.values())]))


def search_words(conn, words: list[str], every: bool = False) -> Iterator[int]:
    """Row numbers of the records that hold at least one of the words, best first. `every`: also those that hold only a very frequent one (PostgreSQL leaves them out)."""
    words = list(dict.fromkeys(words))
    if conn.dialect == "postgres":
        return _pg_words(conn, words, every)
    return (r[0] for r in conn.execute("SELECT rowid FROM gp_documents_fts WHERE gp_documents_fts MATCH ? ORDER BY bm25(gp_documents_fts, 2.0, 1.0)", (" OR ".join(f'"{w}"' for w in words),)))


def as_list(values) -> str:
    """A list for `IN (SELECT value FROM json_each(?))`, of any length."""
    return json.dumps(list(values))
