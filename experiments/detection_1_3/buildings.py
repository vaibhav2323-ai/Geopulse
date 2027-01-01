"""Building detection, see PROTOCOL.md.   buildings.py choose  (10 places)   |   buildings.py test  (15 places, needs choice.json)"""
from __future__ import annotations

from concurrent.futures import ProcessPoolExecutor
from datetime import date
import multiprocessing
import json
import os
from pathlib import Path
import sys
import time

os.environ.setdefault("GEOPULSE_CNN_THREADS", "1")
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "platform"))
import paths  # noqa: E402, F401
import numpy as np  # noqa: E402
from scipy.ndimage import label as components  # noqa: E402

from cnn_data import AOI, SP, idx, load  # noqa: E402
from terramind import learned_change as lc  # noqa: E402

HERE = Path(__file__).resolve().parent
GRID = np.r_[np.arange(0.02, 0.98, 0.01)]
MODEL = paths.DATA / "pixel_trees.pkl"
SIZES = ((0, 150), (150, 400), (400, 1e9))


def net(b, a):
    return lc.predict(b, a)


def flips(b, a):
    out = net(b, a)
    for f in (np.s_[:, ::-1], np.s_[:, :, ::-1], np.s_[:, ::-1, ::-1]):
        out = out + net(b[f], a[f])[f[1:]]
    return out / 4


def moved(x, dy, dx):
    return np.roll(x, (dy, dx), (-2, -1))


def pixel_features(b, a):
    nd = lambda x, i, j: (x[i] - x[j]) / np.maximum(x[i] + x[j], 1e-3)
    return np.concatenate([b, a, a - b, np.stack([nd(a, i, j) - nd(b, i, j) for i, j in ((3, 2), (4, 3), (1, 4))])])


def early_late(a, k=3):
    X = a.X.astype("f4") / 1e4
    X = np.where(a.V[:, None], X, np.nan)
    with np.errstate(all="ignore"):
        import warnings
        warnings.simplefilter("ignore")
        b, f = np.nanmedian(X[:k], 0), np.nanmedian(X[-k:], 0)
    return np.where(np.isfinite(b), b, a.X[0] / 1e4).astype("f4"), np.where(np.isfinite(f), f, a.X[-1] / 1e4).astype("f4")


def train():
    import joblib
    from sklearn.ensemble import HistGradientBoostingClassifier

    rng, out = np.random.default_rng(0), {}
    areas = load("train")
    for name, pair in (("pixel trees", lambda a: (a.X[0].astype("f4") / 1e4, a.X[-1].astype("f4") / 1e4)), ("pixel trees, months", early_late)):
        X, Y = [], []
        for a in areas:
            v, y = a.V[0] & a.V[-1], a.label(0, -1)
            f = pixel_features(*pair(a))[:, v].T
            yy = y[v]
            k = np.r_[np.flatnonzero(yy), rng.choice(np.flatnonzero(~yy), min((~yy).sum(), 20000), replace=False)]
            X.append(f[k]), Y.append(yy[k])
        out[name] = HistGradientBoostingClassifier(max_iter=300, learning_rate=0.06, class_weight="balanced", random_state=0).fit(np.concatenate(X), np.concatenate(Y))
    joblib.dump(out, MODEL)


def scores(a, only=None):
    import joblib

    R = lambda i: a.X[i].astype("f4") / 1e4
    b, f, b2, f2 = R(0), R(-1), R(1), R(-2)
    trees = joblib.load(MODEL)
    tree = lambda n, p: trees[n].predict_proba(pixel_features(*p).reshape(18, -1).T)[:, 1].reshape(a.shape)
    near = [(0, 0), (1, 0), (-1, 0), (0, 1), (0, -1)]
    todo = {
        "now": lambda: net(b, f), "flips": lambda: flips(b, f),
        "dates": lambda: np.mean([net(x, y) for x in (b, b2) for y in (f, f2)], 0),
        "flips and dates": lambda: np.mean([flips(x, y) for x in (b, b2) for y in (f, f2)], 0),
        "shift": lambda: np.mean([net(moved(b, *d), f) for d in near], 0),
        "lasting": lambda: np.minimum(net(b, f), net(b, f2)),
        "pixel trees": lambda: tree("pixel trees", (b, f)), "pixel trees, months": lambda: tree("pixel trees, months", early_late(a)),
        "index": lambda: np.maximum(-idx(a.X[0], a.X[-1], "ndvi"), idx(a.X[0], a.X[-1], "ndbi")),
    }
    out, sec = {}, {}
    for k, fn in todo.items():
        if only is None or k in only:
            t = time.perf_counter()
            out[k] = fn()
            sec[k] = time.perf_counter() - t
    return out, sec


