import numpy as np
from shapely.geometry import box
from linking import candidate_pairs, group, truth_matrix, score, rates, FEATURES, REACH_M


def det(x, step, objects, w=20):
    v = np.full(5, 0.2)
    return dict(
        utm=box(x, 0, x + w, 20),
        step=step,
        objects=objects,
        before_mean=v,
        after_mean=v + 0.1,
        mean_delta=0.5,
        after={"date": f"2019-0{step + 2}-01"},
        before={"date": f"2019-0{step + 1}-01"},
    )


D = [det(0, 0, [1]), det(5, 1, [1]), det(100, 1, [2]), det(105, 2, [2]), det(2000, 2, [3])]
STEP = np.array([d["step"] for d in D])


def test_pairs_are_cross_date_in_reach_and_ordered():
    p, X = candidate_pairs(D)
    assert X.shape == (len(p), len(FEATURES)) and np.isfinite(X).all()
    assert all(STEP[a] < STEP[b] for a, b in p) and all(D[a]["utm"].distance(D[b]["utm"]) <= REACH_M for a, b in p)
    assert {tuple(q) for q in p.tolist()} == {(0, 1), (0, 2), (0, 3), (1, 3), (2, 3)}


def test_all_groupings_recover_two_clear_sites():
    p, X = candidate_pairs(D)
    s = -X[:, 0]
    for m in ("connected", "greedy"):
        assert group(5, STEP, p, s, -10, m).tolist() == [0, 0, 2, 2, 4]
    assert group(5, STEP, p, (X[:, 0] < 10).astype(float), 0.5, "average").tolist() == [0, 0, 2, 2, 4]


def test_average_does_not_chain():
    C = [det(0, 0, [1]), det(30, 1, [1]), det(60, 2, [2])]
    p, _ = candidate_pairs(C)
    st = np.arange(3)
    s = np.array([0.9 if tuple(q) in {(0, 1), (1, 2)} else 0.0 for q in p.tolist()])
    assert len(set(group(3, st, p, s, 0.5, "connected"))) == 1 and len(set(group(3, st, p, s, 0.5, "average"))) == 2


def test_scores_perfect_never_and_all():
    t = truth_matrix(D)
    good = rates([score(D, np.array([0, 0, 2, 2, 4]), t)])
    never = rates([score(D, np.arange(5), t)])
    one = rates([score(D, np.zeros(5, int), t)])
    assert good["assa"] == 1 and good["f1"] == 1 and good["split"] == 0 and good["mixed"] == 0
    assert never["split"] == 1 and never["f1"] == 0 and np.isclose(never["assa"], (4 * 0.5 + 1) / 5)
    assert one["mixed"] == 1 and one["recall"] == 1 and one["assa"] < good["assa"]


def test_average_matches_brute_force():
    rng = np.random.default_rng(0)
    for _ in range(30):
        n = 12
        st = rng.integers(0, 4, n)
        p = np.array([(i, j) for i in range(n) for j in range(n) if st[i] < st[j] and rng.random() < 0.7]).reshape(
            -1, 2
        )
        s = rng.random(len(p))
        C = [[i] for i in range(n)]
        W = {tuple(q): v for q, v in zip(p.tolist(), s)}

        def mean(a, b):
            v = [W.get((i, j), W.get((j, i), 0)) for i in a for j in b if st[i] != st[j]]
            return np.mean(v) if v else -1

        while True:
            best = max(((mean(a, b), x, y) for x, a in enumerate(C) for y, b in enumerate(C) if x < y), default=(-1,))
            if best[0] < 0.5:
                break
            C[best[1]] += C.pop(best[2])
        got = group(n, st, p, s, 0.5, "average")
        assert {frozenset(c) for c in C} == {frozenset(np.flatnonzero(got == k)) for k in set(got)}


def test_patches_on_no_object_count_against_a_site():
    E = [det(0, 0, [1]), det(5, 1, [1]), det(30, 2, [])]
    t = truth_matrix(E)
    clean = score(E, np.array([0, 0, 2]), t)
    dirty = score(E, np.zeros(3, int), t)
    assert (
        clean["ass"] == 2
        and np.isclose(dirty["ass"], 2 * 2 / 3)
        and dirty["fp"] == 2
        and dirty["mixed"] == 1
        and clean["mixed"] == 0
    )
    assert score(E, np.zeros(3, int), t, count_off=False)["ass"] == 2
    E[2]["unclear"] = True
    assert score(E, np.zeros(3, int), truth_matrix(E))["fp"] == 0
