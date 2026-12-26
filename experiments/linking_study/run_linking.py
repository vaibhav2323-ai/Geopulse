"""Linking experiment. Every number for an area comes from models and settings fitted on other areas.
usage: run_linking.py REPO SN7.pkl SMART.pkl OUT_STEM sn7,transfer,local [WORKERS]"""

import os, sys, json, pickle, copy, time, warnings

os.environ["OMP_NUM_THREADS"] = "1"  # one thread per worker process
warnings.simplefilter("ignore")
sys.path.insert(0, sys.argv[1])
from concurrent.futures import ProcessPoolExecutor
import numpy as np
from shapely.geometry import shape
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from linking import FEATURES, GEOMETRY, TIME, SPECTRA, candidate_pairs, group, truth_matrix, score, rates

SETS = {
    "distance": ["gap_m"],
    "centroid": ["centroid_m"],
    "geometry": GEOMETRY + TIME,
    "geometry+spectra": GEOMETRY + TIME + SPECTRA,
    "all": FEATURES,
}
GROUPING = ("greedy", "connected", "average")
P_GRID = np.array([0.02, 0.05, 0.1, 0.15, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9])
D_GRID = np.array([0, 5, 10, 15, 20, 30, 40, 60, 80, 100, 150, 200])
SEED = 0


def prepare(kv):
    a, r = kv
    D = r["dets"]
    q, X = candidate_pairs(D)
    t = truth_matrix(D)
    lab, off = np.zeros(len(D), bool), np.zeros(len(D), bool)
    lab[t[0]] = True
    off[t[4]] = True
    pos = np.full(len(D), -1)
    pos[t[0]] = np.arange(len(t[0]))
    a_, b_ = q[:, 0], q[:, 1]
    both = lab[a_] & lab[b_]
    use = both | (lab[a_] & off[b_]) | (off[a_] & lab[b_])
    y = np.zeros(len(q), bool)
    y[both] = t[3][pos[a_[both]], pos[b_[both]]]
    return a, dict(dets=D, step=np.array([d["step"] for d in D], int), q=q, X=X, truth=t, use=use, y=y)


def columns(name):
    return [FEATURES.index(f) for f in SETS[name]]


DOWN = ("gap_m", "centroid_m")
UP = ("overlap", "overlap_small")  # a larger distance never helps, a larger overlap never hurts
EVEN = 200.0  # an area with n pairs gets total weight n / (n + EVEN), so that no single area dominates


def fit(kind, feats, A, names):
    """kind: logistic or trees, with +even for weights that balance the areas and +mono for the distance and overlap constraints."""
    c = columns(feats)
    base, *extra = kind.split("+")
    X = np.concatenate([A[a]["X"][A[a]["use"]][:, c] for a in names])
    y = np.concatenate([A[a]["y"][A[a]["use"]] for a in names])
    w = (
        np.concatenate([np.full(int(A[a]["use"].sum()), 1 / (A[a]["use"].sum() + EVEN)) for a in names])
        if "even" in extra
        else np.ones(len(y))
    )
    w = w * len(w) / w.sum()
    if base == "logistic":
        m = make_pipeline(StandardScaler(), LogisticRegression(C=1.0, max_iter=3000))
        return m.fit(X, y, logisticregression__sample_weight=w), c
    mono = [-1 if f in DOWN else 1 if f in UP else 0 for f in SETS[feats]] if "mono" in extra else None
    m = HistGradientBoostingClassifier(
        max_iter=150,
        learning_rate=0.05,
        max_leaf_nodes=8,
        min_samples_leaf=40,
        l2_regularization=5.0,
        monotonic_cst=mono,
        random_state=SEED,
    )
    return m.fit(X, y, sample_weight=w), c


def apply(mc, r):
    return mc[0].predict_proba(r["X"][:, mc[1]])[:, 1] if len(r["X"]) else np.zeros(0)


