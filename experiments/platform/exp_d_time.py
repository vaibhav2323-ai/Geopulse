"""Experiment D, first part: the four study regions one after the other through the running app, with time and memory of the worker process.
usage: exp_d_time.py <base url> <user> <password> <worker pid> <state.json> <time.json>"""

import json, sys, time
import requests
from exp_d_spec import REGIONS, MONITOR, investigation

BASE, USER, PW, PID, STATE, OUT = sys.argv[1:7]
s = requests.Session()
s.post(f"{BASE}/api/auth/login", json={"username": USER, "password": PW}).raise_for_status()
post = lambda p, b: (lambda r: (r.raise_for_status(), r.json())[1])(s.post(BASE + p, json=b))
rss = lambda: next(int(x.split()[1]) for x in open(f"/proc/{PID}/status") if x.startswith("VmRSS")) / 1048576
st, out = {}, {}
for name, (box, months) in REGIONS.items():
    t, peak, base = time.time(), 0.0, rss()
    inv = post("/api/investigations", investigation(name, box, months))
    while True:
        peak = max(peak, rss())
        job = s.get(f"{BASE}/api/jobs/{inv['investigation_id']}").json()
        if job["status"] not in ("queued", "running"):
            break
        time.sleep(0.5)
    out[name] = dict(
        status=job["status"], seconds=round(time.time() - t, 1), peak_gb=round(peak, 2), before_gb=round(base, 2)
    )
    print(name, out[name], flush=True)
    st[name] = dict(bbox=box, season_months=months, investigation=inv["investigation_id"])
    json.dump(out, open(OUT, "w"), indent=1)
    json.dump(st, open(STATE, "w"), indent=1)
for name, (box, months) in REGIONS.items():
    st[name] |= dict(
        prediction=post("/api/predictions", dict(name=name, bbox=box, horizons=[1, 2, 3, 5]))["job_id"],
        monitor=post("/api/monitors", MONITOR(name, box))["monitor_id"],
    )
json.dump(st, open(STATE, "w"), indent=1)
print("submitted", flush=True)
