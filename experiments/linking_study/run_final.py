"""Final test on 20 places not used before, with the frozen recipe.
usage: run_final.py REPO SN7.pkl SMART.pkl FINAL.pkl OUT_STEM [WORKERS]"""

import sys, json, pickle
import numpy as np
from concurrent.futures import ProcessPoolExecutor
from shapely.geometry import shape
import run_linking as L
from areas import groups as near

FROZEN = "trees, all, even, constrained"

if __name__ == "__main__":
    S, M, F = (pickle.load(open(p, "rb")) for p in sys.argv[2:5])
    stem, n = sys.argv[5], int(sys.argv[6]) if len(sys.argv) > 6 else 4
    L.MODELS = {
        "logistic, distance only": ("logistic", "distance"),
        "trees, all": ("trees", "all"),
        FROZEN: ("trees+even+mono", "all"),
    }
    with ProcessPoolExecutor(n) as ex:
        A, B, C = (dict(ex.map(L.prepare, x.items())) for x in (S, M, F))
    g = lambda X: near({a: np.mean([shape(d["geometry"]).centroid.coords[0] for d in X[a]["dets"]], 0) for a in X})
    gf = g(F)
    for name, pool, blocks in (("final", B, L.deal(g(M))), ("final_from_buildings", A, {a: S[a]["fold"] for a in S})):
        res = L.experiment(C, gf, n, (pool, blocks))
        out = L.report(name, C, gf, res)
        json.dump(out, open(f"{stem}_{name}.json", "w"), indent=1)
        pickle.dump(res[:2], open(f"{stem}_{name}.pkl", "wb"))
        # how much the distance limit depends on the places used to set it
        if name == "final":
            with ProcessPoolExecutor(n) as ex:
                f = lambda r: -r["X"][:, L.FEATURES.index("gap_m")]
                tab = {
                    k: dict(zip(X, ex.map(L.trial, [(L.slim(r), f(r), -L.D_GRID) for r in X.values()])))
                    for k, X in (("fit", B), ("test", C))
                }
            G = {}
            [G.setdefault(v, []).append(a) for a, v in g(M).items()]
            rng = np.random.default_rng(0)
            curve = {}
            for k in (1, 2, 4, 8, len(G)):
                v = []
                for _ in range(1 if k == len(G) else 200):
                    how = L.choose([tab["fit"][a] for q in rng.choice(sorted(G), k, replace=False) for a in G[q]])
                    v.append(float(np.mean([t[how] for t in tab["test"].values() if t[how] is not None])))
                curve[k] = [float(np.mean(v)), float(np.quantile(v, 0.1)), float(np.quantile(v, 0.9))]
            grid = {
                f"{h}|{-t:g}": float(np.mean([x[h, t] for x in tab["test"].values() if x[h, t] is not None]))
                for h, t in next(iter(tab["test"].values()))
            }
            json.dump(dict(curve=curve, grid=grid), open(f"{stem}_distance.json", "w"), indent=1)
            print("curve", curve, "\nbest possible distance", max(grid.items(), key=lambda x: x[1]))
