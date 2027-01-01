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


def buildings(job):
    """A SpaceNet 7 place of detection_1_3, with July 2016 as a second earlier year."""
    import radar as r13
    from pathlib import Path as P
    from datetime import date as D
    import terramind.sar_analysis as sa

    name, out = job
    if (P(out) / f"{name}.npz").exists():
        return name, "there"
    real = sa.series

    def more(geometry, dates, **k):         # r13.building_place asks for three dates; the fourth comes back under `extra`
        got = real(geometry, dates, extra=[D(2016, 7, 15)], **k)
        buildings.extra = got["extra"]
        return got
    sa.series = more
    try:
        r13.building_place(name, P(out))
        from terramind.sar_service import composite
        from terramind.raster_analysis import Grid
        from rasterio.crs import CRS
        from rasterio.transform import Affine
        src = np.load(P(os.environ["GEOPULSE_RESEARCH_DATA"]) / "sn7s2" / f"{name}.npz")
        h, w = src["V"].shape[1:]
        tr = Affine(*src["transform"][:6])
        grid = Grid(crs=CRS.from_epsg(int(src["epsg"])), transform=tr, width=w, height=h, pixel_area_m2=abs(tr.a * tr.e))
        data = dict(np.load(P(out) / f"{name}.npz"))
        for sc in buildings.extra.values():
            data |= {f"C0_{p}": a.astype("f4") for p, a in composite(sc, grid, workers=3).items()}
        np.savez_compressed(P(out) / f"{name}.npz", **data)
        return name, f"July 2016: {bool(buildings.extra)}"
    except Exception as exc:
        return name, f"FAILED {type(exc).__name__}: {str(exc)[:150]}"
    finally:
        sa.series = real


DAYS = {"J19": "2019-01-15", "S19": "2019-07-15", "J20": "2020-01-15", "S20": "2020-07-15", "B0": "2021-01-15", "A1": "2021-07-15", "A2": "2022-07-15", "B2": "2023-01-15"}

if __name__ == "__main__":
    what, out = sys.argv[1:3]
    os.makedirs(out, exist_ok=True)
    if sys.argv[3:] == ["buildings"]:
        split = json.loads((Path(os.environ["GEOPULSE_RESEARCH_DATA"]) / "sn7s2" / "split.json").read_text())["split"]
        jobs, fn = [(n, out) for n, h in split.items() if h in ("val", "test")], buildings
    elif what == "optical":
        jobs, fn = [(n, out, p) for n, p in {**WATER, **PLANTS}.items()], optical
    else:
        places = RADAR
        if sys.argv[3:] == ["old"]:
            from radar import SITES as places
        jobs, fn = [(n, out, p, DAYS) for n, p in places.items()], radar
    with ProcessPoolExecutor(int(os.environ.get("N", 4)), mp_context=multiprocessing.get_context("spawn")) as pool:
        for r in pool.map(fn, jobs):
            print(*r, flush=True)
