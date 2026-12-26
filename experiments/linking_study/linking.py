"""Link detections from different dates into persistent sites.

Three parts, kept apart so that each can be swapped in an ablation:
  1. a score for a pair of detections (distance only, or a fitted model that returns a probability)
  2. a grouping method that turns pair scores into sites (greedy, connected, average)
  3. measures of the result against human-tracked objects"""

from __future__ import annotations
from collections import defaultdict
from datetime import date
import heapq
import numpy as np
from shapely.strtree import STRtree

NEGLIGIBLE = 0.01
REACH_M = 250.0  # pairs farther apart than this are never joined directly
GEOMETRY = ["gap_m", "centroid_m", "overlap", "overlap_small", "log_area_a", "log_area_b", "log_area_ratio"]
TIME = ["steps", "days"]
SPECTRA = ["change_cosine", "change_l2", "state_l2", "prob_a", "prob_b"]
CONTEXT = ["rank_a", "rank_b", "near_a", "near_b", "nearest_gap_a", "nearest_gap_b"]
FEATURES = GEOMETRY + TIME + SPECTRA + CONTEXT


def days(a, b):
    return (date.fromisoformat(b) - date.fromisoformat(a)).days


def candidate_pairs(dets, reach=REACH_M):
    """All pairs from different date intervals within reach, earlier one first, with their features."""
    if len(dets) < 2:
        return np.zeros((0, 2), int), np.zeros((0, len(FEATURES)))
    G = [d["utm"] for d in dets]
    step = np.array([d["step"] for d in dets])
    tree = STRtree(G)
    q = tree.query(G, predicate="dwithin", distance=reach).T
    q = q[step[q[:, 0]] < step[q[:, 1]]]
    if not len(q):
        return np.zeros((0, 2), int), np.zeros((0, len(FEATURES)))
    A, B = q[:, 0], q[:, 1]
    arr = np.array(G, dtype=object)
    import shapely

    gap = shapely.distance(arr[A], arr[B])
    cen = shapely.centroid(arr)
    cd = shapely.distance(cen[A], cen[B])
    area = shapely.area(arr)
    inter = np.zeros(len(q))
    t = gap <= 0
    inter[t] = shapely.area(shapely.intersection(arr[A[t]], arr[B[t]]))
    chg = np.array([d["after_mean"] - d["before_mean"] for d in dets])
    aft = np.array([d["after_mean"] for d in dets])
    bef = np.array([d["before_mean"] for d in dets])
    prob = np.array([d["mean_delta"] for d in dets])
    cos = (chg[A] * chg[B]).sum(1) / (np.linalg.norm(chg[A], axis=1) * np.linalg.norm(chg[B], axis=1) + 1e-9)
    # context: how many other partners compete for the same link in the same pair of intervals
    rank = np.zeros((2, len(q)))
    near = np.zeros((2, len(q)))
    first = np.zeros((2, len(q)))
    for side, (me, other) in enumerate(((A, B), (B, A))):
        order = np.lexsort((cd, step[other], me))
        key = me[order] * 10_000 + step[other][order]
        start = np.r_[0, np.flatnonzero(np.diff(key)) + 1]
        size = np.diff(np.r_[start, len(key)])
        s = np.repeat(start, size)
        rank[side, order] = np.arange(len(key)) - s
        near[side, order] = np.repeat(size, size)
        first[side, order] = np.minimum.reduceat(gap[order], start).repeat(size)
    X = np.column_stack(
        [
            gap,
            cd,
            inter / (area[A] + area[B] - inter),
            inter / np.minimum(area[A], area[B]),
            np.log(area[A]),
            np.log(area[B]),
            np.log(area[B] / area[A]),
            step[B] - step[A],
            [days(dets[a]["after"]["date"], dets[b]["before"]["date"]) for a, b in q],
            cos,
            np.linalg.norm(chg[A] - chg[B], axis=1),
            np.linalg.norm(aft[A] - bef[B], axis=1),
            prob[A],
            prob[B],
            rank[0],
            rank[1],
            near[0],
            near[1],
            first[0],
            first[1],
        ]
    )
    return q, X


