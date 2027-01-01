"""Season or real change: the rule of the application before 1.3 (different months = maybe the season) against terramind.persistence.
usage: seasons.py SERIES_FOLDER dev|test OUT.json    Units are blocks of 3 x 3 cells (60 m). A detection is a pair of images 3 to 15 months apart that differ by 0.2 or more."""
from concurrent.futures import ProcessPoolExecutor
from datetime import date
import json
from pathlib import Path
import sys
import warnings

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import numpy as np  # noqa: E402

from collect_series import SITES  # noqa: E402
from terramind.persistence import judge  # noqa: E402

EACH = 150


def blocks(x, f):
    h, w = (s // 3 * 3 for s in x.shape[-2:])
    return f(x[..., :h, :w].reshape(*x.shape[:-2], h // 3, 3, w // 3, 3), axis=(-3, -1))


def share(ref, test):
    return blocks(test(np.nan_to_num(ref, nan=-1)).astype("f4"), np.mean)


def run(job):
    warnings.simplefilter("ignore")
    name, folder = job
    z = np.load(Path(folder) / f"{name}.npz")
    kind, dates = SITES[name][2], [str(d) for d in z["dates"]]
    yr, t = np.array([int(d[:4]) for d in dates]), np.array([date.fromisoformat(d).toordinal() for d in dates])
    ix = blocks(z["mndwi" if kind == "water" else "ndvi"].astype("f4"), np.nanmean)
    groups = {}
    if kind == "forest" and "lossyear" in z.files:
        for L in (20, 21, 22):
            groups[("forest loss", L)] = share(z["lossyear"], lambda r, L=L: r == L) >= 0.7
    if kind == "crop" and "worldcover" in z.files:
        groups[("cropland", None)] = (share(z["worldcover"], lambda r: r == 40) >= 0.9) & (share(z["lossyear"], lambda r: r > 1) == 0)      # the reader turns 0 into 1
    if kind == "water" and "seasonality" in z.files:
        groups[("seasonal water", None)] = (share(z["seasonality"], lambda r: (r >= 2) & (r <= 9)) >= 0.9) & (share(z["transitions"], lambda r: (r == 5)) >= 0.9)
    rng, out = np.random.default_rng(len(name)), []
    for (label, L), m in groups.items():
        cells = np.argwhere(m)
        rng.shuffle(cells)
        n = 0
        for r, c in cells[:4000]:
            y = ix[:, r, c]
            ok = np.isfinite(y)
            pairs = [(i, j) for i in np.flatnonzero(ok) for j in np.flatnonzero(ok) if 90 <= t[j] - t[i] <= 460 and t[i] - t[0] > 500 and t[-1] - t[j] > 200
                     and (abs(y[j] - y[i]) >= 0.2 if kind == "water" else y[j] - y[i] <= -0.2) and (L is None or (yr[i] == 1999 + L and yr[j] in (2000 + L, 2001 + L) and (yr[j] > 2000 + L or dates[j][5:7] >= "10")))]
            if not pairs:
                continue
            i, j = pairs[rng.integers(len(pairs))]
            got = judge(dates, y.tolist(), dates[i], dates[j])
            a, b = (date.fromisoformat(dates[k]).timetuple().tm_yday for k in (i, j))
            out.append((name, label, got["kind"], min(abs(a - b), 365 - abs(a - b)) > 45))
            n += 1
            if n >= EACH:
                break
    return out


if __name__ == "__main__":
    folder, half, target = sys.argv[1:4]
    names = [n for n, s in SITES.items() if s[3] == half and (Path(folder) / f"{n}.npz").exists()]
    with ProcessPoolExecutor(4) as pool:
        rows = [r for x in pool.map(run, [(n, folder) for n in names]) for r in x]
    res = {}
    for label in ("forest loss", "cropland", "seasonal water"):
        q = [r for r in rows if r[1] == label]
        if not q:
            continue
        kinds = {k: sum(r[2] == k for r in q) for k in ("yearly", "lasting", "returned", "new", "unclear")}
        sites = sorted({r[0] for r in q})
        rate = lambda f: {s: round(np.mean([f(r) for r in q if r[0] == s]), 2) for s in sites}
        res[label] = {"detections": len(q), "sites": len(sites), **kinds, "said season, new rule": round(np.mean([r[2] == "yearly" for r in q]), 3), "said season, old rule": round(float(np.mean([r[3] for r in q])), 3),
                      "by site, new": rate(lambda r: r[2] == "yearly"), "by site, old": rate(lambda r: r[3])}
    json.dump(res, open(target, "w"), indent=1, default=float)
    for k, v in res.items():
        print(k, json.dumps(v, default=float))
