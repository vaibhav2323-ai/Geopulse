"""Figures of the thesis, drawn from the result files. usage: make_figures.py REPO OUT_DIR (run from the folder that holds data/ and res/)"""

import sys, json, pickle
import numpy as np, matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch
from concurrent.futures import ProcessPoolExecutor
import run_linking as L

BLUE, ORANGE, AQUA, INK, SOFT, GRID = "#257de0", "#f47230", "#00b894", "#191919", "#666666", "#e4e4e4"
plt.rcParams.update(
    {
        "font.family": "Liberation Sans",
        "font.size": 8.5,
        "axes.edgecolor": SOFT,
        "axes.labelcolor": INK,
        "xtick.color": SOFT,
        "ytick.color": SOFT,
        "axes.spines.top": False,
        "axes.spines.right": False,
        "axes.grid": True,
        "grid.color": GRID,
        "grid.linewidth": 0.6,
        "axes.axisbelow": True,
        "axes.titlesize": 9,
        "axes.titlelocation": "left",
        "axes.titleweight": "bold",
        "legend.frameon": False,
        "savefig.dpi": 250,
    }
)
J = lambda f: json.load(open(f"res/{f}.json"))
OUT = sys.argv[2]
MODEL = "trees, all, even, constrained"


def save(f, n):
    f.savefig(f"{OUT}/{n}.png", bbox_inches="tight", facecolor="white")
    plt.close(f)


def flow():
    f, ax = plt.subplots(figsize=(6.5, 1.55))
    ax.axis("off")
    ax.set_xlim(0, 100)
    ax.set_ylim(0, 27)
    ax.grid(False)
    for i, (t, s) in enumerate(
        (
            ("Images", "Sentinel-2, one\nclear scene per\nperiod"),
            ("Changes", "network compares\nneighbouring dates,\nreturns patches"),
            ("Pairs", "patches up to 250 m\napart, described by\n20 values"),
            ("Probability", "same site or not?\nfitted on labelled\nplaces"),
            ("Sites", "grouping turns pair\nscores into places\nwith a history"),
        )
    ):
        x = i * 20.4
        hot = i in (3, 4)
        ax.add_patch(
            FancyBboxPatch(
                (x + 0.5, 4),
                16.4,
                20,
                boxstyle="round,pad=0,rounding_size=1.2",
                fc="#eaf2fc" if hot else "#f6f6f6",
                ec=BLUE if hot else "#bdbdbd",
                lw=1,
            )
        )
        ax.text(x + 8.7, 20, t, ha="center", va="center", weight="bold", color=INK)
        ax.text(x + 8.7, 11.5, s, ha="center", va="center", fontsize=6.1, color=SOFT)
        if i < 4:
            ax.annotate("", (x + 20.6, 14), (x + 17.2, 14), arrowprops=dict(arrowstyle="-|>", color=SOFT, lw=1))
    save(f, "flow")


def definition():
    X = J("extra")
    names = list(X["sn7"]["by_distance"])
    f, ax = plt.subplots(1, 2, figsize=(6.5, 2.7))
    for k, c, n in (
        ("sn7", BLUE, "Buildings (SpaceNet 7)"),
        ("smart", ORANGE, "Sites (SMART, 25 regions)"),
        ("final", AQUA, "Sites (final test, 20 windows)"),
    ):
        ax[0].plot(
            [X[k]["area_mean_by_distance"][m][0] * 100 for m in names],
            color=c,
            lw=2,
            marker="o",
            ms=5,
            mec="white",
            label=n,
        )
    ax[0].set_xticks(range(len(names)), ["touch", "0-20", "20-40", "40-80", "80-150", "150-250"], rotation=30)
    ax[0].set_xlabel("Distance between the two patches (m)")
    ax[0].set_ylabel("Pairs in the same place (%)")
    ax[0].set_ylim(0, 104)
    ax[0].set_title("a  What the labels call one place")
    S = pickle.load(open("data/sn7.pkl", "rb"))
    ar = J("round2_sn7")["areas"]
    with ProcessPoolExecutor(4) as ex:
        A = dict(ex.map(L.prepare, [(a, S[a]) for a in ar]))
        t = list(ex.map(L.trial, [(L.slim(r), -r["X"][:, L.FEATURES.index("gap_m")], -L.D_GRID) for r in A.values()]))
    G = J("v2_distance")["grid"]
    own = {f"{h}|{-d:g}": float(np.mean([x[h, d] for x in t])) for h, d in t[0]}
    json.dump(own, open("res/sn7_distance_grid.json", "w"))
    own, G = ({k.replace("|-0", "|0"): v for k, v in g.items()} for g in (own, G))
    for g, c in ((own, BLUE), (G, AQUA)):
        y = [max(g[f"{h}|{d:g}"] for h in L.GROUPING) for d in L.D_GRID]
        ax[1].plot(L.D_GRID, y, color=c, lw=2, marker="o", ms=4, mec="white")
        i = int(np.argmax(y))
        ax[1].annotate(
            f"best at {L.D_GRID[i]} m",
            (L.D_GRID[i], y[i]),
            xytext=(4 if i == 0 else 12, 7),
            textcoords="offset points",
            fontsize=7.5,
            color=INK,
            ha="left" if i == 0 else "center",
        )
    ax[1].set_ylim(0.4, 1.02)
    ax[1].set_xlabel("Distance limit of the rule (m)")
    ax[1].set_ylabel("AssA")
    ax[1].set_title("b  Accuracy of the distance rule")
    f.legend(*ax[0].get_legend_handles_labels(), loc="lower center", ncol=3, bbox_to_anchor=(0.5, -0.06), fontsize=8)
    f.tight_layout(rect=(0, 0.03, 1, 1))
    save(f, "definition")


