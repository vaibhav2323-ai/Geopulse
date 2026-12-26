"""Sentinel-1 VV composites for the SMART regions, one per Sentinel-2 date used for detection, all from one orbit track.
usage: build_smart_s1.py REPO DATA_DIR ANNOTATIONS OUT_DIR [REGION ...]"""

import sys, os, json, glob, time

sys.path.insert(0, sys.argv[1])
DATA, ANN, OUT = sys.argv[2:5]
from datetime import date, timedelta
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
import numpy as np
from terramind.sar_service import SarCatalog, composite
from terramind.raster_analysis import make_grid

GAP, WINDOW, PASSES = 4, 30, 4


def months(d):
    return int(d[:4]) * 12 + int(d[5:7]) - 1


def run(a):
    t0 = time.time()
    try:
        if os.path.exists(f"{OUT}/{a}.json"):
            return json.load(open(f"{OUT}/{a}.json"))
        meta = json.load(open(f"{DATA}/{a}.json"))
        dates = [s["date"] for s in meta["scenes"]]
        sel = [0]
        for i in range(1, len(dates)):
            if months(dates[i]) - months(dates[sel[-1]]) >= GAP:
                sel.append(i)
        roi = next(
            f["geometry"]
            for f in json.load(open(f"{ANN}/region_models/{a}.geojson"))["features"]
            if f["properties"]["type"] == "region"
        )
        grid = make_grid(roi, 10.0, max_dimension=5000)
        C = SarCatalog()
        days = [date.fromisoformat(dates[k]) for k in sel]
        anchor = C.find_anchor(roi, days[0])
        if not anchor:
            return dict(region=a, error="no covering track")

        def one(d):
            near = sorted(
                C.same_track(anchor, roi, d - timedelta(days=WINDOW), d + timedelta(days=WINDOW)),
                key=lambda s: abs((date.fromisoformat(s.date) - d).days),
            )[:PASSES]
            if len(near) < 2:
                return None, [s.date for s in near]
            return composite(near, grid, pols=("vv",), workers=2)["vv"].astype("f4"), [s.date for s in near]

        with ThreadPoolExecutor(2) as ex:
            got = list(ex.map(one, days))
        z = np.stack([g if g is not None else np.full((grid.height, grid.width), np.nan, "f4") for g, _ in got])
        np.savez_compressed(f"{OUT}/{a}.npz", vv=z.astype("f2"))
        r = dict(region=a, track=anchor.track, scenes=[s for _, s in got], sec=round(time.time() - t0))
        json.dump(r, open(f"{OUT}/{a}.json", "w"), indent=1)
        return r
    except Exception as e:
        return dict(region=a, error=f"{type(e).__name__}: {e}")


if __name__ == "__main__":
    os.makedirs(OUT, exist_ok=True)
    regions = sys.argv[5:] or sorted(os.path.basename(f)[:-5] for f in glob.glob(f"{DATA}/*.json"))
    with ProcessPoolExecutor(1) as ex:
        for r in ex.map(run, regions):
            print(r["region"], r.get("error") or (r["track"], [len(s) for s in r["scenes"]], r["sec"]), flush=True)