DATA = {}  # filled before the workers start, so that they share the pair tables without copying


def fit_and_apply(job):
    """Fit one model without some blocks and return its probabilities for the areas asked for."""
    m, train, want = job
    mc = fit(*MODELS[m], DATA["pool"], train)
    return {k: apply(mc, DATA[k[0]][k[1]]) for k in want}


def run_group(r, s, thr, how):
    """Distance rules: score is minus the distance; for average linkage a pair within the limit counts one, others zero."""
    if how == "average" and thr <= 0:
        s, thr = (s >= thr).astype(float), 0.5
    return group(len(r["dets"]), r["step"], r["q"], s, thr, how)


def trial(job):
    """Mean association accuracy of one area for every grouping method and limit."""
    r, s, grid = job
    out = {}
    for how in GROUPING:
        for t in grid:
            x = score(r["dets"], run_group(r, s, t, how), r["truth"])
            out[how, float(t)] = x["ass"] / x["n"] if x else None
    return out


def choose(tables):
    """Setting with the best mean over the areas given; the first one wins a tie."""
    keys = list(tables[0])
    return max(keys, key=lambda k: np.mean([t[k] for t in tables if t[k] is not None]))


def v_rules(j):
    from terramind import event_engine as E

    a, r, cfg = j
    D = copy.deepcopy(
        [
            {
                k: v
                for k, v in d.items()
                if k not in ("utm", "before_mean", "after_mean", "objects", "other", "step", "unclear")
            }
            for d in r["dets"]
        ]
    )
    res = E.process_detections(
        D, [], roi_id=None, roi_name="x", provenance={"run_id": "r"}, cfg=E.AssociationConfig(**cfg)
    )
    lab = {}
    for e in res["events"].values():
        if e["lifecycle_state"] == "resolved":
            continue
        for d in e["detection_records"]:
            lab[d["detection_id"]] = e["event_id"]
    names = {e: i for i, e in enumerate(sorted(set(lab.values())))}
    return a, np.array(
        [
            names[lab[d["detection_id"]]] if d["detection_id"] in lab else len(names) + i
            for i, d in enumerate(r["dets"])
        ],
        int,
    )


def overlap_last(r):
    """Join the site whose last outline overlaps most, if the overlap (IoU) is at least 0.1."""
    s = r["X"][:, FEATURES.index("overlap")] if len(r["X"]) else np.zeros(0)
    return group(len(r["dets"]), r["step"], r["q"], s, 0.1, "greedy")


MODELS = {
    "logistic, distance only": ("logistic", "distance"),
    "logistic, geometry": ("logistic", "geometry"),
    "logistic, all": ("logistic", "all"),
    "trees, geometry": ("trees", "geometry"),
    "trees, geometry+spectra": ("trees", "geometry+spectra"),
    "trees, all": ("trees", "all"),
}


