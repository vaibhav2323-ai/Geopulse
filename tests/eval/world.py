"""A made-up but realistic stock of changes, so that the assistant, the pages and the speed can be measured the same way every time.

Three areas carry real names and real positions. Every change in them is INVENTED and belongs only in tests. The stock is written through the
normal storage code, and `truth` holds the same changes as plain rows, so that a test can work out the right answer without the code it checks.

    python tests/eval/world.py --data /tmp/gp-eval [--scale 4]        # fills an empty data folder"""
from __future__ import annotations

import argparse
import json
import math
import os
from pathlib import Path
import random
import sys

ROOT = Path(__file__).resolve().parents[2]
NOTICE = "TEST DATA"
# name, west, south, east, north, number of changes
AREAS = [("Jammu", 74.79, 32.66, 74.93, 32.78, 900), ("Mysuru", 76.58, 12.25, 76.70, 12.35, 300), ("Hinjawadi", 73.68, 18.56, 73.77, 18.63, 200)]
KINDS = [  # category, detector, sign, weight, smallest and largest size in ha
    ("new_construction_signal", "cnn", 1, 0.26, 0.03, 6.0), ("vegetation_loss_signal", "ndvi", -1, 0.27, 0.1, 25.0), ("vegetation_gain_signal", "ndvi", 1, 0.17, 0.1, 20.0),
    ("builtup_or_bare_increase_signal", "ndbi", 1, 0.08, 0.1, 10.0), ("water_increase_signal", "mndwi", 1, 0.04, 0.2, 12.0), ("water_decrease_signal", "mndwi", -1, 0.05, 0.2, 9.0),
    ("radar_backscatter_increase_signal", "sar", 1, 0.08, 0.1, 5.0), ("radar_backscatter_decrease_signal", "sar", -1, 0.05, 0.1, 5.0)]
DATES = ["2019-11-15", "2020-11-20", "2021-11-12", "2022-11-18", "2023-11-14", "2024-11-16", "2025-11-13"]


def _square(lon: float, lat: float, ha: float) -> dict:
    half = math.sqrt(ha * 10_000) / 2
    dx, dy = half / (111_320 * math.cos(math.radians(lat))), half / 110_570
    return {"type": "Polygon", "coordinates": [[[round(x, 6), round(y, 6)] for x, y in ((lon - dx, lat - dy), (lon + dx, lat - dy), (lon + dx, lat + dy), (lon - dx, lat + dy), (lon - dx, lat - dy))]]}


def build(scale: float = 1.0, seed: int = 16) -> list[dict]:
    """Fills the active project. Returns one row per change: id, area, category, family, ha, first, last, dates, lon, lat, review."""
    from terramind import event_store, intelligence, sites
    from terramind.event_engine import attach_detection, new_event
    from terramind.geo import bbox_to_polygon

    rnd, truth = random.Random(seed), []
    event_store.init_db()
    for name, w, s, e, n, many in AREAS:
        roi = event_store.save_roi(name, bbox_to_polygon(w, s, e, n))
        roi = roi["roi_id"] if isinstance(roi, dict) else roi
        run = f"RUN-EVAL{name.upper()}"
        event_store.save_run(run, roi, {"roi_name": name, "geometry": bbox_to_polygon(w, s, e, n), "start": DATES[0], "end": DATES[-1], "sensor": "sentinel-2-l2a-aws", "index": "ndvi", "threshold": 0.2, "detectors": ["cnn", "index", "sar"], "resolution_m": 10.0, "max_grid_dimension": 2000, "note": NOTICE},
                             [{"item_id": f"TEST-{name}-{d}", "date": d, "acquired_at": d + "T05:30:00Z"} for d in DATES], {"processed": len(DATES), "detections": int(many * scale), "detectors_run": ["cnn", "index", "sar"]})
        centres = [(rnd.uniform(w + 0.01, e - 0.01), rnd.uniform(s + 0.01, n - 0.01)) for _ in range(7)]
        for k in range(int(many * scale)):
            cat, det, sign, _, lo, hi = rnd.choices(KINDS, [x[3] for x in KINDS])[0]
            cx, cy = rnd.choice(centres)
            lon, lat = (rnd.gauss(cx, 0.008), rnd.gauss(cy, 0.006)) if rnd.random() < 0.6 else (rnd.uniform(w, e), rnd.uniform(s, n))
            lon, lat = min(e - 0.003, max(w + 0.003, lon)), min(n - 0.003, max(s + 0.003, lat))
            ha = round(math.exp(rnd.uniform(math.log(lo), math.log(hi))), 3)
            i = rnd.choices(range(1, len(DATES)), [1, 1.2, 1.5, 1.8, 2.2, 1.6])[0]

            def record(j: int, detector=det, category=cat, size=ha):
                return {"detection_id": f"DET-{name[:3].upper()}{k:05d}-{j}-{detector}", "index": detector, "direction": "increase" if sign > 0 else "decrease", "change_category": category, "geometry": _square(lon, lat, size), "area_ha": size, "n_pixels": max(3, int(size * 100)),
                        "mean_delta": round(rnd.uniform(0.45, 0.95), 2) if detector == "cnn" else round(sign * rnd.uniform(2, 6), 1) if detector == "sar" else round(sign * rnd.uniform(0.21, 0.55), 2), "evidence_score": round(rnd.uniform(0.4, 0.95), 2), "uncertainty_flags": [],
                        "threshold": 0.45 if detector == "cnn" else 2.0 if detector == "sar" else 0.2,
                        "before": {"item_id": f"TEST-{name}-{DATES[j - 1]}", "date": DATES[j - 1]}, "after": {"item_id": f"TEST-{name}-{DATES[j]}", "date": DATES[j]}}
            ev = new_event(record(i), roi, name, {"run_id": run, "note": NOTICE})
            if det == "cnn" and rnd.random() < 0.35:       # radar saw the same ground, too
                attach_detection(ev, record(i, "sar", "radar_backscatter_increase_signal", ha), {"method": "test"})
            last = i
            while last + 1 < len(DATES) and rnd.random() < 0.3:
                last += 1
                attach_detection(ev, record(last), {"method": "test"})
            r = rnd.random()
            ev["review_status"] = "confirmed" if r < 0.06 else "rejected" if r < 0.09 else "pending"
            event_store.upsert_change_event(ev)
            truth.append({"id": ev["event_id"], "area": name, "category": cat, "family": intelligence.FAMILY[cat], "ha": float(ev["affected_area_ha"]), "first": DATES[i], "last": DATES[last], "dates": list(DATES[i:last + 1]), "lon": lon, "lat": lat, "review": ev["review_status"]})
    sites.settle(100_000)
    return truth


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", required=True)
    ap.add_argument("--scale", type=float, default=1.0)
    a = ap.parse_args()
    data = Path(a.data)
    data.mkdir(parents=True, exist_ok=True)
    os.environ.update(TERRAMIND_DB_PATH=str(data / "eval.sqlite"), TERRAMIND_DATA_DIR=str(data / "data"))
    sys.path.insert(0, str(ROOT))
    from terramind import event_store

    event_store.DB_PATH = data / "eval.sqlite"
    if event_store.DB_PATH.exists():
        sys.exit(f"{event_store.DB_PATH} exists already. Choose an empty folder.")
    truth = build(a.scale)
    (data / "truth.json").write_text(json.dumps(truth))
    print(f"{len(truth)} invented changes written to {data}")


if __name__ == "__main__":
    main()