def forest():
    f, ax = plt.subplots(1, 3, figsize=(6.5, 2.8), sharey=True)
    show = [
        ("never link", "Never link"),
        ("overlap with last outline", "Overlap rule"),
        ("version 0.6 rules", "GeoPulse 0.6 rules"),
        ("version 1.0 engine", "GeoPulse 1.0 score"),
        ("centroid distance", "Centre distance, tuned"),
        ("outline distance", "Outline distance, tuned"),
        ("trees, all", "Trees, first version"),
        (MODEL, "Trees, second version"),
    ]
    for a, k, t in zip(
        ax, ("round2_sn7", "round2_local", "v2_final"), ("a  Buildings", "b  Sites, 25 regions", "c  Sites, final test")
    ):
        R = J(k)
        for i, (m, n) in enumerate(show):
            c = BLUE if m.startswith("trees") else ORANGE if "distance" in m else SOFT
            lo, hi = R["ci"][m]["assa_area"]["ci"]
            v = R["total"][m]["assa_area"]
            a.plot([lo, hi], [i, i], color=c, lw=2)
            a.plot(v, i, "o", color=c, ms=6.5, mec="white")
            a.text(1.03, i, f"{v:.3f}", va="center", fontsize=7.5, color=INK, transform=a.get_yaxis_transform())
        a.set_title(t)
        a.set_xlim(0.7 if k == "round2_sn7" else 0.35, 1.0)
        a.set_xticks([0.7, 0.8, 0.9, 1] if k == "round2_sn7" else [0.4, 0.6, 0.8, 1])
        a.set_yticks(range(len(show)), [n for _, n in show])
        a.grid(axis="y", visible=False)
        a.set_xlabel("AssA")
        a.tick_params(axis="y", length=0, labelcolor=INK)
    f.tight_layout(w_pad=2.2)
    save(f, "forest")


def calib():
    f, ax = plt.subplots(1, 3, figsize=(6.5, 2.35), sharey=True)
    for a, k, t in zip(
        ax, ("link_sn7", "round2_local", "v2_final"), ("a  Buildings", "b  Sites, 25 regions", "c  Sites, final test")
    ):
        m = "trees, all" if k == "link_sn7" else MODEL
        T = J(k)["calibration"][m]
        a.plot([0, 1], [0, 1], color=SOFT, lw=1, ls=(0, (4, 3)))
        a.plot(
            [r["p"] for r in T["table"]], [r["y"] for r in T["table"]], color=BLUE, lw=2, marker="o", ms=5, mec="white"
        )
        a.set_title(t)
        a.text(0.04, 0.92, f"ECE {T['ece']:.3f}", transform=a.transAxes, color=INK, fontsize=8)
        a.set_xlabel("Stated probability")
        a.set_xlim(0, 1)
        a.set_ylim(0, 1.0)
        a.set_xticks([0, 0.5, 1])
    ax[0].set_ylabel("Share really in one place")
    f.tight_layout()
    save(f, "calibration")


def review():
    R = J("review")
    f, ax = plt.subplots(1, 2, figsize=(6.5, 2.7))
    for a, k, t in zip(ax, ("buildings", "final sites"), ("a  Buildings", "b  Sites, final test")):
        for who, c in (("learned", BLUE), ("distance", ORANGE)):
            for o, ls in (("uncertain", "-"), ("random", (0, (3, 2)))):
                d = R[k][f"{who}, {o}"]
                x = [float(b) * 100 for b in d]
                a.plot(
                    x,
                    list(d.values()),
                    color=c,
                    ls=ls,
                    lw=2,
                    marker="o" if o == "uncertain" else None,
                    ms=4.5,
                    mec="white",
                    label=("Learned link" if who == "learned" else "Tuned distance")
                    + (", unsure pairs first" if o == "uncertain" else ", random order"),
                )
        a.set_title(t)
        a.set_xlabel("Candidate pairs checked by a person (%)")
        a.set_ylabel("AssA after correction")
    f.legend(*ax[0].get_legend_handles_labels(), loc="lower center", ncol=2, bbox_to_anchor=(0.5, -0.12), fontsize=8)
    f.tight_layout(rect=(0, 0.03, 1, 1))
    save(f, "review")