def group(n, step, pairs, score, threshold, method):
    """Site number per detection. `score` is higher for likelier links; only pairs at or above the threshold can start a join."""
    parent = np.arange(n)

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    ok = score >= threshold
    if method == "connected":
        for a, b in pairs[ok]:
            a, b = find(a), find(b)
            if a != b:
                parent[max(a, b)] = min(a, b)
    elif method == "greedy":  # in time order every detection joins the site of its best earlier partner
        best = {}
        for (a, b), s in zip(pairs[ok], score[ok]):
            if b not in best or s > best[b][0]:
                best[b] = (s, a)
        for b in sorted(best, key=lambda k: step[k]):
            parent[b] = find(best[b][1])
    elif method == "average":  # mean score over all cross-date pairs of two sites; pairs out of reach count as zero
        T = int(step.max()) + 1 if n else 1
        hist = np.zeros((n, T))
        hist[np.arange(n), step] = 1
        total = [defaultdict(float) for _ in range(n)]
        heap = []
        alive = np.ones(n, bool)
        ver = np.zeros(n, int)
        keep = score >= NEGLIGIBLE  # tiny scores hardly move a mean, but cost most of the time
        for (a, b), s in zip(pairs[keep].tolist(), score[keep].tolist()):
            total[a][b] += s
            total[b][a] += s
            if s >= threshold:
                heapq.heappush(heap, (-s, a, b, 0, 0))
        while heap:
            s, a, b, va, vb = heapq.heappop(heap)
            if not (alive[a] and alive[b]) or ver[a] != va or ver[b] != vb:
                continue
            alive[b] = False
            parent[b] = a
            hist[a] += hist[b]
            ver[a] += 1
            total[a].pop(b, None)
            for k, v in total[b].items():
                if k != a:
                    total[a][k] += v
                    total[k].pop(b, None)
                    total[k][a] = total[a][k]
            for k, v in total[a].items():
                if not alive[k]:
                    continue
                m = hist[a].sum() * hist[k].sum() - (hist[a] * hist[k]).sum()
                if m > 0 and v / m >= threshold:
                    heapq.heappush(heap, (-v / m, a, k, ver[a], ver[k]))
    else:
        raise ValueError(method)
    return np.array([find(i) for i in range(n)])


def truth_matrix(dets):
    """Labelled detections, objects they touch, cross-date mask, whether two of them share an object, and the patches known to be on no object."""
    L = [i for i, d in enumerate(dets) if d["objects"]]
    off = [i for i, d in enumerate(dets) if not d["objects"] and not d.get("unclear")]
    col = {}
    for i in L:
        for o in dets[i]["objects"]:
            col.setdefault(o, len(col))
    M = np.zeros((len(L), len(col)), bool)
    for r, i in enumerate(L):
        M[r, [col[o] for o in dets[i]["objects"]]] = True
    s = np.array([dets[i]["step"] for i in L], int)
    same = (M.astype("f4") @ M.T.astype("f4")) > 0
    return (
        np.array(L, int),
        M,
        s[:, None] != s[None],
        same,
        np.array(off, int),
        s,
        np.array([dets[i]["step"] for i in off], int),
    )


def score(dets, site, truth, count_off=True):
    """Counts for one area. Rates are formed later so that areas can be pooled or resampled."""
    L, M, cross, same, off, step, off_step = truth
    if not len(L):
        return None
    lab = site[L]
    J = (lab[:, None] == lab[None]) & cross
    S = same & cross
    extra = np.zeros(len(L), int)
    if count_off and len(off):  # partners from other dates that lie on no object at all
        n_ev, T = int(site.max()) + 1, int(max(step.max(), off_step.max())) + 1
        H = np.bincount(site[off] * T + off_step, minlength=n_ev * T).reshape(n_ev, T)
        extra = H[lab].sum(1) - H[lab, step]
    tpa, union = (J & S).sum(1) + 1, (J | S).sum(1) + 1 + extra
    iu = np.triu_indices(len(L), 1)
    mixed = 0
    events = np.unique(lab)
    for e in events:  # mixed: holds two detections from different dates known to belong to different places
        k = np.flatnonzero(lab == e)
        mixed += bool(extra[k].any() or (cross & ~same)[np.ix_(k, k)].any())
    split = multi = 0
    for o in range(M.shape[1]):
        k = np.flatnonzero(M[:, o])
        if cross[np.ix_(k, k)].any():
            multi += 1
            split += len(np.unique(lab[k])) > 1
    linkable = S.any(1)
    return dict(
        ass=float((tpa / union).sum()),
        n=len(L),
        ass_link=float((tpa / union)[linkable].sum()),
        n_link=int(linkable.sum()),
        tp=int((J & S)[iu].sum()),
        fp=int((J & ~S)[iu].sum() + extra.sum()),
        fn=int((~J & S)[iu].sum()),
        events=len(events),
        mixed=int(mixed),
        objects=multi,
        split=int(split),
        detections=len(dets),
    )


def rates(rows):
    s = lambda k: sum(r[k] for r in rows)
    f = 2 * s("tp") / max(1, 2 * s("tp") + s("fp") + s("fn"))
    return dict(
        assa=s("ass") / max(1, s("n")),
        assa_area=float(np.mean([r["ass"] / r["n"] for r in rows])),
        assa_linkable=s("ass_link") / max(1, s("n_link")),
        f1=f,
        precision=s("tp") / max(1, s("tp") + s("fp")),
        recall=s("tp") / max(1, s("tp") + s("fn")),
        mixed=s("mixed") / max(1, s("events")),
        split=s("split") / max(1, s("objects")),
    )
