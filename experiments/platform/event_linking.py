"""Experiment B: does the event engine link detections of the same real construction, and keep different ones apart?

Truth comes from SpaceNet 7's tracked, human-labelled buildings, not from a distance rule:
  same      = two detections touch at least one common new building
  different = both touch new buildings and no building of one is within 100 m of a building of the other
  (pairs in between, and detections without any labelled new building, are not scored but do run through the engine)
Site view: new buildings within 50 m of each other form one site; merge rate and split rate count sites and events.
usage: event_linking.py fit|test detections.pkl out.json"""

import sys, json, pickle, time, copy
import paths
import numpy as np
from concurrent.futures import ProcessPoolExecutor
from shapely.geometry import shape
from terramind import event_engine as E
from terramind.geo import geometry_iou, geometry_distance_m, overlap_fraction_of_smaller

FAR = 100.0
_C = {}


def centers(aoi):
    if aoi not in _C:
        from cnn_data import AOI

        a = AOI(aoi)
        n = int(a.sub.max()) + 1
        r, c = np.nonzero(a.sub)
        k = a.sub[r, c]
        w = np.bincount(k, minlength=n).clip(1)
        _C[aoi] = np.stack([np.bincount(k, r, n) / w, np.bincount(k, c, n) / w], 1) * 2.0  # metres
    return _C[aoi]


def sites(aoi, dets, link=50.0):
    ids = sorted({b for d in dets for b in d["buildings"]})
    if not ids:
        return {}
    from scipy.spatial import cKDTree
    from scipy.sparse import coo_matrix
    from scipy.sparse.csgraph import connected_components

    xy = centers(aoi)[ids]
    p = np.array(list(cKDTree(xy).query_pairs(link))).reshape(-1, 2)
    _, l = connected_components(
        coo_matrix((np.ones(len(p)), (p[:, 0], p[:, 1])), shape=(len(ids),) * 2), directed=False
    )
    return dict(zip(ids, l))


def truth(aoi, dets):
    from scipy.spatial.distance import cdist

    L = [i for i, d in enumerate(dets) if d["buildings"]]
    xy = centers(aoi)
    S = [set(dets[i]["buildings"]) for i in L]
    same, diff = [], []
    for a in range(len(L)):
        for b in range(a):
            if S[a] & S[b]:
                same.append((L[b], L[a]))
            elif cdist(xy[list(S[a])], xy[list(S[b])]).min() >= FAR:
                diff.append((L[b], L[a]))
    return L, same, diff


def labels_from_engine(dets, cfg):
    r = E.process_detections(copy.deepcopy(dets), [], roi_id=None, roi_name="x", provenance={"run_id": "r"}, cfg=cfg)
    lab = {}
    for e in r["events"].values():
        if e["lifecycle_state"] == "resolved":
            continue
        for d in e["detection_records"]:
            lab[d["detection_id"]] = e["event_id"]
    return [lab[d["detection_id"]] for d in dets], r


def simple(dets, rule):
    ev = []
    lab = [None] * len(dets)
    for i in sorted(range(len(dets)), key=lambda i: (dets[i]["after"]["date"], -dets[i]["area_ha"])):
        g = shape(dets[i]["geometry"])
        best = None
        for k, e in enumerate(ev):
            if rule == "iou_last":
                if g.intersects(e["last"]):
                    s = geometry_iou(dets[i]["geometry"], e["lastg"])
                    if s >= 0.1 and (best is None or s > best[0]):
                        best = (s, k)
            elif rule == "nearest_100m":
                c, o = g.centroid, e["last"].centroid
                dist = np.hypot((c.x - o.x) * 111320 * np.cos(np.radians(c.y)), (c.y - o.y) * 110570)
                if dist <= 100 and (best is None or -dist > best[0]):
                    best = (-dist, k)
        if rule == "never link" or best is None:
            ev.append(dict(last=g, lastg=dets[i]["geometry"]))
            lab[i] = len(ev) - 1
        else:
            ev[best[1]].update(last=g, lastg=dets[i]["geometry"])
            lab[i] = best[1]
    return lab


def score(aoi, dets, lab, tr):
    L, same, diff = tr
    tp = sum(lab[a] == lab[b] for a, b in same)
    fp = sum(lab[a] == lab[b] for a, b in diff)
    st = sites(aoi, dets)
    ev = {}
    si = {}
    for i in L:
        ss = {st[b] for b in dets[i]["buildings"]}
        ev.setdefault(lab[i], set()).update(ss)
        for s in ss:
            si.setdefault(s, []).append(lab[i])
    multi = [v for v in si.values() if len(v) > 1]
    return dict(
        aoi=aoi,
        tp=int(tp),
        fn=len(same) - int(tp),
        fp=int(fp),
        tn=len(diff) - int(fp),
        events=len(set(lab)),
        labelled_events=len(ev),
        merged_events=sum(len(v) > 1 for v in ev.values()),
        sites_with_2plus=len(multi),
        split_sites=sum(len(set(v)) > 1 for v in multi),
        detections=len(dets),
        labelled=len(L),
    )


