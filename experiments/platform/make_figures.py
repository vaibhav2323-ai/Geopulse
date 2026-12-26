"""Figures from the saved result files only: no number is typed in here.   usage: make_figures.py <runs folder> <out folder>"""

import csv, json, sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from matplotlib.colors import LinearSegmentedColormap, ListedColormap

R, OUT = Path(sys.argv[1]), Path(sys.argv[2])
OUT.mkdir(parents=True, exist_ok=True)
BLUE, ORANGE, AQUA, GREY, INK, INK2, GRID = "#257de0", "#f47230", "#00b894", "#b9b9b9", "#191919", "#666666", "#e6e6e6"
plt.rcParams.update(
    {
        "font.family": ["Inter", "DejaVu Sans"],
        "font.size": 9,
        "text.color": INK,
        "axes.labelcolor": INK2,
        "xtick.color": INK2,
        "ytick.color": INK2,
        "axes.edgecolor": GRID,
        "axes.spines.top": False,
        "axes.spines.right": False,
        "axes.grid": True,
        "grid.color": GRID,
        "grid.linewidth": 0.7,
        "axes.axisbelow": True,
        "axes.titlesize": 10,
        "axes.titleweight": "semibold",
        "axes.titlelocation": "left",
        "legend.frameon": False,
        "xtick.major.size": 0,
        "ytick.major.size": 0,
    }
)
load = lambda p: json.load(open(R / p))


def save(f, name):
    f.savefig(OUT / f"{name}.png", dpi=200, bbox_inches="tight", facecolor="white")
    f.savefig(OUT / f"{name}.pdf", bbox_inches="tight")
    plt.close(f)
    print(name)


def bars_h(ax, names, vals, colors, lo=None, hi=None, fmt="{:.3f}"):
    y = np.arange(len(names))[::-1]
    ax.barh(y, vals, height=0.58, color=colors)
    if lo is not None:
        ax.hlines(y, lo, hi, color=INK, lw=1)
    for yy, v, h in zip(y, vals, hi if hi is not None else vals):
        ax.annotate(fmt.format(v), (max(v, h), yy), xytext=(4, 0), textcoords="offset points", va="center", color=INK)
    ax.set_yticks(y, names, color=INK)
    ax.grid(axis="y", visible=False)
    ax.spines["left"].set_visible(False)


