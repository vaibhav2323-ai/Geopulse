"""Many people using the running server at once.   usage: perf_load.py <base url> <user> <password> <out.json> <label>
Each simulated person asks for the pages one after the other without a pause, which is much more than a real person does."""

import json, statistics, sys, threading, time
from pathlib import Path

import httpx

base, user, pw, out, label = sys.argv[1:6]
paths = (
    json.loads(sys.argv[6])
    if len(sys.argv) > 6
    else [
        "/api/events?limit=50",
        "/api/investigations",
        "/api/monitors",
        "/api/notifications?limit=1",
        "/api/events/TM-A7F61399BE",
    ]
)
cookies = httpx.post(base + "/api/auth/login", json={"username": user, "password": pw}, trust_env=False).cookies
res = {}
for people in (1, 10, 50):
    times, errors, stop = [], [], time.time() + 12

    def person():
        with httpx.Client(base_url=base, cookies=cookies, timeout=60, trust_env=False) as c:
            while time.time() < stop:
                for p in paths:
                    t = time.perf_counter()
                    r = c.get(p)
                    times.append((time.perf_counter() - t) * 1000)
                    if r.status_code != 200:
                        errors.append(r.status_code)

    th = [threading.Thread(target=person) for _ in range(people)]
    [t.start() for t in th]
    [t.join() for t in th]
    times.sort()
    res[people] = {
        "requests_per_second": round(len(times) / 12, 1),
        "median_ms": round(statistics.median(times)),
        "p95_ms": round(times[int(0.95 * len(times))]),
        "errors": len(errors),
    }
f = Path(out)
d = json.loads(f.read_text()) if f.exists() else {}
d[label] = res
f.write_text(json.dumps(d, indent=1))
print(res)