def sizes():
    D = J("detection")
    f, a = plt.subplots(figsize=(4.6, 2.3))
    n = ["<50", "50-100", "100-200", "200-500", "500-1000", ">1000"]
    v = np.array(D["many|0.25"]["size_recall"]) * 100
    a.bar(range(6), v, 0.62, color=BLUE)
    a.grid(axis="x", visible=False)
    for i, x in enumerate(v):
        a.text(i, x + 1.5, f"{x:.0f}", ha="center", fontsize=8, color=INK)
    a.set_xticks(range(6), n)
    a.set_xlabel("Building size (m²)")
    a.set_ylabel("New buildings found (%)")
    a.set_ylim(0, 85)
    save(f, "sizes")


def example():
    """One dense suburb: first and last image, and the sites formed by the rule and by the model."""
    from areas import Area, index

    R = J("round2_sn7")
    sites = pickle.load(open("res/round2_sn7.pkl", "rb"))[0]
    S = pickle.load(open("data/sn7.pkl", "rb"))
    W = R["per_area"]
    a = max(
        R["areas"],
        key=lambda q: (
            (W[MODEL][q]["ass"] - W["outline distance"][q]["ass"]) / W[MODEL][q]["n"]
            if W[MODEL][q]["n_link"] >= 30
            else -9
        ),
    )
    D = S[a]["dets"]
    A = Area("data/sn7s2", a, index("data/sn7s2")[a])
    t = A.transform
    px = lambda g: [
        ((x - t[2]) / t[0], (y - t[5]) / t[4])
        for x, y in max(getattr(g, "geoms", [g]), key=lambda q: q.area).exterior.coords
    ]
    C = [np.array(px(d["utm"])) for d in D]
    n = 130
    lab = [i for i, d in enumerate(D) if d["objects"]]
    mid = np.array([c.mean(0) for c in C])
    bad = [
        i
        for i in lab
        if (np.asarray(sites["outline distance"][a]) == sites["outline distance"][a][i]).sum()
        != (np.asarray(sites[MODEL][a]) == sites[MODEL][a][i]).sum()
    ]
    x0, y0 = max(
        (
            (max(0, min(A.shape[1] - n, int(mid[i][0] - n / 2))), max(0, min(A.shape[0] - n, int(mid[i][1] - n / 2))))
            for i in bad
        ),
        key=lambda q: sum(q[0] < mid[i][0] < q[0] + n and q[1] < mid[i][1] < q[1] + n for i in bad),
    )
    f, ax = plt.subplots(1, 4, figsize=(6.5, 1.95))
    rgb = lambda k: np.clip(np.asarray(A.X[k][[2, 1, 0], y0 : y0 + n, x0 : x0 + n], float).transpose(1, 2, 0), 0, None)
    hi = np.percentile(rgb(-1), 98)
    cov = A.coverage(0, -1)[y0 : y0 + n, x0 : x0 + n]
    pal = ["#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#008a17", "#6a4ce2"]
    for q, k, title in ((ax[0], 0, f"a  {A.dates[0][:7]}"), (ax[1], -1, f"b  {A.dates[-1][:7]}")):
        q.imshow(np.clip(rgb(k) / hi, 0, 1))
        q.set_title(title)
    for q, m, title in ((ax[2], "outline distance", "c  Distance rule"), (ax[3], MODEL, "d  Learned link")):
        q.imshow(np.dstack([1 - 0.28 * cov] * 3), vmin=0, vmax=1)
        g = np.asarray(sites[m][a])
        ids, cnt = np.unique(g, return_counts=True)
        multi = [
            i
            for i in ids[cnt > 1]
            if any(((C[j] > (x0, y0)) & (C[j] < (x0 + n, y0 + n))).all() for j in np.flatnonzero(g == i))
        ]
        for i, c in enumerate(C):
            k = multi.index(g[i]) if g[i] in multi else None
            q.add_patch(
                plt.Polygon(
                    c - (x0 + 0.5, y0 + 0.5),
                    fc="none" if k is None else pal[k % 7],
                    ec=SOFT if k is None else pal[k % 7],
                    lw=0.6,
                    alpha=0.85,
                )
            )
        q.set_title(title)
        q.set_xlim(0, n)
        q.set_ylim(n, 0)
    for q in ax:
        q.set_xticks([])
        q.set_yticks([])
        q.grid(False)
    ax[0].plot([8, 58], [n - 8] * 2, color="white", lw=2.5)
    ax[0].text(33, n - 13, "500 m", color="white", ha="center", fontsize=7)
    print(
        "example",
        a,
        W[MODEL][a]["ass"] / W[MODEL][a]["n"],
        W["outline distance"][a]["ass"] / W["outline distance"][a]["n"],
    )
    f.tight_layout(w_pad=0.4)
    save(f, "example")


if __name__ == "__main__":
    for g in (flow, definition, forest, calib, review, sizes, example):
        g()