def area(args):
    """Counts at every threshold, for one place."""
    name, only, at = args
    a = AOI(name)
    v, y = a.V[0] & a.V[-1], a.label(0, -1)
    s, sec = scores(a, only)
    months = (date.fromisoformat(a.dates[0][:10]).month - date.fromisoformat(a.dates[-1][:10]).month) % 12
    out = {"aoi": name, "season_gap": min(months, 12 - months), "new_pixels": int((y & v).sum()), "pixels": int(v.sum()), "sec": sec, "counts": {}, "buildings": {}, "patches": {}}
    yes = y & v
    for k, p in s.items():
        edges = np.r_[-np.inf, GRID, np.inf]
        pos, neg = np.histogram(p[yes], edges)[0][::-1].cumsum()[::-1][1:], np.histogram(p[v & ~y], edges)[0][::-1].cumsum()[::-1][1:]
        out["counts"][k] = [pos.tolist(), neg.tolist()]
    for k, t in at.items():     # whole buildings and patches, at the chosen threshold
        m = (s[k] >= t) & v
        lab, n = components(m, np.ones((3, 3)))
        big = np.bincount(lab.ravel(), minlength=n + 1) >= 4
        big[0] = False
        m = big[lab]
        H, W = a.shape
        new = (a.first > a.m[0]) & (a.first <= a.m[-1])
        ids, px = a.sub.reshape(H, 5, W, 5).transpose(0, 2, 1, 3).reshape(H * W, 25), m.ravel()
        size = np.bincount(a.sub.ravel(), minlength=len(a.first)) * 4.0
        seen = np.zeros(len(a.first), bool)
        seen[np.unique(ids[px])] = True
        clear = np.zeros(len(a.first), bool)
        clear[np.unique(ids[v.ravel()])] = True
        out["buildings"][k] = [[int((new & clear & (size >= lo) & (size < hi)).sum()), int((new & clear & seen & (size >= lo) & (size < hi)).sum())] for lo, hi in SIZES]
        touch = np.zeros(n + 1, bool)
        anynew = new[ids].any(1).reshape(H, W)
        touch[np.unique(lab[anynew & m])] = True
        out["patches"][k] = [int(big.sum()), int((touch & big).sum())]
    return out


def f1(c):
    tp, fp, fn = c[..., 0], c[..., 1], c[..., 2]
    return 2 * tp / np.maximum(2 * tp + fp + fn, 1)


def table(rows, k, i):
    return np.array([[r["counts"][k][0][i], r["counts"][k][1][i], r["new_pixels"] - r["counts"][k][0][i]] for r in rows], float)


if __name__ == "__main__":
    what = sys.argv[1]
    if not MODEL.exists():
        train()
    pool = ProcessPoolExecutor(4, mp_context=multiprocessing.get_context("spawn"))      # a forked copy of a process that used OpenMP hangs
    if what == "choose":
        names = sorted(k for k, v in SP["split"].items() if v == "val")
        rows = list(pool.map(area, [(n, None, {}) for n in names]))
        out = {}
        for k in rows[0]["counts"]:
            f = [f1(table(rows, k, i).sum(0)) for i in range(len(GRID))]
            i = int(np.argmax(f))
            out[k] = {"threshold": round(float(GRID[i]), 2), "f1": round(float(f[i]), 4), "seconds_per_place": round(float(np.mean([r["sec"][k] for r in rows])), 2)}
            print(f"{k:22} threshold {GRID[i]:.2f}  F1 {f[i]:.3f}  {out[k]['seconds_per_place']} s")
        json.dump(out, open(HERE / "choice.json", "w"), indent=1)
    else:
        ch = json.load(open(HERE / "choice.json"))
        best = max(ch, key=lambda k: ch[k]["f1"])
        names = sorted(k for k, v in SP["split"].items() if v == "test")
        at = {"now": 0.33, best: ch[best]["threshold"]}
        rows = list(pool.map(area, [(n, None, at) for n in names]))
        rng = np.random.default_rng(0)
        pick = rng.integers(0, len(rows), (10000, len(rows)))
        res = {"chosen": best, "methods": {}}
        ref = table(rows, "now", int(np.argmin(abs(GRID - 0.33))))
        for k in ch:
            c = table(rows, k, int(np.argmin(abs(GRID - (0.33 if k == "now" else ch[k]["threshold"])))))
            s, d = c.sum(0), f1(c[pick].sum(1)) - f1(ref[pick].sum(1))
            res["methods"][k] = {"precision": round(s[0] / max(s[0] + s[1], 1), 3), "recall": round(s[0] / (s[0] + s[2]), 3), "f1": round(float(f1(s)), 3), "difference_95": [round(float(x), 3) for x in np.percentile(d, [2.5, 97.5])],
                                 "better_places": int((f1(c) > f1(ref)).sum()), "by_season_gap": {g: round(float(f1(c[[i for i, r in enumerate(rows) if lo <= r["season_gap"] <= hi]].sum(0))), 3) for g, lo, hi in (("0-1 months", 0, 1), ("2-6 months", 2, 6))},
                                 "seconds_per_place": round(float(np.mean([r["sec"][k] for r in rows])), 2)}
        for k in at:
            b = np.sum([r["buildings"][k] for r in rows], 0)
            p = np.sum([r["patches"][k] for r in rows], 0)
            res["methods"][k] |= {"buildings_found": {f"{lo}-{int(hi) if hi < 1e8 else 'more'} m2": [int(b[i][1]), int(b[i][0]), round(b[i][1] / max(b[i][0], 1), 3)] for i, (lo, hi) in enumerate(SIZES)}, "patches": int(p[0]), "patches_on_new_building": round(p[1] / max(p[0], 1), 3)}
        res["places_by_gap"] = [r["season_gap"] for r in rows]
        json.dump(res, open(HERE / "test_result.json", "w"), indent=1)
        print(json.dumps(res, indent=1))
