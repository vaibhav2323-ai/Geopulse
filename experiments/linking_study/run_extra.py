"""Numbers for tables and figures: data counts, share of same-site pairs by distance, results by distance class, sensitivity to the truth rule.
usage: run_extra.py REPO OUT.json (run from the folder that holds data/ and res/)"""

import sys, json, pickle
import numpy as np
from concurrent.futures import ProcessPoolExecutor
from run_linking import prepare, FEATURES

EDGE = [0, 1e-9, 20, 40, 80, 150, 250.01]
NAME = ["touching", "up to 20 m", "20-40 m", "40-80 m", "80-150 m", "150-250 m"]
MODEL = "trees, all, even, constrained"
if __name__ == "__main__":
    out = {}
    for k, f, stem in (
        ("sn7", "data/sn7.pkl", "res/round2_sn7"),
        ("smart", "data/smart.pkl", "res/round2_local"),
        ("final", "data/final.pkl", "res/v2_final"),
    ):
        raw = pickle.load(open(f, "rb"))
        with ProcessPoolExecutor(4) as ex:
            A = dict(ex.map(prepare, raw.items()))
        R = json.load(open(stem + ".json"))
        sites, prob = pickle.load(open(stem + ".pkl", "rb"))
        ar = R["areas"]
        gap = np.concatenate([A[a]["X"][A[a]["use"]][:, FEATURES.index("gap_m")] for a in ar])
        y = np.concatenate([A[a]["y"][A[a]["use"]] for a in ar])
        c = np.digitize(gap, EDGE) - 1
        c[gap <= 0] = 0
        o = out[k] = dict(
            areas=len(raw),
            scored=len(ar),
            groups=len(set(R["groups"].values())),
            patches=sum(len(A[a]["dets"]) for a in A),
            labelled=sum(len(A[a]["truth"][0]) for a in A),
            off=sum(len(A[a]["truth"][4]) for a in A),
            objects=sum(len({x for d in r["dets"] for x in d["objects"]}) for r in A.values()),
            objects_linkable=sum(r_["objects"] for r_ in R["per_area"]["never link"].values()),
            pairs=len(y),
            same=int(y.sum()),
            pairs_labelled=None,
        )
        o["unclear"] = o["patches"] - o["labelled"] - o["off"]
        big = sorted((-int(A[a]["use"].sum()), a) for a in ar)[:2]
        o["largest"] = [(a, -n / len(y)) for n, a in big]
        o["by_distance"] = {}
        for i, n in enumerate(NAME):
            m = c == i
            o["by_distance"][n] = dict(pairs=int(m.sum()), same=float(y[m].mean()) if m.any() else None)
        pa = [
            [
                float(A[a]["y"][A[a]["use"]][cc].mean())
                for a in ar
                for cc in [np.digitize(A[a]["X"][A[a]["use"]][:, FEATURES.index("gap_m")], EDGE) - 1 == i]
                if cc.sum() >= 5
            ]
            for i in range(len(NAME))
        ]
        o["area_mean_by_distance"] = {n: (float(np.mean(v)), len(v)) for n, v in zip(NAME, pa)}
        o["class"] = {}
        for m in ("outline distance", MODEL):
            j = np.concatenate(
                [
                    (np.asarray(sites[m][a])[A[a]["q"][:, 0]] == np.asarray(sites[m][a])[A[a]["q"][:, 1]])[A[a]["use"]]
                    for a in ar
                ]
            )
            o["class"][m] = {}
            for i, n in enumerate(NAME):
                q = c == i
                tp, fp, fn = int((j & y & q).sum()), int((j & ~y & q).sum()), int((~j & y & q).sum())
                o["class"][m][n] = dict(f1=2 * tp / max(2 * tp + fp + fn, 1), tp=tp, fp=fp, fn=fn)
        W = R["per_area"]
        d = {
            a: W[MODEL][a]["ass"] / W[MODEL][a]["n"] - W["outline distance"][a]["ass"] / W["outline distance"][a]["n"]
            for a in ar
        }
        o["wins"] = [
            sum(v > 1e-9 for v in d.values()),
            sum(v < -1e-9 for v in d.values()),
            sum(abs(v) <= 1e-9 for v in d.values()),
        ]
        o["diff_per_area"] = d
        o["labelled_only"] = {m: v["assa_area"] for m, v in R["labelled_only"].items()}
        print(k, json.dumps({x: v for x, v in o.items() if x != "diff_per_area"}, indent=0))
    json.dump(out, open(sys.argv[2], "w"), indent=1)