def detection():
    d = load("expA/exp_a.json")
    rows = {r["method"]: r for r in d["tables"]["optical"]["rows"]}
    rad = {r["method"]: r for r in d["tables"]["radar_subset"]["rows"]}
    order = [
        ("existing_ndvi", "NDVI loss, 0.20 (v0.6.0)"),
        ("existing_ndbi", "NDBI gain, 0.20 (v0.6.0)"),
        ("existing_either", "Either index, 0.20 (v0.6.0)"),
        ("tuned_ndvi", "NDVI loss, tuned threshold"),
        ("tuned_ndbi", "NDBI gain, tuned threshold"),
        ("pixel_ml", "Gradient boosting per pixel"),
        ("cnn", "Neural network (GeoPulse 1.0)"),
    ]
    f, ax = plt.subplots(figsize=(6.6, 3))
    r = [rows[k] for k, _ in order]
    bars_h(
        ax,
        [n for _, n in order],
        [x["f1"] for x in r],
        [GREY] * 6 + [BLUE],
        [x["f1_low"] for x in r],
        [x["f1_high"] for x in r],
    )
    ax.set_xlim(0, 0.45)
    ax.set_xlabel("F1 for new buildings on 15 test areas (black line: 95 % interval over areas)")
    save(f, "fig_detection_f1")
    cm = LinearSegmentedColormap.from_list("b", ["#f3f8fe", BLUE])
    f, axs = plt.subplots(1, 2, figsize=(7, 3))
    f.subplots_adjust(wspace=0.35)
    for ax, k, t in zip(
        axs, ("existing_either", "cnn"), ("Existing index method (v0.6.0)", "Neural network (GeoPulse 1.0)")
    ):
        x = rows[k]
        M = np.array([[x["tp"], x["fn"]], [x["fp"], x["tn"]]], float)
        P = M / M.sum(1, keepdims=True)
        ax.imshow(P, cmap=cm, vmin=0, vmax=1)
        ax.grid(False)
        ax.set_xticks([0, 1], ["Flagged", "Not flagged"], color=INK)
        ax.set_yticks([0, 1], ["New building", "No new building"] if k == "existing_either" else ["", ""], color=INK)
        ax.set_title(t)
        ax.set_ylabel("Label drawn by people" if k == "existing_either" else "")
        for i in range(2):
            for j in range(2):
                ax.text(
                    j,
                    i,
                    f"{100 * P[i, j]:.1f} %\n{M[i, j]:,.0f} px",
                    ha="center",
                    va="center",
                    color="white" if P[i, j] > 0.6 else INK,
                )
        for s in ax.spines.values():
            s.set_visible(False)
    save(f, "fig_detection_confusion")
    A = list(csv.DictReader(open(R / "expA/exp_a_per_area.csv")))
    k0 = A[0].keys()
    area = "area" if "area" in k0 else "aoi"
    A = [a for a in A if a.get("table", "optical") == "optical"]
    per = {}
    for a in A:
        if a["method"] in ("existing_either", "cnn"):
            per.setdefault(a[area], {})[a["method"]] = float(a["f1"] or 0)
    it = sorted(per.items(), key=lambda x: x[1]["cnn"])
    y = np.arange(len(it))
    f, ax = plt.subplots(figsize=(6.6, 4))
    ax.hlines(y, [v["existing_either"] for _, v in it], [v["cnn"] for _, v in it], color=GRID, lw=2)
    ax.plot(
        [v["existing_either"] for _, v in it],
        y,
        "o",
        ms=8,
        color=ORANGE,
        mec="white",
        mew=1.5,
        label="Existing index method",
    )
    ax.plot([v["cnn"] for _, v in it], y, "o", ms=8, color=BLUE, mec="white", mew=1.5, label="Neural network")
    ax.set_yticks(y, ["_".join(n.split("_")[:2]) for n, _ in it], color=INK)
    ax.set_xlabel("F1 per test area")
    ax.set_xlim(left=-0.005)
    ax.legend(loc="lower right")
    save(f, "fig_detection_per_area")
    z = np.load(R / "expA/exp_a_maps.npz", allow_pickle=True)
    names = [str(n) for n in z["names"]]
    f, axs = plt.subplots(2, len(names), figsize=(7.2, 5.2))
    thr = rows["cnn"]["threshold"]
    f.subplots_adjust(wspace=0.05, hspace=0.05)
    # correct, wrong, missed: a map uses at most three hues, on grey
    C = ListedColormap(["#f1f1f1", BLUE, ORANGE, INK, "#ffffff"])
    for j, n in enumerate(names):
        t, v = z[f"{n}_y"], z[f"{n}_v"]
        old = (z[f"{n}_ndvi_loss"] >= 0.2) | (z[f"{n}_ndbi_gain"] >= 0.2)
        new = z[f"{n}_cnn"] >= thr
        for i, p in enumerate((old, new)):
            m = np.zeros(t.shape, int)
            m[p & t] = 1
            m[p & ~t] = 2
            m[~p & t] = 3
            m[~v] = 4
            ax = axs[i, j]
            ax.imshow(m, cmap=C, vmin=0, vmax=4, interpolation="nearest")
            ax.set_xticks([])
            ax.set_yticks([])
            ax.grid(False)
            if i == 0:
                ax.set_title(n.split("_")[0])
            if j == 0:
                ax.set_ylabel(("Existing index method", "Neural network")[i], color=INK)
            for s in ax.spines.values():
                s.set_visible(False)
    f.legend(
        handles=[plt.Rectangle((0, 0), 1, 1, color=c) for c in (BLUE, ORANGE, INK)],
        labels=["Labelled and flagged", "Flagged, not labelled", "Labelled, missed"],
        loc="lower center",
        ncol=3,
        bbox_to_anchor=(0.5, 0.02),
    )
    save(f, "fig_detection_maps")
    order = [
        ("radar_fixed", "Radar change, 3 dB"),
        ("radar_tuned", "Radar change, tuned"),
        ("cnn", "Neural network"),
        ("cnn_radar", "Network and radar together"),
    ]
    f, ax = plt.subplots(figsize=(6.6, 1.9))
    r = [rad[k] for k, _ in order]
    bars_h(
        ax,
        [n for _, n in order],
        [x["f1"] for x in r],
        [GREY, GREY, BLUE, BLUE],
        [x["f1_low"] for x in r],
        [x["f1_high"] for x in r],
    )
    ax.set_xlabel("F1 for new buildings on the 12 test areas with radar images (black line: 95 % interval)")
    ax.set_xlim(0, 0.45)
    save(f, "fig_detection_radar")


