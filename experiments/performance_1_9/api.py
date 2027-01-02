"""Times what the pages ask the server for, one request at a time: the first answer, the middle of the next ones, and the size over the line.

    python experiments/performance_1_9/api.py http://localhost:8100 out.json [--concurrent 8]

The server should have been started just before, without a sign-in and without request limits, on a copy of the data. Only the Python standard library is needed."""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
import json
import math
import statistics
import time
import urllib.error
import urllib.request


def tile(lon: float, lat: float, z: int) -> str:
    n = 2 ** z
    return f"{z}/{int((lon + 180) / 360 * n)}/{int((1 - math.asinh(math.tan(math.radians(lat))) / math.pi) / 2 * n)}"


def cases(ask) -> dict[str, tuple]:
    first = json.loads(ask("/api/events?page_size=1"))["items"][0]
    eid, (lon, lat) = first["event_id"], first["centroid"]["coordinates"]
    box = lambda d: [lon - d, lat - d, lon + d, lat + d]
    town, land = box(0.06), box(0.5)
    area = {"type": "Polygon", "coordinates": [[[town[0], town[1]], [town[2], town[1]], [town[2], town[3]], [town[0], town[3]], [town[0], town[1]]]]}
    c: dict[str, tuple] = {
        "overview": ("/api/overview",), "overview, one kind": ("/api/overview?family=building",), "insights": ("/api/insights",), "areas": ("/api/areas",),
        "changes, page 1": ("/api/events?page_size=50",), "changes, by size": ("/api/events?page_size=50&sort=largest",), "changes, page 40": ("/api/events?page_size=50&page=40",),
        "changes, search": ("/api/events?page_size=50&q=pune",), "changes, one kind": ("/api/events?page_size=50&family=vegetation",),
        "change": (f"/api/events/{eid}",), "change, profile": (f"/api/events/{eid}/profile",), "change, insight": (f"/api/events/{eid}/insight",),
        "map list, town": ("/api/events/find", {"bbox": town, "limit": 40}), "map list, land": ("/api/events/find", {"bbox": land, "limit": 40}),
        "map top 10, town": ("/api/events/sites", {"bbox": town, "limit": 10}), "map top 10, land": ("/api/events/sites", {"bbox": land, "limit": 10}),
        "area answer": ("/api/events/overview", {"geometry": area, "name": "x"}), "search box": ("/api/search?q=pune",), "analyses": ("/api/analyses",), "activity": ("/api/activity",),
        "jobs": ("/api/jobs?limit=30",), "notifications": ("/api/notifications",), "suggestions": ("/api/suggestions",), "reports": ("/api/area-reports",), "regions": ("/api/regions/summary",),
        "system": ("/api/system/status",), "projects": ("/api/projects",), "export csv": ("/api/events/export/csv",), "ready": ("/api/health/ready",),
        "ask: how many": ("/api/ask/search?q=new+buildings+in+Hinjawadi",),
    }
    for z in (8, 10, 12, 14):
        c[f"map tile, zoom {z}"] = (f"/api/map/events/{tile(lon, lat, z)}",)
    return c


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("base"); p.add_argument("out"); p.add_argument("--repeat", type=int, default=7); p.add_argument("--concurrent", type=int, default=0)
    a = p.parse_args()

    def ask(path: str, body=None) -> bytes:
        r = urllib.request.Request(a.base + path, None if body is None else json.dumps(body).encode(), {"Content-Type": "application/json", "Accept-Encoding": "gzip", "X-Requested-With": "x"})
        with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(r, timeout=120) as x:
            raw = x.read()
            ask.size = len(raw)
            if x.headers.get("Content-Encoding") == "gzip":
                import gzip
                raw = gzip.decompress(raw)
            return raw
    out = {}
    for name, c in cases(ask).items():
        try:
            t = []
            for _ in range(a.repeat):
                s = time.perf_counter(); ask(*c); t.append(1000 * (time.perf_counter() - s))
                if sum(t) > 12_000:
                    break
            out[name] = {"first_ms": round(t[0], 1), "next_ms": round(statistics.median(t[1:] or t), 1), "kb": round(ask.size / 1024, 1)}
        except (urllib.error.HTTPError, OSError) as e:
            out[name] = {"error": f"{e} {e.read()[:200] if hasattr(e, 'read') else ''}"}
        print(f"{name:22}", out[name], flush=True)
    if a.concurrent:
        todo = [c for n, c in cases(ask).items() if not n.startswith("export")] * 3
        def one(c):
            s = time.perf_counter(); ask(*c); return 1000 * (time.perf_counter() - s)
        s = time.perf_counter()
        with ThreadPoolExecutor(a.concurrent) as ex:
            t = sorted(ex.map(one, todo))
        out[f"{a.concurrent} at a time"] = {"requests": len(t), "seconds": round(time.perf_counter() - s, 2), "middle_ms": round(t[len(t) // 2]), "slowest_5_percent_ms": round(t[int(len(t) * .95)])}
        print(out[f"{a.concurrent} at a time"])
    json.dump(out, open(a.out, "w"), indent=1)


if __name__ == "__main__":
    main()
