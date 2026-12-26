"""Detection of new buildings on all SpaceNet 7 areas, each scored by models that did not see its fold.
usage: run_detection.py predict REPO DATA FOLDS NETS OUT_DIR AREA_SHARD N_SHARDS | trees DATA FOLDS OUT_DIR | score DATA FOLDS OUT_DIR OUT.json"""

import sys, json
import numpy as np
from areas import Area, index

mode = sys.argv[1]
if mode == "predict":
    sys.path.insert(0, sys.argv[2])


def predict(data, folds_path, nets, out, shard, n):
    import torch
    from detect import load_net, probability

    torch.set_num_threads(1)
    fo, idx = json.load(open(folds_path)), index(data)
    for a in sorted(fo["fold"])[shard::n]:
        A, net = Area(data, a, idx[a]), [load_net(f"{nets}/fold{fo['fold'][a]}.pt")]
        one = probability(net, A.X[0], A.X[-1])
        tot = np.zeros(A.shape, "f4")
        k = 0
        for i in (0, 1):
            for j in (-1, -2):
                for f in (slice(None), slice(None, None, -1)):
                    tot += probability(net, np.ascontiguousarray(A.X[i][..., f]), np.ascontiguousarray(A.X[j][..., f]))[
                        ..., f
                    ]
                    k += 1
        np.savez_compressed(f"{out}/{a}_net.npz", one=one.astype("f2"), many=(tot / k).astype("f2"))
        print(a, flush=True)


def pixels(A):
    b, a = (np.asarray(A.X[k]).astype("f4") / 1e4 for k in (0, -1))
    r = lambda x, p, q: (x[p] - x[q]) / np.maximum(x[p] + x[q], 1e-4)
    idx = lambda x: np.stack([r(x, 4, 3), r(x, 3, 2), r(x, 1, 4)])
    return np.concatenate([b, a, a - b, idx(a) - idx(b)]).reshape(18, -1).T, (idx(a) - idx(b))[0]


def trees(data, folds_path, out):
    from sklearn.ensemble import HistGradientBoostingClassifier

    fo, idx = json.load(open(folds_path)), index(data)
    rng = np.random.default_rng(0)
    S = {}
    for a in fo["fold"]:
        A = Area(data, a, idx[a])
        X, _ = pixels(A)
        y, v = A.label(0, -1).ravel(), (A.V[0] & A.V[-1]).ravel()
        p, q = np.flatnonzero(y & v), np.flatnonzero(~y & v)
        k = np.r_[p, rng.choice(q, min(len(q), 12000), replace=False)]
        S[a] = (X[k], y[k], np.r_[np.ones(len(p)), np.full(len(k) - len(p), len(q) / (len(k) - len(p)))])
    for f in range(5):
        T = [S[a] for a in S if fo["fold"][a] != f]
        m = HistGradientBoostingClassifier(max_iter=200, learning_rate=0.08, max_leaf_nodes=31, random_state=0).fit(
            *(np.concatenate(z) for z in zip(*T))
        )
        for a in (a for a in S if fo["fold"][a] == f):
            A = Area(data, a, idx[a])
            X, nd = pixels(A)
            np.savez_compressed(
                f"{out}/{a}_pix.npz", trees=m.predict_proba(X)[:, 1].reshape(A.shape).astype("f2"), ndbi=nd.astype("f2")
            )
        print("fold", f, flush=True)