def total(rows):
    S = lambda k: sum(r[k] for r in rows)
    p = S("tp") / max(1, S("tp") + S("fp"))
    r = S("tp") / max(1, S("tp") + S("fn"))
    return dict(
        precision=p,
        recall=r,
        f1=2 * p * r / max(1e-9, p + r),
        false_link_rate=S("fp") / max(1, S("fp") + S("tn")),
        merge_rate=S("merged_events") / max(1, S("labelled_events")),
        split_rate=S("split_sites") / max(1, S("sites_with_2plus")),
        **{
            k: S(k)
            for k in ("tp", "fn", "fp", "tn", "events", "detections", "labelled", "labelled_events", "sites_with_2plus")
        },
    )


def pairs_features(dets, tr):
    """training rows for the link model: earlier detection plays the event"""
    _, same, diff = tr
    X, Y = [], []
    for y, P in ((1, same), (0, diff)):
        for a, b in P:
            if dets[a]["after"]["date"] > dets[b]["after"]["date"]:
                a, b = b, a
            A, B = dets[a], dets[b]
            ga, gb = shape(A["geometry"]), shape(B["geometry"])
            if ga.distance(gb) * 111320 > 250:
                continue
            i = geometry_iou(A["geometry"], B["geometry"])
            o = overlap_fraction_of_smaller(A["geometry"], B["geometry"]) if i > 0 else 0.0
            d = 0.0 if i > 0 else geometry_distance_m(A["geometry"], B["geometry"])
            X.append(
                E.link_features(
                    {"affected_area_ha": A["area_ha"], "change_category": A["change_category"]},
                    B,
                    i,
                    o,
                    d,
                    E._gap_days(A["after"]["date"], B["after"]["date"]),
                )
            )
            Y.append(y)
    return X, Y


def work(j):
    aoi, dets, name, cfg = j
    tr = truth(aoi, dets)
    t = time.time()
    if cfg is None:
        lab = simple(dets, name)
    else:
        lab, _ = labels_from_engine(dets, E.AssociationConfig(**cfg))
    return name, score(aoi, dets, lab, tr) | dict(sec=round(time.time() - t, 2))


def run_all(D, methods, workers=4):
    out = {}
    with ProcessPoolExecutor(workers) as ex:
        for n, r in ex.map(work, [(a, v, n, c) for n, c in methods.items() for a, v in D.items()], chunksize=1):
            out.setdefault(n, []).append(r)
            print(".", n, r["aoi"][:10], r["detections"], r["sec"], flush=True)
    return {n: dict(total=total(r), per_area=r) for n, r in out.items()}


def show(o):
    for n, r in o.items():
        t = r["total"]
        print(
            f"{n:34s} P {t['precision']:.3f} R {t['recall']:.3f} F1 {t['f1']:.3f} merge {t['merge_rate']:.3f} split {t['split_rate']:.3f} events {t['events']}/{t['detections']}",
            flush=True,
        )


BASE = {"never link": None, "iou_last": None, "nearest_100m": None, "v0.6 rules": dict(method="rules")}


def load_dets(p, det=None):
    d = pickle.load(open(p, "rb"))["res"]
    return {k: [x for x in v["dets"] if det is None or x["index"] == det] for k, v in d.items()}


def fit(D):
    """logistic link model; leave-one-area-out AUC is reported, the final fit uses all validation areas"""
    from sklearn.linear_model import LogisticRegression
    from sklearn.metrics import roc_auc_score

    with ProcessPoolExecutor(4) as ex:
        P = list(ex.map(_pf, D.items()))
    X = np.concatenate([np.array(p[0]).reshape(-1, 6) for p in P])
    Y = np.concatenate([p[1] for p in P]).astype(int)
    G = np.concatenate([[i] * len(p[1]) for i, p in enumerate(P)])
    sd = X.std(0) + 1e-9
    mk = lambda: LogisticRegression(C=1.0, class_weight="balanced", max_iter=2000)
    oof = np.zeros(len(Y))
    for g in np.unique(G):
        oof[G == g] = mk().fit(X[G != g] / sd, Y[G != g]).predict_proba(X[G == g] / sd)[:, 1]
    m = mk().fit(X / sd, Y)
    d = X[:, 2]
    return dict(
        coef=(m.coef_[0] / sd).round(5).tolist(),
        intercept=round(float(m.intercept_[0]), 5),
        pairs=len(Y),
        positives=int(Y.sum()),
        loao_auc=float(roc_auc_score(Y, oof)),
        auc_distance_only=float(roc_auc_score(Y, -d)),
    )


def _pf(kv):
    return pairs_features(kv[1], truth(*kv))


