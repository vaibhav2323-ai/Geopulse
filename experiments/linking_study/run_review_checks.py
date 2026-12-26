"""Extra checks asked for in the final review: interval of the calibration error, upper bound of the grouping, grouping methods, share of pairs that are scored, dates used.
usage: run_review_checks.py REPO OUT.json"""

import sys, json, pickle
import numpy as np
from concurrent.futures import ProcessPoolExecutor
import run_linking as L
from linking import score

EVEN = "trees, all, even, constrained"


def ece(p, y, lo=0.0):
    k = np.minimum((p * 10).astype(int), 9)
    n = np.bincount(k, minlength=10)
    d = np.abs(np.bincount(k, p, 10) - np.bincount(k, y, 10))
    m = np.arange(10) >= round(lo * 10)
    return float(d[m].sum() / max(n[m].sum(), 1))


def oracle(r):
    best = 0
    for how in L.GROUPING:
        x = score(r["dets"], L.run_group(r, (r["y"] & r["use"]).astype(float), 0.5, how), r["truth"])
        best = max(best, x["ass"] / x["n"]) if x else None
    return best


if __name__ == "__main__":
    out = {}
    for k, f, stem, m in (
        ("buildings, first version", "sn7", "link_sn7", "trees, all"),
        ("buildings, second version", "sn7", "round2_sn7", EVEN),
        ("25 regions", "smart", "round2_local", EVEN),
        ("final", "final", "v2_final", EVEN),
    ):
        raw = pickle.load(open(f"data/{f}.pkl", "rb"))
        R = json.load(open(f"res/{stem}.json"))
        P = pickle.load(open(f"res/{stem}.pkl", "rb"))[1]
        ar = R["areas"]
        g = R["groups"]
        G = sorted(set(g.values()))
        rng = np.random.default_rng(0)
        with ProcessPoolExecutor(3) as ex:
            A = dict(ex.map(L.prepare, [(a, raw[a]) for a in ar]))
            top = list(ex.map(oracle, [A[a] for a in ar]))
        D = {a: (P[m][a][A[a]["use"]], A[a]["y"][A[a]["use"]].astype(float)) for a in ar}
        both = lambda s, lo: ece(np.concatenate([D[a][0] for a in s]), np.concatenate([D[a][1] for a in s]), lo)
        draws = [[a for q in rng.choice(len(G), len(G)) for a in ar if g[a] == G[q]] for _ in range(2000)]
        o = out[k] = dict(ceiling=float(np.mean(top)))
        for lo in (0.0, 0.1):
            o[f"ece_from_{lo}"] = [both(ar, lo), *map(float, np.quantile([both(d, lo) for d in draws], [0.025, 0.975]))]
        o["pairs_scored"] = float(sum(A[a]["use"].sum() for a in ar) / sum(len(A[a]["q"]) for a in ar))
        n = [len({d["step"] for d in raw[a]["dets"]}) for a in ar]
        dn = [len(raw[a]["dates"]) for a in ar]
        o["dates_used"] = [min(dn), float(np.median(dn)), max(dn)]
        w = {a: 1 / (A[a]["use"].sum() + L.EVEN) for a in ar}
        o["weighted_share_true"] = float(
            sum(w[a] * A[a]["y"][A[a]["use"]].sum() for a in ar) / sum(w[a] * A[a]["use"].sum() for a in ar)
        )
        c = np.concatenate([[len(np.unique(x))] for x in [[0]]])
        print(k, o, flush=True)
    # correction for a different share of true pairs: exploratory, uses the labels of the final test only for the share itself
    q, t = out["25 regions"]["weighted_share_true"], float(np.concatenate([D[a][1] for a in ar]).mean())
    f = lambda p: p * t / q / (p * t / q + (1 - p) * (1 - t) / (1 - q))
    D = {a: (f(p), y) for a, (p, y) in D.items()}
    out["final, share corrected"] = dict(
        assumed=q,
        true=t,
        ece=both(ar, 0.0),
        brier=float(np.mean((np.concatenate([D[a][0] for a in ar]) - np.concatenate([D[a][1] for a in ar])) ** 2)),
    )
    print(out["final, share corrected"])
    json.dump(out, open(sys.argv[2], "w"), indent=1)