def linking():
    d = load("link_test.json")
    keys = [
        ("nearest_100m", "Nearest event within 100 m"),
        ("iou_last", "Overlap with last outline"),
        ("v0.6 rules", "Rules of v0.6.0"),
        ("v1.0 confidence", "Link confidence (GeoPulse 1.0)"),
    ]
    f, axs = plt.subplots(1, 3, figsize=(8.6, 2.2), sharey=True)
    T = [d[k]["total"] for k, _ in keys]
    col = [GREY, GREY, ORANGE, BLUE]
    bars_h(
        axs[0],
        [n for _, n in keys],
        [t["f1"] for t in T],
        col,
        [d[k]["f1_95"][0] for k, _ in keys],
        [d[k]["f1_95"][1] for k, _ in keys],
        "{:.2f}",
    )
    axs[0].set_title("F1 of links (higher is better)")
    bars_h(axs[1], [n for _, n in keys], [t["merge_rate"] for t in T], col, fmt="{:.2f}")
    axs[1].set_title("Events that mix buildings")
    bars_h(axs[2], [n for _, n in keys], [t["split_rate"] for t in T], col, fmt="{:.2f}")
    axs[2].set_title("Buildings split over events")
    for a in axs:
        a.set_xlim(0, 1)
    f.subplots_adjust(wspace=0.12)
    save(f, "fig_linking")


def event_forecast():
    d = load("expC/exp_c_event_forecast.json")
    H = sorted(d["by_horizon"], key=int)
    f, ax = plt.subplots(figsize=(6, 2.8))
    w = 0.26
    for i, (k, n, c) in enumerate(
        (
            ("persistence", "Nothing changes", GREY),
            ("seasonal_naive", "Same season last year", ORANGE),
            ("forecast", "GeoPulse forecast", BLUE),
        )
    ):
        v = [d["by_horizon"][h][k]["mae"] for h in H]
        x = np.arange(len(H)) + (i - 1) * w
        ax.bar(x, v, w - 0.03, color=c, label=n)
        for a, b in zip(x, v):
            ax.text(a, b + 0.002, f"{b:.3f}", ha="center", fontsize=8)
    ax.set_xticks(range(len(H)), [f"{h} days ahead" for h in H], color=INK)
    ax.grid(axis="x", visible=False)
    ax.set_ylabel("Mean error of NDVI")
    ax.set_ylim(0, 0.2)
    ax.legend(ncol=3, loc="upper center", bbox_to_anchor=(0.5, 1.16))
    save(f, "fig_event_forecast_error")


