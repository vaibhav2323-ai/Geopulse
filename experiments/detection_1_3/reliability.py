"""How often does a marked patch really touch a new building, by its score and size? Table made on the 10 places that choose, checked on the 15 test places."""
from concurrent.futures import ProcessPoolExecutor
import json
import multiprocessing
import os
from pathlib import Path
import sys

os.environ.setdefault("GEOPULSE_CNN_THREADS", "1")
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "platform"))
import paths  # noqa: E402, F401
import numpy as np  # noqa: E402
from scipy import ndimage as ni  # noqa: E402

from cnn_data import AOI, SP  # noqa: E402
from terramind import learned_change as lc  # noqa: E402

SCORE = (0.45, 0.60)


def patches(name):
    a = AOI(name)
    k = [0, len(a.m) // 2, len(a.m) - 1]
    rows = []
    for i, j in ((k[0], k[2]), (k[0], k[1]), (k[1], k[2])):        # whole period and its two halves, as an analysis of several dates would compare them
        v = a.V[i] & a.V[j]
        p = lc.predict(a.X[i].astype("f4") / 1e4, a.X[j].astype("f4") / 1e4)
        lab, n = ni.label((p >= 0.328) & v)
        ix = np.arange(1, n + 1)
        size, mean = ni.sum_labels(lab > 0, lab, ix), ni.mean(p, lab, ix)
        new = ((a.fsub > a.m[i]) & (a.fsub <= a.m[j])).any(-1)
        hit, near = ni.maximum(new, lab, ix) > 0, ni.maximum(ni.binary_dilation(new, np.ones((3, 3))), lab, ix) > 0
        rows += [(name, float(s), float(m), bool(h), bool(r)) for s, m, h, r in zip(size, mean, hit, near) if s >= 4]
    return rows


def cell(m):
    return int(np.searchsorted(SCORE, m, side="right"))


if __name__ == "__main__":
    pool = ProcessPoolExecutor(4, mp_context=multiprocessing.get_context("spawn"))
    out = {}
    for s in ("val", "test"):
        R = [r for x in pool.map(patches, sorted(k for k, v in SP["split"].items() if v == s)) for r in x]
        out[s] = {}
        for c, name in enumerate(("low", "middle", "high")):
            q = [r for r in R if cell(r[2]) == c]
            by = {}
            for r in q:
                by.setdefault(r[0], []).append(r[3])
            g = np.random.default_rng(0)
            pl = [(sum(x), len(x)) for x in by.values()]
            b = np.array(pl)[g.integers(0, len(pl), (4000, len(pl)))].sum(1) if pl else np.ones((1, 2))
            out[s][name] = {"patches": len(q), "touch": round(np.mean([r[3] for r in q]), 3) if q else None, "within_10_m": round(np.mean([r[4] for r in q]), 3) if q else None, "touch_95": [round(float(x), 2) for x in np.percentile(b[:, 0] / b[:, 1], [2.5, 97.5])]}
        for lo, hi in ((4, 8), (8, 20), (20, 1e9)):
            q = [r for r in R if lo <= r[1] < hi]
            out[s][f"{lo} to {hi:g} cells"] = {"patches": len(q), "touch": round(np.mean([r[3] for r in q]), 3) if q else None}
    json.dump({"score_limits": SCORE, **out}, open(Path(__file__).with_name("reliability.json"), "w"), indent=1)
    for s in out:
        for k, v in out[s].items():
            print(s, k, v)
