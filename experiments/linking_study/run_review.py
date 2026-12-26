"""Does the link probability point a person to the wrong links? (H3)
A person checks a share of the candidate pairs and each checked pair is set to its true value; the sites are then formed again.
Order of checking: most uncertain first (learned model), closest to the distance limit first (distance rule), or random.
usage: run_review.py REPO SN7.pkl FINAL.pkl SN7_RESULT_STEM FINAL_RESULT_STEM OUT.json"""

import sys, json, pickle, warnings

warnings.simplefilter("ignore")
sys.path.insert(0, sys.argv[1])
from concurrent.futures import ProcessPoolExecutor
import numpy as np
from linking import FEATURES, group, score
from run_linking import prepare

BUDGET = (0, 0.01, 0.02, 0.05, 0.1, 0.2, 0.4)
REPEATS = 5


def curve(job):
    a, r, s, how, thr, rule, order, seed = job
    use = np.flatnonzero(r["use"])
    rng = np.random.default_rng(seed)
    s = s.astype(float)
    gap = r["X"][:, 0]
    out = []
    if rule:
        p = (s >= thr).astype(float)
        t = 0.5 if how == "average" else 1.0
        margin = np.abs(s - thr)
    else:
        p, t, margin = s.copy(), thr, np.abs(s - thr)
    if how != "average" and rule:
        p, t = s.copy(), thr
    key = {"uncertain": margin[use] + 1e-9 * rng.random(len(use)), "random": rng.random(len(use))}[order]
    rank = use[np.argsort(key)]
    for b in BUDGET:
        q = p.copy()
        k = rank[: int(round(b * len(use)))]
        hi, lo = (1.0, 0.0) if not rule or how == "average" else (0.0, -1e9)
        q[k] = np.where(r["y"][k], hi, lo)
        out.append(score(r["dets"], group(len(r["dets"]), r["step"], r["q"], q, t, how), r["truth"]))
    return a, order, rule, out


if __name__ == "__main__":
    # three result files with their detections: name, detections, result stem
    model = "trees, all, even, constrained"
    res = {}
    S = pickle.load(open(sys.argv[2], "rb"))
    fold = {a: S[a]["fold"] for a in S}

    with ProcessPoolExecutor(4) as ex:
        for name, dets, stem in (("buildings", sys.argv[2], sys.argv[4]), ("final sites", sys.argv[3], sys.argv[5])):
            D = dict(ex.map(prepare, pickle.load(open(dets, "rb")).items()))
            R = json.load(open(stem + ".json"))
            P = pickle.load(open(stem + ".pkl", "rb"))[1][model]
            jobs = []
            for a in R["areas"]:
                b = fold.get(a)
                for m, rule in ((model, False), ("outline distance", True)):
                    how, thr = R["chosen"][f"{m} | {b}"]
                    s = -D[a]["X"][:, FEATURES.index("gap_m")] if rule else P[a]
                    jobs += [(a, D[a], s, how, thr, rule, "uncertain", 0)] + [
                        (a, D[a], s, how, thr, rule, "random", k) for k in range(REPEATS)
                    ]
            acc = {}
            for a, order, rule, rows in ex.map(curve, jobs):
                for b, row in zip(BUDGET, rows):
                    acc.setdefault(("distance" if rule else "learned") + ", " + order, {}).setdefault(b, {}).setdefault(
                        a, []
                    ).append(row["ass"] / row["n"])
            areas = R["areas"]
            g = R["groups"]
            G = sorted(set(g.values()))
            rng = np.random.default_rng(0)
            draws = [[a for q in rng.choice(len(G), len(G)) for a in areas if g[a] == G[q]] for _ in range(2000)]
            V = {k: {b: {a: np.mean(v) for a, v in d.items()} for b, d in x.items()} for k, x in acc.items()}
            res[name] = {k: {str(b): float(np.mean(list(d.values()))) for b, d in x.items()} for k, x in V.items()}
            for r in ("learned", "distance"):
                res[name][r + " gain over random"] = {
                    str(b): [
                        float(q)
                        for q in np.quantile(
                            [np.mean([V[r + ", uncertain"][b][a] - V[r + ", random"][b][a] for a in d]) for d in draws],
                            [0.025, 0.975],
                        )
                    ]
                    for b in BUDGET
                }
            print(name, json.dumps(res[name]), flush=True)
    json.dump(res, open(sys.argv[6], "w"), indent=1)
