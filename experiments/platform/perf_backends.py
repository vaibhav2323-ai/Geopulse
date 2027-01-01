"""SQLite and PostgreSQL side by side: do both give the same answers, and how fast is each?

  perf_backends.py seed DETECTIONS.pkl events.sqlite [COPIES]      real detections linked into events by the app, then copied to other places
  perf_backends.py run events.sqlite out.json                      reads the same pages from the database that GEOPULSE_DATABASE_URL names (or the file)
  perf_backends.py same a.json b.json                              compares the answers of two runs

The copies are for load only and say nothing about real change."""
import copy
import json
import os
from pathlib import Path
import pickle
import random
import statistics
import sys
import threading
import time

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "experiments" / "linking_study")]
os.environ.update(GEOPULSE_AUTH="off", GEOPULSE_LLM_URL="http://127.0.0.1:9", GEOPULSE_EMBED_URL="http://127.0.0.1:9", GEOPULSE_EMBEDDED_WORKER="0")
SKIP = {"utm", "before_mean", "after_mean", "objects", "other", "step", "unclear"}


def seed(pkl, out, copies="1"):
    from shapely.geometry import box, mapping, shape
    from shapely.ops import unary_union

    from terramind import event_store, rag
    from terramind.event_engine import process_detections

    event_store.DB_PATH = Path(out)
    event_store.init_db()
    data = {k: v for k, v in pickle.load(open(pkl, "rb")).items() if len(v["dets"]) <= 700}
    rng = random.Random(5)
    for n in range(int(copies)):
        for area, rec in data.items():
            dets = copy.deepcopy([{k: v for k, v in d.items() if k not in SKIP} for d in rec["dets"]])
            dx, dy = (0, 0) if not n else (rng.uniform(-20, 20), rng.uniform(-10, 10))
            move = lambda c: [c[0] + dx, c[1] + dy] if isinstance(c[0], float) else [move(x) for x in c]
            for i, d in enumerate(dets):
                d["detection_id"] += f"-{n}"
                d["geometry"] = {"type": d["geometry"]["type"], "coordinates": move(json.loads(json.dumps(d["geometry"]["coordinates"])))}
                for k in ("before", "after"):
                    d[k]["item_id"] = d[k]["item_id"] or d[k]["date"]
            b = unary_union([shape(d["geometry"]).envelope for d in dets]).bounds
            name, run = f"{area} copy {n}" if n else area, f"RUN-{area.replace('_', '')}{n}"
            roi = event_store.save_roi(name, json.loads(json.dumps(mapping(box(*b)))))
            res = process_detections(dets, [], roi_id=roi, roi_name=name, provenance={"run_id": run})
            for e in res["events"].values():
                event_store.upsert_change_event(e)
                rag.index_event(e)
            event_store.save_run(run, roi, {"geometry": mapping(box(*b)), "roi_name": name, "start": rec["dates"][0], "end": rec["dates"][-1]}, [{"date": x, "acquired_at": x} for x in rec["dates"]], {"detectors_run": ["cnn"]})
        print(n, event_store.count_change_events(), flush=True)
    with event_store._connect() as c:
        c.execute("ANALYZE")


