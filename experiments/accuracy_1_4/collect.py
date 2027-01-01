"""Image series of the new windows (see places.py).   collect.py optical OUT   |   collect.py radar OUT [old|buildings]"""
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from datetime import date
import json
import math
import multiprocessing
import os
from pathlib import Path
import sys
import time

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parents[1]), str(HERE), str(HERE.parent / "detection_1_3")]
import numpy as np  # noqa: E402

from places import PLANTS, RADAR, WATER  # noqa: E402

YEARS = range(2017, 2025)


def window(lon, lat):
    dy = 1500 / 111_000
    dx = dy / math.cos(math.radians(lat))
    return {"type": "Polygon", "coordinates": [[[lon - dx, lat - dy], [lon + dx, lat - dy], [lon + dx, lat + dy], [lon - dx, lat + dy], [lon - dx, lat - dy]]]}


def optical(job):
    """The series of detection_1_3, with the yearly land-cover maps in addition."""
    import collect_series as cs
    from rasterio.enums import Resampling
    from terramind.growth_prediction import lulc_href
    from terramind.raster_analysis import make_grid, read_band

    name, out, place = job
    cs.SITES[name] = place
    got = cs.run((name, out))
    p = Path(out) / f"{name}.npz"
    lc = Path(out) / f"{name}_lc.npz"
    if p.exists() and not lc.exists():
        grid = make_grid(window(*place[:2]), 20, 400)
        try:
            maps = {f"lc{y}": np.nan_to_num(read_band(lulc_href(place[0], place[1], y), grid, Resampling.nearest)).astype("u1") for y in YEARS}
            np.savez_compressed(lc, **maps)
        except Exception as exc:
            return name, f"{got[1]}  land cover failed: {str(exc)[:100]}"
    return got


def radar(job):
    """Four images around each date, one track. Two more years of the same months than in 1.3."""
    name, out, place, days = job
    from rasterio.enums import Resampling
    import collect_series as cs
    from terramind import sar_analysis as sa
    from terramind.raster_analysis import make_grid, read_band
    from terramind.sar_service import composite

    f, t = Path(out) / f"{name}.npz", time.time()
    if f.exists():
        return name, "there"
    try:
        geo = window(*place[:2])
        grid = make_grid(geo, 10)
        ser = sa.series(geo, [date.fromisoformat(d) for d in days.values()])
        have = {g["date"]: g["scenes"] for g in ser["groups"]}
        data = {f"{k}_{p}": a.astype("f4") for k, d in days.items() if d in have for p, a in composite(have[d], grid, workers=3).items()}
        for k, u in cs.ref_tiles(*place[:2]):
            if k in ("lossyear", "worldcover", "treecover2000"):
                data[k] = np.nan_to_num(read_band(u, grid, Resampling.nearest)).astype("u1")
        np.savez_compressed(f, **data)
        return name, f"track {ser['track']}, missing {ser['missing']}, {time.time() - t:.0f} s"
    except Exception as exc:
        return name, f"FAILED {type(exc).__name__}: {str(exc)[:150]}"


DAYS = {"J19": "2019-01-15", "S19": "2019-07-15", "J20": "2020-01-15", "S20": "2020-07-15", "B0": "2021-01-15", "A1": "2021-07-15", "A2": "2022-07-15", "B2": "2023-01-15"}

if __name__ == "__main__":
    what, out = sys.argv[1:3]
    os.makedirs(out, exist_ok=True)
    if what == "optical":
        jobs, fn = [(n, out, p) for n, p in {**WATER, **PLANTS}.items()], optical
    else:
        places = RADAR
        if sys.argv[3:] == ["old"]:
            from radar import SITES as places
        jobs, fn = [(n, out, p, DAYS) for n, p in places.items()], radar
    with ProcessPoolExecutor(int(os.environ.get("N", 4)), mp_context=multiprocessing.get_context("spawn")) as pool:
        for r in pool.map(fn, jobs):
            print(*r, flush=True)
