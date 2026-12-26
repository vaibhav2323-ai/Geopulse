"""How fast are the everyday database and search calls as the number of events grows?   usage: perf_scale.py <events.sqlite> <out.json> [sizes…]
Real event records are copied to random positions on land-like latitudes. This is a load test: the copies say nothing about real change."""

import json, os, random, sqlite3, statistics, sys, tempfile, time
from pathlib import Path

import numpy as np

import paths  # noqa: F401
from terramind import event_store, llm, rag

SRC, OUT, SIZES = Path(sys.argv[1]), Path(sys.argv[2]), [int(x) for x in sys.argv[3:]] or [3_600, 50_000, 200_000]
random.seed(1)
rng = np.random.default_rng(1)


def shift(geom, dx, dy):
    f = lambda c: [round(c[0] + dx, 6), round(c[1] + dy, 6)] if isinstance(c[0], (int, float)) else [f(x) for x in c]
    return geom | {"coordinates": f(geom["coordinates"])}


def build(path: Path, n: int) -> None:
    with sqlite3.connect(SRC) as s, sqlite3.connect(path) as d:
        s.backup(d)
    c = sqlite3.connect(path)
    c.row_factory = sqlite3.Row
    ev = c.execute("SELECT * FROM tm_events").fetchall()
    docs = {r["ref_id"]: r for r in c.execute("SELECT * FROM gp_documents WHERE kind='event'")}
    ec, dc = [x for x in ev[0].keys()], [x for x in next(iter(docs.values())).keys()]
    rows, drows = [], []
    for i in range(max(0, n - len(ev))):
        e = dict(ev[i % len(ev)])
        dx, dy = random.uniform(-170, 170) - e["min_lon"], random.uniform(-55, 70) - e["min_lat"]
        new = f"TM-L{i:09d}"
        old = e["event_id"]
        doc = json.loads(e["doc_json"].replace(old, new))
        doc["geometry"] = shift(doc["geometry"], dx, dy)
        doc["bbox"] = [doc["bbox"][0] + dx, doc["bbox"][1] + dy, doc["bbox"][2] + dx, doc["bbox"][3] + dy]
        e |= {
            "event_id": new,
            "roi_id": f"ROI-{i % 500}",
            "min_lon": e["min_lon"] + dx,
            "max_lon": e["max_lon"] + dx,
            "min_lat": e["min_lat"] + dy,
            "max_lat": e["max_lat"] + dy,
            "geometry_geojson": json.dumps(doc["geometry"]),
            "doc_json": json.dumps(doc),
        }
        rows.append([e[k] for k in ec])
        if old in docs:
            r = dict(docs[old])
            r |= {
                "doc_id": f"DOC-L{i}",
                "ref_id": new,
                "title": r["title"].replace(old, new),
                "text": r["text"].replace(old, new),
                "min_lon": e["min_lon"],
                "max_lon": e["max_lon"],
                "min_lat": e["min_lat"],
                "max_lat": e["max_lat"],
            }
            if r["embedding"]:
                v = np.frombuffer(r["embedding"], np.float32) + rng.normal(0, 0.01, 768).astype(np.float32)
                r["embedding"] = (v / np.linalg.norm(v)).astype(np.float32).tobytes()
            drows.append([r[k] for k in dc])
        if len(rows) == 5000 or i == n - len(ev) - 1:
            c.executemany(f"INSERT INTO tm_events({','.join(ec)}) VALUES ({','.join('?' * len(ec))})", rows)
            c.executemany(f"INSERT INTO gp_documents({','.join(dc)}) VALUES ({','.join('?' * len(dc))})", drows)
            c.commit()
            rows, drows = [], []
    if c.execute(
        "SELECT 1 FROM sqlite_master WHERE name='gp_event_index'"
    ).fetchone():  # version 1.1: the small tables, moved the same way
        from terramind.intelligence import mercator

        cols = [r[1] for r in c.execute("PRAGMA table_info(gp_event_index)")]
        src = {r["event_id"]: dict(r) for r in c.execute("SELECT * FROM gp_event_index")}
        dets = {}
        for r in c.execute("SELECT * FROM gp_detections"):
            dets.setdefault(r["event_id"], []).append(tuple(r)[1:])
        out, det = [], []
        for r in c.execute(
            "SELECT rowid, event_id, min_lon, min_lat, max_lon, max_lat, roi_id FROM tm_events WHERE event_id LIKE 'TM-L%'"
        ).fetchall():
            old = ev[int(r["event_id"][4:]) % len(ev)]["event_id"]
            lon, lat = (r["min_lon"] + r["max_lon"]) / 2, (r["min_lat"] + r["max_lat"]) / 2
            mx, my = mercator(lon, lat)
            out.append(
                tuple(
                    (
                        src[old]
                        | dict(
                            id=r["rowid"], event_id=r["event_id"], lon=lon, lat=lat, mx=mx, my=my, roi_id=r["roi_id"]
                        )
                    )[k]
                    for k in cols
                )
            )
            det += [(r["event_id"], *d) for d in dets.get(old, [])]
        c.executemany(f"INSERT INTO gp_event_index VALUES ({','.join('?' * len(cols))})", out)
        c.executemany("INSERT INTO gp_detections VALUES (?,?,?,?,?,?,?,?)", det)
        c.commit()
    c.close()