def experiment(A, fold, workers=4, train_pool=None):
    """fold: area -> held-out block. train_pool: (areas, blocks) to fit on when nothing of A may be used (transfer)."""
    pool, pf = train_pool or (A, fold)
    blocks = sorted(set(fold.values())) if train_pool is None else [None]
    dist = {"outline distance": "gap_m", "centroid distance": "centroid_m"}
    sites, prob, chosen = {m: {} for m in [*dist, *MODELS]}, {m: {} for m in MODELS}, {}
    away = lambda r, m: -r["X"][:, FEATURES.index(dist[m])]
    part = lambda b: [a for a in A if train_pool is not None or fold[a] == b]
    DATA.update(pool=pool, test=A)
    jobs = {}
    for m in MODELS:
        for (
            b
        ) in blocks:  # b is tested; c is held out inside the training side so that settings are chosen on unseen areas
            jobs.setdefault((m, frozenset({b})), []).extend(("test", a) for a in part(b))
            for c in sorted({pf[a] for a in pool} - {b}):
                jobs.setdefault((m, frozenset({b, c})), []).extend(
                    ("pool", a) for a in pool if pf[a] in (b, c) and b is not None or b is None and pf[a] == c
                )
    with ProcessPoolExecutor(workers) as ex:
        got = dict(
            zip(
                jobs,
                ex.map(
                    fit_and_apply,
                    [(m, [a for a in pool if pf[a] not in out], sorted(set(w))) for (m, out), w in jobs.items()],
                ),
            )
        )
        print("models fitted", len(jobs), flush=True)
        # every grouping method and limit is tried once per area and score; the same table then serves all test blocks
        tj, key = [], []
        for m in dist:
            key += [(m, None, a) for a in pool]
            tj += [(slim(pool[a]), away(pool[a], m), -D_GRID) for a in pool]
        for (m, out), g in got.items():
            for (w, a), p in g.items():
                if w == "pool":
                    key.append((m, out, a))
                    tj.append((slim(pool[a]), p, P_GRID))
        tab = dict(zip(key, ex.map(trial, tj, chunksize=4)))
        print("settings tried", len(tj), flush=True)
        for b in blocks:
            tr = [a for a in pool if pf[a] != b]
            for m in [*dist, *MODELS]:
                how = chosen[f"{m} | {b}"] = choose(
                    [tab[(m, None, a) if m in dist else (m, frozenset({b, pf[a]}), a)] for a in tr]
                )
                for a in part(b):
                    s = away(A[a], m) if m in dist else got[m, frozenset({b})]["test", a]
                    if m not in dist:
                        prob[m][a] = s
                    sites[m][a] = run_group(A[a], s, how[1], how[0])
        sites["never link"] = {a: np.arange(len(r["dets"])) for a, r in A.items()}
        sites["overlap with last outline"] = {a: overlap_last(r) for a, r in A.items()}
        for n, cfg in (("version 0.6 rules", dict(method="rules")), ("version 1.0 engine", dict(method="confidence"))):
            sites[n] = dict(ex.map(v_rules, [(a, r, cfg) for a, r in A.items()]))
    return sites, prob, chosen


def slim(r):
    return dict(dets=[None] * len(r["dets"]), step=r["step"], q=r["q"], truth=r["truth"])


def deal(groups, k=5):
    """Whole groups dealt to k blocks, largest group first, always to the smallest block."""
    by = {}
    n = [0] * k
    out = {}
    for a, g in groups.items():
        by.setdefault(g, []).append(a)
    for g in sorted(by, key=lambda g: (-len(by[g]), g)):
        b = n.index(min(n))
        n[b] += len(by[g])
        out.update({a: b for a in by[g]})
    return out


def bootstrap(rows, areas, groups, ref, n=2000):
    """Paired bootstrap over independent groups of areas."""
    rng = np.random.default_rng(SEED)
    G = sorted(set(groups[a] for a in areas))
    mem = {g: [a for a in areas if groups[a] == g] for g in G}
    out = {}
    draws = [[a for g in rng.choice(len(G), len(G)) for a in mem[G[g]]] for _ in range(n)]
    base = [rates([rows[ref][a] for a in d]) for d in draws]
    for m in rows:
        v = [rates([rows[m][a] for a in d]) for d in draws]
        q = lambda x: [float(np.quantile(x, 0.025)), float(np.quantile(x, 0.975))]
        out[m] = {
            k: dict(ci=q([x[k] for x in v]), diff_ci=q([x[k] - y[k] for x, y in zip(v, base)]))
            for k in ("assa_area", "assa", "assa_linkable", "f1", "split", "mixed")
        }
    return out


