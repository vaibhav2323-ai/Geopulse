"""Does the app name a difference between two images rightly as yearly, lasting or gone back? See PROTOCOL.md, part 3.
usage: lasting.py SERIES14_FOLDER OLD_SERIES_FOLDER dev|test OUT.json    Units are blocks of 3 x 3 cells (60 m), a detection is a pair of images 3 to 15 months apart."""
from concurrent.futures import ProcessPoolExecutor
from datetime import date
import json
import os
from pathlib import Path
import sys
import warnings

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parents[1]), str(HERE), str(HERE.parent / "detection_1_3")]
import numpy as np  # noqa: E402

from collect_series import SITES  # noqa: E402
from places import PLANTS, WATER  # noqa: E402
from seasons import blocks, share  # noqa: E402

EACH = 120
# Right answers per group.
GOOD = {"seasonal water": {"yearly"}, "permanent water": {"yearly", "returned", "unclear", "new"}, "land and water changed": {"lasting"}, "forest loss": {"lasting"}, "cropland": {"yearly"}, "dry grassland": {"yearly", "returned", "unclear", "new"}}


def groups(kind, z, lc):
    """Blocks whose history another group of map makers describes."""
    out = {}
    L = np.stack([lc[f"lc{y}"] for y in range(2017, 2025)]) if lc is not None else None
    sure = lambda m: blocks(m.astype("f4"), np.mean) >= 0.9
    if kind == "water" and "seasonality" in z.files:
        sea, tra = (np.nan_to_num(z[k], nan=-1) for k in ("seasonality", "transitions"))
        out["seasonal water", None] = sure((sea >= 2) & (sea <= 9)) & sure(tra == 5)
        if L is not None:
            wet = L == 1
            out["permanent water", None] = sure(tra == 1) & sure(sea == 12) & sure(wet.all(0))
            for k in range(2, 6):       # the class turns between year k-1 and k (2017 + k) and is stable for two years or more on both sides
                for a, b in ((wet[:k], ~wet[k:]), (~wet[:k], wet[k:])):
                    out["land and water changed", 2017 + k] = out.get(("land and water changed", 2017 + k), False) | sure(a.all(0) & b.all(0))
    if kind == "forest" and "lossyear" in z.files:
        for y in (20, 21, 22):
            out["forest loss", 2000 + y] = share(z["lossyear"], lambda r, y=y: r == y) >= 0.7
    if kind in ("crop", "grass") and "worldcover" in z.files:
        c = 40 if kind == "crop" else 30
        out["cropland" if kind == "crop" else "dry grassland", None] = (share(z["worldcover"], lambda r: r == c) >= 0.9) & (share(z["lossyear"], lambda r: r > 1) == 0)
    return out


def rows(job):
    """One row per drawn detection: place, group, its series and the two dates."""
    warnings.simplefilter("ignore")
    name, kind, folder = job
    z = np.load(Path(folder) / f"{name}.npz")
    lc = Path(folder) / f"{name}_lc.npz"
    lc = np.load(lc) if lc.exists() else None
    dates = [str(d) for d in z["dates"]]
    t = np.array([date.fromisoformat(d).toordinal() for d in dates])
    yr = np.array([int(d[:4]) for d in dates])
    ix = blocks(z["mndwi" if kind == "water" else "ndvi"].astype("f4"), np.nanmean)
    rng, out = np.random.default_rng(len(name)), []
    taken = {}
    for (label, year), m in groups(kind, z, lc).items():
        cells = np.argwhere(m)
        rng.shuffle(cells)
        for r, c in cells[:4000]:
            if taken.get(label, 0) >= EACH:
                break
            y = ix[:, r, c]
            ok = np.flatnonzero(np.isfinite(y))
            pairs = [(i, j) for i in ok for j in ok if 90 <= t[j] - t[i] <= 460 and t[i] - t[0] > 500 and t[-1] - t[j] > 200
                     and (abs(y[j] - y[i]) >= 0.2 if kind == "water" else y[j] - y[i] <= -0.2)
                     and (year is None or (yr[i] == year - 1 and (yr[j] > year or (yr[j] == year and dates[j][5:7] >= "10"))))]
            if not pairs:
                continue
            i, j = pairs[rng.integers(len(pairs))]
            out.append((name, label, dates, y.tolist(), dates[i], dates[j], "mndwi" if kind == "water" else "ndvi"))
            taken[label] = taken.get(label, 0) + 1
    return out


def collect(new, old, half):
    jobs = [(n, p[2], new) for n, p in {**WATER, **PLANTS}.items() if p[3] == half]
    if half == "dev":           # the water places of 1.3 were seen before, so they belong to the development
        jobs += [(n, p[2], old) for n, p in SITES.items()]
    jobs = [j for j in jobs if (Path(j[2]) / f"{j[0]}.npz").exists()]
    with ProcessPoolExecutor(4) as pool:
        return [r for x in pool.map(rows, jobs) for r in x]


def rate(data, judge):
    got = [(n, g, judge(d, y, a, b, k)) for n, g, d, y, a, b, k in data]
    out = {}
    for g in GOOD:
        q = [r for r in got if r[1] == g]
        if q:
            per = {n: [r[2] in GOOD[g] for r in q if r[0] == n] for n in sorted({r[0] for r in q})}
            out[g] = {"detections": len(q), "places": len(per), "right": round(float(np.mean([np.mean(v) for v in per.values()])), 3),
                      **{k: sum(r[2] == k for r in q) for k in ("yearly", "lasting", "returned", "new", "unclear")}, "by place": {n: [round(float(np.mean(v)), 2), len(v)] for n, v in per.items()}}
    return out


if __name__ == "__main__":
    from terramind.persistence import judge
    import inspect

    new, old, half, target = sys.argv[1:5]
    data = collect(new, old, half)
    knows = "index" in inspect.signature(judge).parameters
    res = rate(data, lambda d, y, a, b, k: (judge(d, y, a, b, index=k) if knows else judge(d, y, a, b))["kind"])
    json.dump(res, open(target, "w"), indent=1)
    for k, v in res.items():
        print(f"{k:24} {v['right']:.3f}  {json.dumps({a: b for a, b in v.items() if a != 'right'})}")