def run(path, out):
    os.environ.update(TERRAMIND_DB_PATH=path, TERRAMIND_DATA_DIR=str(Path(path).parent / "data"))
    from fastapi.testclient import TestClient

    from terramind import event_store, intelligence, maptiles, memo, rag
    from terramind_api.main import app

    answers, times = {}, {}
    with TestClient(app) as c:
        ev = c.get("/api/events?page_size=3&sort=largest").json()["items"]
        eid, (lon, lat) = ev[0]["event_id"], ev[0]["centroid"]["coordinates"] if isinstance(ev[0].get("centroid"), dict) else (0, 0)
        mx, my = intelligence.mercator(lon, lat)
        region = c.get("/api/overview").json()["areas"][0]["name"]
        run_id = event_store.list_runs(limit=1)[0]["run_id"]
        circle = {"lon": lon, "lat": lat, "km": 5}
        pages = {
            "overview": ("GET", "/api/overview"), "overview of one area": ("GET", f"/api/overview?region={region}"), "events, first page": ("GET", "/api/events?page_size=50"), "events, page 20": ("GET", "/api/events?page_size=50&page=20"),
            "events by priority": ("GET", "/api/events?sort=priority&page_size=50"), "events, smallest": ("GET", "/api/events?sort=smallest&page_size=50"), "events, text search": ("GET", "/api/events?q=construction%20copy&page_size=50"),
            "events of a region": ("GET", f"/api/events?region={region}&page_size=50"), "events of one analysis": ("GET", f"/api/events?run_id={run_id}&page_size=50"), "events since 2020": ("GET", "/api/events?start=2020-01-01&min_area=0.5&page_size=50"),
            "one event": ("GET", f"/api/events/{eid}"), "event profile": ("GET", f"/api/events/{eid}/profile"), "within 5 km": ("POST", "/api/events/find", circle), "in a box": ("POST", "/api/events/find", {"bbox": [lon - 0.05, lat - 0.05, lon + 0.05, lat + 0.05]}),
            "sites within 5 km": ("POST", "/api/events/sites", circle), "best of the world": ("POST", "/api/events/find", {}), "download csv": ("GET", f"/api/events/export/csv?region={region}"), "download with history": ("GET", f"/api/events/export/json?region={region}"),
            "tile of the world": ("GET", "/api/map/events/0/0/0"), "tile of a city": ("GET", f"/api/map/events/10/{int(mx * 2**10)}/{int(my * 2**10)}"), "tile with outlines": ("GET", f"/api/map/events/14/{int(mx * 2**14)}/{int(my * 2**14)}"),
            "count question": ("POST", "/api/ask", {"question": "How many changes were there in 2020?"}), "largest question": ("POST", "/api/ask", {"question": "What are the largest changes?"}), "word search": ("GET", f"/api/ask/search?q=new construction in {area_word(region)}&k=10"),
            "jobs": ("GET", "/api/jobs"), "suggestions": ("GET", "/api/suggestions"),
        }

        def get(p):
            memo.clear()
            maptiles._cache.clear()
            r = c.request(p[0], p[1], json=p[2] if len(p) > 2 else None)
            assert r.status_code == 200, (p, r.status_code, r.text[:300])
            return r
        for name, p in pages.items():
            t = []
            r = get(p)
            for _ in range(5):
                a = time.perf_counter()
                r = get(p)
                t.append((time.perf_counter() - a) * 1000)
                if sum(t) > 4000:
                    break
            times[name] = round(statistics.median(t), 1)
            answers[name] = r.content.hex() if "tile" in name else r.text if "download" in name else r.json()
        one = event_store.get_change_event(eid)
        t = []
        for _ in range(20):
            a = time.perf_counter()
            event_store.upsert_change_event(one)
            t.append((time.perf_counter() - a) * 1000)
        times["save one event"] = round(statistics.median(t), 1)
        roi = one["roi_id"]
        a = time.perf_counter()
        event_store.load_events_for_association(roi, tuple(one["bbox"]))
        times["load an area for linking"] = round((time.perf_counter() - a) * 1000, 1)
        load = {}
        for readers, writers in ((1, 0), (8, 0), (8, 2)):
            load[f"{readers} readers, {writers} writers"] = many(event_store, intelligence, one, readers, writers)
    json.dump({"times_ms": times, "load": load, "answers": answers}, open(out, "w"))
    print(json.dumps(times, indent=1), json.dumps(load, indent=1))
    del rag


def area_word(region):
    return region.split()[0]


def many(store, intelligence, one, readers, writers, seconds=5):
    """Direct calls without the web server, so that the database is what is measured."""
    r_ms, w_ms, errors, stop = [], [], [], time.time() + seconds
    lon, lat = one["centroid"]["coordinates"]

    def work(ms, fn):
        while time.time() < stop:
            a = time.perf_counter()
            try:
                fn()
            except Exception as exc:
                errors.append(repr(exc)[:200])
            ms.append((time.perf_counter() - a) * 1000)
    acts = [lambda: store.list_change_events(limit=25), lambda: intelligence.find(bbox=(lon - .05, lat - .05, lon + .05, lat + .05)), lambda: store.get_change_event(one["event_id"]), lambda: store.count_change_events()]
    th = [threading.Thread(target=work, args=(r_ms, acts[i % 4])) for i in range(readers)] + [threading.Thread(target=work, args=(w_ms, lambda: store.upsert_change_event(one))) for _ in range(writers)]
    [t.start() for t in th]
    [t.join() for t in th]
    q = lambda v, p: round(sorted(v)[int(p * (len(v) - 1))], 1) if v else None
    return {"reads_per_s": round(len(r_ms) / seconds), "read_median_ms": q(r_ms, .5), "read_p95_ms": q(r_ms, .95), "writes_per_s": round(len(w_ms) / seconds), "write_p95_ms": q(w_ms, .95), "errors": errors[:3], "n_errors": len(errors)}


VOLATILE = {"created_at", "updated_at", "uptime_s", "score"}


def same(a, b):
    a, b = (json.load(open(p))["answers"] for p in (a, b))
    strip = lambda o: {k: strip(v) for k, v in o.items() if k not in VOLATILE} if isinstance(o, dict) else [strip(x) for x in o] if isinstance(o, list) else o
    bad = 0
    for k in a:
        ok = strip(a[k]) == strip(b[k])
        bad += not ok
        print(f"{k:<26} {'same' if ok else 'DIFFERENT'}")
        if not ok:
            print("   ", first_difference(strip(a[k]), strip(b[k])))
    return bad


def first_difference(a, b, at=""):
    if type(a) is not type(b):
        return at, str(a)[:120], str(b)[:120]
    if isinstance(a, dict):
        for k in {**a, **b}:
            if a.get(k) != b.get(k):
                return first_difference(a.get(k), b.get(k), f"{at}.{k}")
    if isinstance(a, list):
        for i, (x, y) in enumerate(zip(a, b)):
            if x != y:
                return first_difference(x, y, f"{at}[{i}]")
        return at, f"{len(a)} items", f"{len(b)} items"
    return at, str(a)[:120], str(b)[:120]


if __name__ == "__main__":
    sys.exit({"seed": seed, "run": run, "same": same}[sys.argv[1]](*sys.argv[2:]))
