"""Sentinel-1 before/after composites (same orbit track) for the SpaceNet 7 validation and test AOIs."""

import json, os, time, warnings
import paths

warnings.simplefilter("ignore")
import numpy as np
from datetime import date, timedelta
from concurrent.futures import ProcessPoolExecutor

D = paths.SN7_S2
O = paths.SN7_S1
os.makedirs(O, exist_ok=True)
IDX = {x["aoi"]: x for x in json.load(open(f"{D}/index.json"))}
SP = json.load(open(f"{D}/split.json"))["split"]


def run(a):
    from terramind.sar_service import SarCatalog, composite
    from terramind.raster_analysis import make_grid
    from terramind.geo import bbox_to_polygon

    t = time.time()
    try:
        g = bbox_to_polygon(*IDX[a]["bbox"])
        grid = make_grid(g, 10.0)
        C = SarCatalog()
        s = IDX[a]["scenes"]
        d0, d1 = (date.fromisoformat(s[k]["date"]) for k in (0, -1))
        an = C.find_anchor(g, d0 - timedelta(days=6))
        if not an:
            return dict(aoi=a, error="no covering track")
        near = lambda d: sorted(
            C.same_track(an, g, d - timedelta(days=30), d + timedelta(days=30)),
            key=lambda x: abs((date.fromisoformat(x.date) - d).days),
        )[:4]
        b, f = near(d0), near(d1)
        if len(b) < 2 or len(f) < 2:
            return dict(aoi=a, error=f"scenes {len(b)}/{len(f)} on {an.track}")
        B, F = composite(b, grid), composite(f, grid)
        np.savez_compressed(f"{O}/{a}.npz", before=np.stack([B["vv"], B["vh"]]), after=np.stack([F["vv"], F["vh"]]))
        return dict(
            aoi=a,
            track=an.track,
            before=[x.summary() for x in b],
            after=[x.summary() for x in f],
            sec=round(time.time() - t),
        )
    except Exception as e:
        return dict(aoi=a, error=f"{type(e).__name__}: {e}")


if __name__ == "__main__":
    R = []
    with ProcessPoolExecutor(5) as ex:
        for r in ex.map(run, [a for a in sorted(SP) if SP[a] != "train"]):
            R.append(r)
            print(r["aoi"], r.get("error") or (r["track"], len(r["before"]), len(r["after"]), r["sec"]), flush=True)
    json.dump(R, open(f"{O}/index.json", "w"), indent=1)
