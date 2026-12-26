"""Functional tests of the running app in different countries and kinds of land. They show that the pipeline works there;
they do NOT measure how correct the detected changes are (no ground truth is used).
usage: global_tests.py <base url> <user> <password> <out.json> [start|collect]"""

import json, sys, time
import requests

BASE, USER, PW, OUT, MODE = sys.argv[1:6]
# (search text, expected country code, kind of land, half size in km, detectors, what should happen)
CASES = [
    ("Nairobi", "KE", "city", 2, ["index", "cnn", "sar"], "ok"),
    ("São Paulo", "BR", "city", 2, ["index", "cnn"], "ok"),
    ("東京", "JP", "city", 2, ["index", "cnn"], "ok"),
    ("Dubai", "AE", "coastal city", 2, ["index", "cnn"], "ok"),
    ("Lagos", "NG", "coastal city", 2, ["index", "sar"], "ok"),
    ("Berlin", "DE", "city", 2, ["index", "cnn", "sar"], "ok"),
    ("Sydney", "AU", "coastal city", 2, ["index"], "ok"),
    ("-9.95, -63.05", None, "tropical forest edge, Rondônia, Brazil", 3, ["index"], "ok"),
    ("42.03, -93.62", None, "farmland, Iowa, USA", 3, ["index"], "ok"),
    ("30.90, 75.85", None, "farmland, Punjab, India", 3, ["index"], "ok"),
    ("48.30, 8.15", None, "forest, Black Forest, Germany", 3, ["index"], "ok"),
    ("36.15, -114.40", None, "lake, Lake Mead, USA", 3, ["index"], "ok"),
    ("24.20, 23.30", None, "desert and oasis, Kufra, Libya", 3, ["index"], "ok"),
    ("27.99, 86.92", None, "high mountains, Everest", 3, ["index"], "ok"),
    ("Reykjavík", "IS", "city at 64° N", 2, ["index", "cnn"], "ok"),
    ("Longyearbyen", None, "Arctic town at 78° N", 2, ["index"], "either"),
    ("Suva", "FJ", "island town near the date line", 2, ["index"], "ok"),
    ("Ushuaia", "AR", "town at 55° S", 2, ["index"], "ok"),
    ("-77.85, 166.70", None, "Antarctica, McMurdo", 2, ["index"], "either"),
    ("0.0, -140.0", None, "open Pacific Ocean", 2, ["index"], "no_image"),
]
s = requests.Session()
s.post(f"{BASE}/api/auth/login", json={"username": USER, "password": PW}).raise_for_status()
if MODE == "start":
    rows = []
    for q, cc, land, half, det, expect in CASES:
        t = time.time()
        r = s.get(f"{BASE}/api/places/search", params={"q": q}).json()["items"]
        ms = round(1000 * (time.time() - t))
        row = dict(query=q, land=land, expected=expect, search_ms=ms, detectors=det)
        if not r:
            rows.append(row | {"search": "nothing found"})
            continue
        p = r[0]
        import math

        dy = half / 111.32
        dx = dy / max(0.05, math.cos(math.radians(p["lat"])))
        body = dict(
            roi_name=f"Global test: {q}",
            bbox=[p["lon"] - dx, p["lat"] - dy, p["lon"] + dx, p["lat"] + dy],
            start="2025-06-01",
            end="2026-12-20",
            max_observations=3,
            max_cloud=40,
            strategy="best_per_quarter",
            index="ndvi",
            detectors=det,
        )
        j = s.post(f"{BASE}/api/investigations", json=body)
        row |= dict(
            found=p["label"],
            country_ok=cc is None or p["country"] == cc or cc in str(p.get("country_code", "")),
            country=p["country"],
            lat=p["lat"],
            lon=p["lon"],
            http=j.status_code,
            investigation_id=j.json().get("investigation_id"),
            error=None if j.ok else j.json(),
        )
        rows.append(row)
else:
    rows = json.load(open(OUT))
    for r in rows:
        if not r.get("investigation_id"):
            continue
        j = s.get(f"{BASE}/api/investigations/{r['investigation_id']}").json()
        r |= dict(
            status=j["status"],
            message=j["message"],
            error=j["error"] and {k: j["error"].get(k) for k in ("code", "message", "hint", "detail")},
            seconds=None,
        )
        if j["status"] == "succeeded":
            res = s.get(f"{BASE}/api/investigations/{r['investigation_id']}/results").json()
            if res.get("overview"):
                r |= dict(
                    images=res["overview"]["processed_observations"],
                    first=res["overview"]["first_date"],
                    last=res["overview"]["last_date"],
                    crs=res["grid"]["crs"],
                    detections=res["overview"]["detections"],
                    events=res["overview"]["events_created"],
                )
            r["detector_status"] = {
                k: [d["status"], len(d["pairs"]), d.get("reason")] for k, d in (res.get("detectors") or {}).items()
            }
json.dump(rows, open(OUT, "w"), indent=1, ensure_ascii=False)
for r in rows:
    print(
        r["query"],
        "|",
        r.get("found"),
        "|",
        r.get("country"),
        r.get("status"),
        r.get("images"),
        r.get("first"),
        r.get("last"),
        r.get("crs"),
        r.get("detections"),
        r.get("detector_status"),
        (r.get("error") or {}).get("detail", "")[:160] if r.get("error") else "",
        r.get("http"),
    )