def growth():
    g = load("growth.json")
    T = {"akurdi": "Akurdi", "navi_mumbai": "Navi Mumbai", "thane_creek": "Thane Creek", "manhattan": "Manhattan"}
    f, axs = plt.subplots(2, 2, figsize=(7.4, 5))
    f.subplots_adjust(hspace=0.4, wspace=0.28)
    for ax, (k, t) in zip(axs.flat, T.items()):
        s = {int(a): b for a, b in g[k]["series"].items()}
        R3 = sorted([r for r in g[k]["rows"] if r["horizon"] == 3], key=lambda r: r["test_year"])
        ax.plot(list(s), list(s.values()), color=INK, lw=2, label="Observed on the yearly map")
        x = [r["test_year"] for r in R3]
        base = [
            s[r["test_year"]] - r["observed_ha"] for r in R3
        ]  # the maps were smoothed with years up to the cutoff only: shown on the scale of the full series
        ax.errorbar(
            x,
            [r["predicted_ha"] + b for r, b in zip(R3, base)],
            yerr=[[r["predicted_ha"] - r["low"] for r in R3], [r["high"] - r["predicted_ha"] for r in R3]],
            fmt="o",
            ms=7,
            color=BLUE,
            mec="white",
            mew=1.2,
            lw=1.4,
            label="Predicted 3 years earlier, 80 % range",
        )
        ax.set_title(t)
        ax.set_ylabel("Built-up land, ha")
        ax.margins(y=0.15)
    h, l = axs[0, 0].get_legend_handles_labels()
    f.legend(h, l, loc="lower center", ncol=2, bbox_to_anchor=(0.5, -0.02))
    save(f, "fig_growth_backtest")
    f, axs = plt.subplots(1, 4, figsize=(8.6, 2.5))
    f.subplots_adjust(wspace=0.4)
    for ax, (k, t) in zip(axs, T.items()):
        for i, (m, c, n) in enumerate((("err_persistence", GREY, "No change"), ("err_model", BLUE, "GeoPulse"))):
            v = [np.mean([r[m] for r in g[k]["rows"] if r["horizon"] == h]) for h in (1, 2, 3)]
            ax.bar(np.arange(3) + (i - 0.5) * 0.36, v, 0.33, color=c, label=n)
        ax.set_xticks(range(3), ["1 y", "2 y", "3 y"], color=INK)
        ax.set_title(t)
        ax.grid(axis="x", visible=False)
    axs[0].set_ylabel("Mean area error, ha")
    h, l = axs[0].get_legend_handles_labels()
    f.legend(h, l, loc="lower center", ncol=2, bbox_to_anchor=(0.5, -0.14))
    save(f, "fig_growth_error")


def search():
    q = load("rag/retrieval.json")["summary"]
    kinds = ["place, period and signal", "one event", "method"]
    modes = [
        ("keyword only", "Words only", GREY),
        ("vectors only", "Meaning only", ORANGE),
        ("GeoPulse 1.0 (both, with place and date filter)", "GeoPulse (both, with place and date filter)", BLUE),
    ]
    f, ax = plt.subplots(figsize=(6.4, 2.7))
    w = 0.26
    for i, (m, n, c) in enumerate(modes):
        v = [q[f"{m} | {k}"]["recall_at_10"] for k in kinds]
        x = np.arange(3) + (i - 1) * w
        ax.bar(x, v, w - 0.03, color=c, label=n)
        for a, b in zip(x, v):
            ax.text(a, b + 0.015, f"{b:.2f}", ha="center", fontsize=8)
    ax.set_xticks(
        range(3),
        [
            f"{t}\n({q[f'keyword only | {k}']['n']} questions)"
            for k, t in zip(kinds, ("Place, year and signal", "One event", "Method"))
        ],
        color=INK,
    )
    ax.grid(axis="x", visible=False)
    ax.set_ylim(0, 1.12)
    ax.set_ylabel("Recall at 10")
    ax.legend(ncol=3, loc="upper center", bbox_to_anchor=(0.5, 1.18))
    save(f, "fig_search")


def regions():
    d = load("expD/regions.json")
    N = list(d)
    S = [("ndvi", "Index", ORANGE), ("cnn", "Neural network", BLUE), ("sar", "Radar", AQUA)]
    f, axs = plt.subplots(1, 2, figsize=(8.4, 2.5), gridspec_kw={"wspace": 0.55})
    y = np.arange(4)[::-1]
    left = np.zeros(4)
    for k, n, c in S:
        v = np.array([d[r]["patches"].get(k, 0) for r in N])
        axs[0].barh(y, v, 0.55, left=left, color=c, label=n, edgecolor="white", lw=1.5)
        left += v
    axs[0].set_yticks(y, N, color=INK)
    axs[0].set_title("Change patches 2018 to 2026, by detector")
    axs[0].legend(ncol=3, loc="upper center", bbox_to_anchor=(0.45, -0.12))
    axs[0].grid(axis="y", visible=False)
    bars_h(axs[1], N, [d[r]["events_with_several_dates"] for r in N], [BLUE] * 4, fmt="{:.0f}")
    axs[1].set_title("Events seen on several dates")
    axs[1].set_xlim(0, 150)
    save(f, "fig_regions")


if __name__ == "__main__":
    for fn in sys.argv[3:] or ("detection", "linking", "event_forecast", "growth", "search", "regions"):
        globals()[fn]()