def score(data, folds_path, out, dest):
    from scipy.ndimage import binary_dilation
    from sklearn.metrics import average_precision_score

    fo, idx = json.load(open(folds_path)), index(data)
    names = sorted(fo["fold"])
    M = ["ndbi", "trees", "one", "many"]
    T = np.round(np.arange(0.02, 0.96, 0.02), 2)
    D = {}
    for a in names:
        A = Area(data, a, idx[a])
        v = np.asarray(A.V[0] & A.V[-1])
        c = A.coverage(0, -1)
        z = {**np.load(f"{out}/{a}_net.npz"), **np.load(f"{out}/{a}_pix.npz")}
        P = {m: np.where(v, z[m].astype("f4"), -9) for m in M}
        Y = {r: (c >= r if r else c > 0) & v for r in (0, 0.1, 0.25, 0.5)}
        cnt = {}
        for m in M:
            for r, y in Y.items():
                cnt[m, r] = np.array([[(y & (P[m] >= t)).sum(), (P[m] >= t).sum(), y.sum()] for t in T])
        D[a] = dict(cnt=cnt, P=P, Y=Y[0.25], v=v, A=A)
    F = lambda c: 2 * c[0] / max(1, c[1] + c[2])
    res = {}
    thr = {}
    for m in M:
        for r in (0, 0.1, 0.25, 0.5):
            per = {}
            for f in range(5):
                tr = sum(D[a]["cnt"][m, r] for a in names if fo["fold"][a] != f)
                k = int(np.argmax([F(c) for c in tr]))
                if r == 0.25:
                    thr[m, f] = float(T[k])
                for a in names:
                    if fo["fold"][a] == f:
                        per[a] = D[a]["cnt"][m, r][k]
            tot = sum(per.values())
            res[f"{m}|{r}"] = dict(
                f1=float(F(tot)),
                precision=float(tot[0] / max(1, tot[1])),
                recall=float(tot[0] / tot[2]),
                f1_area=float(np.mean([F(c) for c in per.values()])),
                per_area={a: [int(x) for x in c] for a, c in per.items()},
            )
    edges = [0, 50, 100, 200, 500, 1000, 1e9]
    big = np.ones((3, 3), bool)
    for m in M:
        hit, n = np.zeros(6), np.zeros(6)
        tol = np.zeros(4)
        ap_y, ap_p = [], []
        for a in names:
            d = D[a]
            A = d["A"]
            B = d["P"][m] >= thr[m, fo["fold"][a]]
            y = d["Y"]
            tol += [(B & binary_dilation(y, big)).sum(), B.sum(), (y & binary_dilation(B, big)).sum(), y.sum()]
            ap_y.append(y[d["v"]])
            ap_p.append(d["P"][m][d["v"]])
            sub = np.asarray(A.sub)
            size = np.bincount(sub.ravel(), minlength=len(A.first)) * 4.0
            t = np.bincount(sub.ravel(), weights=np.kron(B, np.ones((5, 5))).ravel(), minlength=len(A.first)) >= 4
            new = (A.first > A.m[0]) & (A.first <= A.m[-1]) & (size > 0)
            new[0] = False
            k = np.digitize(size[new], edges) - 1
            n += np.bincount(k, minlength=6)[:6]
            hit += np.bincount(k, weights=t[new], minlength=6)[:6]
        p, r = tol[0] / max(1, tol[1]), tol[2] / tol[3]
        res[f"{m}|0.25"].update(
            ap=float(average_precision_score(np.concatenate(ap_y), np.concatenate(ap_p))),
            f1_tolerant=float(2 * p * r / max(1e-9, p + r)),
            size_edges=edges,
            size_n=n.tolist(),
            size_recall=(hit / np.maximum(n, 1)).tolist(),
        )
    rng = np.random.default_rng(0)
    g = fo["group"]
    G = sorted(set(g.values()))
    mem = {q: [a for a in names if g[a] == q] for q in G}
    draws = [[a for q in rng.choice(len(G), len(G)) for a in mem[G[q]]] for _ in range(2000)]
    v = {
        m: np.array(
            [
                [
                    F(np.sum([res[f"{m}|0.25"]["per_area"][a] for a in d], 0)),
                    np.mean([F(res[f"{m}|0.25"]["per_area"][a]) for a in d]),
                ]
                for d in draws
            ]
        )
        for m in M
    }
    ci = lambda x: np.quantile(x, [0.025, 0.975], axis=0).T.tolist()
    res["ci"] = {m: ci(v[m]) for m in M}
    res["diff"] = {f"{x} - {y}": ci(v[x] - v[y]) for x, y in (("one", "trees"), ("many", "one"), ("many", "trees"))}
    res["better"] = {
        f"{x} - {y}": sum(F(res[f"{x}|0.25"]["per_area"][a]) > F(res[f"{y}|0.25"]["per_area"][a]) for a in names)
        for x, y in (("one", "trees"), ("many", "one"), ("many", "trees"))
    }
    json.dump(res, open(dest, "w"), indent=1)
    print({k: {q: w for q, w in r.items() if q != "per_area"} if isinstance(r, dict) else r for k, r in res.items()})


if __name__ == "__main__":
    {
        "predict": lambda: predict(*sys.argv[3:7], int(sys.argv[7]), int(sys.argv[8])),
        "trees": lambda: trees(*sys.argv[2:5]),
        "score": lambda: score(*sys.argv[2:6]),
    }[mode]()