def cases(D, areas, per=6):
    """Representative single decisions from the smaller test areas: what the old rules and the new engine did with the same pair."""
    out = []
    for aoi in areas:
        dets = D[aoi]
        tr = truth(aoi, dets)
        new, _ = labels_from_engine(dets, E.AssociationConfig())
        old, _ = labels_from_engine(dets, E.AssociationConfig(method="rules"))
        got = {}
        for kind, P, want in (("same", tr[1], True), ("different", tr[2], False)):
            for i, j in P:
                n, o = (new[i] == new[j]) == want, (old[i] == old[j]) == want
                k = (
                    kind,
                    "both right"
                    if n and o
                    else "fixed by the new method"
                    if n
                    else "broken by the new method"
                    if o
                    else "both wrong",
                )
                if k[1] == "both right" or got.get(k, 0) >= per:
                    continue
                got[k] = got.get(k, 0) + 1
                A, B = dets[i], dets[j]
                out.append(
                    dict(
                        area=aoi,
                        truth=kind + (" building site" if kind == "same" else " building sites"),
                        outcome=k[1],
                        shared_buildings=len(set(A["buildings"]) & set(B["buildings"])),
                        first=dict(
                            id=A["detection_id"],
                            signal=A["change_category"],
                            before=A["before"]["date"],
                            after=A["after"]["date"],
                            ha=A["area_ha"],
                        ),
                        second=dict(
                            id=B["detection_id"],
                            signal=B["change_category"],
                            before=B["before"]["date"],
                            after=B["after"]["date"],
                            ha=B["area_ha"],
                        ),
                        distance_m=round(float(geometry_distance_m(A["geometry"], B["geometry"])), 1),
                        iou=round(float(geometry_iou(A["geometry"], B["geometry"])), 3),
                        geometries=[A["geometry"], B["geometry"]],
                    )
                )
    return out


if __name__ == "__main__":
    mode, pk, out = sys.argv[1:4]
    D = load_dets(pk)
    MP = paths.LINK_MODEL
    if mode == "fit":
        f = fit(D)
        print(f, flush=True)
        prev = json.load(open(MP))
        json.dump(
            {
                "version": "link-logit-v1",
                "features": E.LINK_FEATURES,
                **f,
                "threshold": 0.5,
                "merge_threshold": 0.8,
                "search_m": 60,
                "max_extent_m": 1500,
            },
            open(MP, "w"),
            indent=1,
        )
        grid = {}
        # Automatic merging at lower confidence made every score worse in the first round (runs/link_val_dev*.json), so only strict values are tried.
        for t, am in ((0.85, None), (0.9, None), (0.94, None), (0.97, None), (0.94, 0.99), (0.94, 0.998)):
            grid[f"t{t} merge {am or 'off'}"] = dict(
                method="confidence",
                min_link_confidence=t,
                search_m=60,
                merge_confidence=am or 0.99,
                auto_merge=am is not None,
                max_extent_m=1500,
            )
        o = run_all(D, {**BASE, **grid})
        show(o)
        names = [n for n in grid]
        best = max(names, key=lambda n: o[n]["total"]["f1"])
        print("best", best)
        c = grid[best]
        json.dump(
            {
                "version": "link-logit-v1",
                "features": E.LINK_FEATURES,
                **f,
                "threshold": c["min_link_confidence"],
                "merge_threshold": c["merge_confidence"],
                "auto_merge": c["auto_merge"],
                "search_m": c["search_m"],
                "max_extent_m": 1500,
                "chosen_on": "SpaceNet 7 validation areas",
            },
            open(MP, "w"),
            indent=1,
        )
        json.dump(dict(fit=f, validation={n: o[n]["total"] for n in o}, chosen=best), open(out, "w"), indent=1)
    else:
        o = run_all(
            D,
            {
                **BASE,
                "v1.0 confidence": dict(method="confidence"),
                "v1.0 + automatic merging 0.998": dict(method="confidence", auto_merge=True, merge_confidence=0.998),
            },
        )
        show(o)
        rng = np.random.default_rng(0)
        n = len(D)
        dr = rng.integers(0, n, (2000, n))  # whole areas are drawn again
        for k, r in o.items():
            f = [total([r["per_area"][i] for i in d])["f1"] for d in dr]
            r["f1_95"] = [float(np.quantile(f, q)) for q in (0.025, 0.975)]
        by = lambda k: {x["aoi"]: x for x in o[k]["per_area"]}
        a, b = by("v1.0 confidence"), by("v0.6 rules")
        A = list(a)
        df = [total([a[A[i]] for i in d])["f1"] - total([b[A[i]] for i in d])["f1"] for d in dr]
        o["v1.0 minus v0.6 F1"] = dict(
            difference=o["v1.0 confidence"]["total"]["f1"] - o["v0.6 rules"]["total"]["f1"],
            low=float(np.quantile(df, 0.025)),
            high=float(np.quantile(df, 0.975)),
        )
        json.dump(o, open(out, "w"), indent=1)
        json.dump(
            cases(D, sorted(D, key=lambda k: len(D[k]))[:6]), open(out.replace(".json", "_cases.json"), "w"), indent=1
        )