def calibration(A, prob, areas, bins=10):
    p = np.concatenate([prob[a][A[a]["use"]] for a in areas])
    y = np.concatenate([A[a]["y"][A[a]["use"]] for a in areas]).astype(float)
    k = np.minimum((p * bins).astype(int), bins - 1)
    tab = [
        dict(n=int((k == i).sum()), p=float(p[k == i].mean()), y=float(y[k == i].mean()))
        for i in range(bins)
        if (k == i).any()
    ]
    return dict(
        n=len(p),
        base=float(y.mean()),
        brier=float(((p - y) ** 2).mean()),
        brier_base=float(((y.mean() - y) ** 2).mean()),
        ece=float(sum(t["n"] * abs(t["p"] - t["y"]) for t in tab) / len(p)),
        table=tab,
    )


def report(name, A, groups, res, ref="outline distance"):
    sites, prob, chosen = res
    rows = {m: {a: score(A[a]["dets"], s[a], A[a]["truth"]) for a in A} for m, s in sites.items()}
    loose = {m: {a: score(A[a]["dets"], s[a], A[a]["truth"], count_off=False) for a in A} for m, s in sites.items()}
    areas = [a for a in A if rows["never link"][a] and rows["never link"][a]["n_link"]]
    out = dict(
        labelled_only={m: rates([r[a] for a in areas]) for m, r in loose.items()},
        areas=areas,
        groups={a: groups[a] for a in areas},
        total={m: rates([r[a] for a in areas]) for m, r in rows.items()},
        ci=bootstrap(rows, areas, groups, ref),
        per_area={m: {a: r[a] for a in areas} for m, r in rows.items()},
        chosen=chosen,
        calibration={m: calibration(A, p, areas) for m, p in prob.items()},
    )
    print(
        f"\n== {name}: {len(areas)} areas, {len(set(out['groups'].values()))} groups, detections {sum(len(A[a]['dets']) for a in areas)}, labelled {sum(len(A[a]['truth'][0]) for a in areas)}"
    )
    for m, t in out["total"].items():
        print(
            f"{m:28s} AssA {t['assa_area']:.3f} pooled {t['assa']:.3f} linkable {t['assa_linkable']:.3f} F1 {t['f1']:.3f} P {t['precision']:.3f} R {t['recall']:.3f} split {t['split']:.3f} mixed {t['mixed']:.3f} | diff {out['ci'][m]['assa_area']['diff_ci']}"
        )
    for m, c in out["calibration"].items():
        print(f"{m:28s} brier {c['brier']:.4f} (base {c['brier_base']:.4f}) ece {c['ece']:.4f} n {c['n']}")
    sys.stdout.flush()
    return out


def main(sn7, smart, stem, parts, n):
    """Writes <stem>_<part>.json, and a .pkl with the sites and probabilities."""
    from areas import groups as near_groups

    t0 = time.time()
    S = pickle.load(open(sn7, "rb"))
    M = pickle.load(open(smart, "rb")) if {"transfer", "local"} & set(parts) else {}

    def save(name, A, groups, res):
        out = report(name, A, groups, res)
        json.dump(out, open(f"{stem}_{name}.json", "w"), indent=1)
        pickle.dump(res[:2], open(f"{stem}_{name}.pkl", "wb"))
        print("seconds", round(time.time() - t0), flush=True)

    with ProcessPoolExecutor(n) as ex:
        A, B = dict(ex.map(prepare, S.items())), dict(ex.map(prepare, M.items()))
    fold = {a: S[a]["fold"] for a in S}
    gm = near_groups({a: np.mean([shape(d["geometry"]).centroid.coords[0] for d in M[a]["dets"]], 0) for a in M})
    if "sn7" in parts:
        save("sn7", A, {a: S[a]["group"] for a in S}, experiment(A, fold, n))
    if "transfer" in parts:
        save("transfer", B, gm, experiment(B, gm, n, (A, fold)))
    if "local" in parts:
        save("local", B, gm, experiment(B, deal(gm), n))


if __name__ == "__main__":
    main(*sys.argv[2:5], sys.argv[5].split(","), int(sys.argv[6]) if len(sys.argv) > 6 else 4)