def ms(fn, n=7):
    fn()
    t = []
    for _ in range(n):
        a = time.perf_counter()
        fn()
        t.append((time.perf_counter() - a) * 1000)
    return round(statistics.median(t), 1)


query = rng.normal(size=768).astype(np.float32)
query /= np.linalg.norm(query)
llm.embed = lambda texts, query_=False, **k: np.stack(
    [query] * len(texts)
)  # the time of the embedding model is measured elsewhere
out = json.loads(OUT.read_text()) if OUT.exists() else {}
label = os.environ.get("LABEL", "before")
out.setdefault(label, {})
with tempfile.TemporaryDirectory() as tmp:
    for n in SIZES:
        p = Path(tmp) / f"{n}.sqlite"
        build(p, n)
        event_store.DB_PATH = p
        if os.environ.get("MIGRATE"):
            event_store.init_db()
        run = event_store.list_runs(limit=1)[0]["run_id"]
        nm = (73.0, 18.95, 73.07, 19.02)
        one = event_store.list_change_events(limit=1)[0]
        t0 = time.perf_counter()
        (rag._load if hasattr(rag, "_load") else rag._vectors)()
        cold = time.perf_counter() - t0
        out[label][str(n)] = r = {
            "database_mb": round(p.stat().st_size / 1e6),
            "events in a city": ms(lambda: event_store.list_change_events(bbox=nm, limit=200)),
            "first page of all events": ms(lambda: event_store.list_change_events(limit=50)),
            "count of all events": ms(lambda: event_store.count_change_events()),
            "events of one analysis": ms(lambda: event_store.list_change_events(run_id=run, limit=50), 3),
            "one event with history": ms(lambda: event_store.get_change_event(one["event_id"])),
            "save one event": ms(lambda: event_store.upsert_change_event(one)),
            "search in a city": ms(lambda: rag.retrieve("new buildings", bbox=list(nm), understand_question=False)),
            "search in the whole world": ms(
                lambda: rag.retrieve("new buildings near the river", understand_question=False), 3
            ),
            "first search after a start (s)": round(cold, 2),
            "vector memory_mb": round(
                (rag._index.vec.nbytes if hasattr(rag, "_index") else len(rag._matrix["ids"]) * 768 * 4) / 1e6
            ),
        }
        if hasattr(rag, "_index"):
            from terramind import intelligence as I, maptiles as M

            fresh = lambda z, x, y: (M._cache.clear(), M.tile(z, x, y))
            mx, my = I.mercator(73.06, 19.02)
            r |= {
                "map tile, whole world": ms(lambda: fresh(0, 0, 0)),
                "map tile, city with outlines": ms(lambda: fresh(13, int(mx * 2**13), int(my * 2**13))),
                "best events within 5 km": ms(lambda: I.find(near=(73.06, 19.02, 5))),
                "best events of the world": ms(lambda: I.find()),
                "similar events": ms(lambda: I.similar(one["event_id"])),
                "events per year, whole world": ms(lambda: I.timeline(), 3),
            }
        print(n, json.dumps(r))
        p.unlink()
        OUT.write_text(json.dumps(out, indent=1))
