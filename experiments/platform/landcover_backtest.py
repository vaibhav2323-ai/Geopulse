"""Prediction of land-cover amounts (trees, crops, water, built-up ...) one to three years ahead, tested on past years in 48 places on six continents.

    landcover_backtest.py fetch DIR            yearly maps of every place at 40 m, stored as npz
    landcover_backtest.py built|tree-loss DIR OUT
    landcover_backtest.py amounts DIR OUT      rolling tests: methods are compared on 24 places, the chosen one is then measured once on the other 24

A method only counts when it beats "nothing changes". Cut-off years 2020 to 2024; no map after the cut-off is used."""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path

import numpy as np

import paths  # noqa: F401
from terramind.geo import bbox_to_polygon
from terramind.growth_prediction import read_years
from terramind.landcover_forecast import CHOSEN, CLASSES, METHODS, amounts, forecast, half_width, relative_error, step
from terramind.raster_analysis import make_grid

# (name, longitude, latitude). Places alternate between "choose the method" and "final test", so both hold every kind of landscape.
PLACES = [
    ("Pune east", 73.98, 18.55),
    ("Bengaluru north", 77.62, 13.15),
    ("Jammu", 74.86, 32.73),
    ("Lucknow south", 80.98, 26.76),
    ("Dhaka east", 90.50, 23.80),
    ("Karachi north", 67.15, 25.02),
    ("Hanoi west", 105.65, 21.00),
    ("Phnom Penh", 104.85, 11.50),
    ("Nusantara", 116.70, -0.97),
    ("Riau", 101.80, 0.50),
    ("Chengdu south", 104.05, 30.42),
    ("Wuhan east", 114.55, 30.50),
    ("Dubai south", 55.20, 24.95),
    ("Riyadh north", 46.62, 24.88),
    ("Cairo east", 31.75, 30.02),
    ("Toshka", 31.60, 22.70),
    ("Istanbul north", 28.75, 41.26),
    ("Antalya", 30.80, 36.95),
    ("Nairobi south", 36.95, -1.40),
    ("Kampala", 32.58, 0.38),
    ("Lagos east", 3.65, 6.46),
    ("Abuja", 7.40, 9.00),
    ("Gauteng north", 28.20, -25.65),
    ("Western Cape", 19.05, -33.90),
    ("Rondonia", -63.10, -9.60),
    ("Para", -51.60, -3.80),
    ("Mato Grosso", -55.00, -12.00),
    ("Chaco", -61.00, -23.50),
    ("Santiago north", -70.70, -33.25),
    ("Lima south", -76.85, -12.30),
    ("Bogota west", -74.20, 4.72),
    ("Mexico Tulum", -87.50, 20.20),
    ("Phoenix east", -111.55, 33.30),
    ("Austin east", -97.60, 30.25),
    ("Lake Mead", -114.40, 36.20),
    ("Central Valley", -119.80, 36.60),
    ("Paradise CA", -121.60, 39.75),
    ("Alberta", -113.50, 53.45),
    ("Madrid north", -3.65, 40.56),
    ("Extremadura", -5.90, 39.00),
    ("Berlin east", 13.80, 52.40),
    ("Lusatia mine", 14.50, 51.50),
    ("Warsaw", 21.00, 52.10),
    ("Lapland", 24.00, 67.00),
    ("Sydney west", 150.75, -33.80),
    ("Black Summer NSW", 150.00, -35.50),
    ("Perth north", 115.80, -31.65),
    ("Murray basin", 142.50, -34.80),
]
# What was chosen on the first 24 places and then tested. The trend for water lost the test, so the product shows "no change" for water.
TESTED = CHOSEN | {"water": "smooth trend"}
CUTS, AHEAD = range(2020, 2025), (1, 2, 3)


def tree_loss(folder, out):
    """Where will trees disappear within two years? The learned map against two simple rules, each marking as many cells as were really lost."""
    from scipy.ndimage import uniform_filter
    from sklearn.ensemble import HistGradientBoostingClassifier

    rows = []
    for n in [p[0] for p in PLACES]:
        z = np.load(Path(folder) / f"{n.replace(' ', '_')}.npz")
        T = {y: m == 2 for y, m in zip(z["years"].tolist(), z["maps"])}
        M = dict(zip(z["years"].tolist(), z["maps"]))
        near = lambda x, k: uniform_filter(x.astype(np.float32), k)

        def feats(y):
            lost = T[y - 1] & ~T[y] | T[y - 2] & ~T[y]
            return np.stack(
                [
                    near(T[y], 3),
                    near(T[y], 9),
                    near(T[y], 31),
                    near(lost, 5),
                    near(lost, 15),
                    near(lost, 51),
                    near(M[y] == 7, 9),
                    near(M[y] == 5, 9),
                    near(M[y] == 11, 9),
                    near(M[y] == 7, 51),
                    near(M[y] == 5, 51),
                ],
                -1,
            )

        for cut in (2021, 2022, 2023):
            old = cut - 2  # learn on cut-2 to cut, predict cut to cut+2
            a, b = T[old] & T[old - 1], T[cut] & T[cut - 1]
            y, truth = ~T[cut] & a, ~T[cut + 2] & b
            k = int(truth.sum())
            if a.sum() < 3000 or y.sum() < 50 or k < 50 or old - 2 < 2017:
                continue
            clf = HistGradientBoostingClassifier(
                max_iter=120, learning_rate=0.08, min_samples_leaf=80, random_state=0
            ).fit(feats(old)[a], y[a])
            f = feats(cut)[b]
            hit = lambda s: float(truth[b][np.argsort(-s, kind="stable")[:k]].mean())
            rows.append(
                {
                    "place": n,
                    "cut": cut,
                    "lost_share": k / int(b.sum()),
                    "learned": hit(clf.predict_proba(f)[:, 1]),
                    "forest edge": hit(-f[:, 1]),
                    "next to recent loss": hit(f[:, 4]),
                }
            )
    mean = {
        m: round(float(np.mean([r[m] for r in rows])), 3)
        for m in ("learned", "forest edge", "next to recent loss", "lost_share")
    }
    print(
        len(rows),
        "tests",
        mean,
        "learned best in",
        sum(r["learned"] > max(r["forest edge"], r["next to recent loss"]) for r in rows),
    )
    json.dump({"mean": mean, "rows": rows}, open(out, "w"), indent=1)


def built(folder, out):
    """The built-up prediction of the product, unchanged, on all 48 places. It was made on four other areas, so every place here is unseen."""
    from terramind.growth_prediction import forecast_area, stable_built

    rows = []
    for n in [p[0] for p in PLACES]:
        z = np.load(Path(folder) / f"{n.replace(' ', '_')}.npz")
        maps, total = dict(zip(z["years"].tolist(), z["maps"])), z["maps"][0].size
        for cut in CUTS:
            b = stable_built(maps, cut)
            f = forecast_area(sorted(b), [100 * float(b[y].sum()) / total for y in sorted(b)], 3)["forecast"]
            for h in AHEAD:
                if cut + h <= 2025 and b[cut].sum() > 0.005 * total:
                    true, now = (
                        100 * float(stable_built(maps, cut + h)[cut + h].sum()) / total,
                        100 * float(b[cut].sum()) / total,
                    )
                    rows.append(
                        {
                            "place": n,
                            "cut": cut,
                            "h": h,
                            "error": abs(f[h - 1]["value"] - true),
                            "no_change": abs(now - true),
                            "held": f[h - 1]["low"] <= true <= f[h - 1]["high"],
                        }
                    )
    d = {
        h or "all": {
            "n": len(r),
            "error_pct_of_land": round(float(np.mean([x["error"] for x in r])), 3),
            "no_change": round(float(np.mean([x["no_change"] for x in r])), 3),
            "range_held": round(float(np.mean([x["held"] for x in r])), 3),
        }
        for h in (*AHEAD, 0)
        if (r := [x for x in rows if h in (0, x["h"])])
    }
    places = sorted({x["place"] for x in rows})
    d["places"], d["better_in"] = (
        len(places),
        sum(
            np.mean([x["error"] for x in rows if x["place"] == p])
            < np.mean([x["no_change"] for x in rows if x["place"] == p])
            for p in places
        ),
    )
    print(d)
    json.dump({"summary": d, "rows": rows}, open(out, "w"), indent=1, default=str)


def fetch(folder):
    Path(folder).mkdir(parents=True, exist_ok=True)
    for name, lon, lat in PLACES:
        out = Path(folder) / f"{name.replace(' ', '_')}.npz"
        if out.exists():
            continue
        t = time.time()
        g = bbox_to_polygon(
            lon - 0.06 / np.cos(np.radians(lat)), lat - 0.06, lon + 0.06 / np.cos(np.radians(lat)), lat + 0.06
        )
        grid = make_grid(g, 40.0, max_dimension=2000)
        try:
            m = read_years(grid, g, list(range(2017, 2026)))
        except Exception as exc:
            print(name, "FAILED", exc, flush=True)
            continue
        np.savez_compressed(
            out, years=np.array(sorted(m)), maps=np.stack([m[y] for y in sorted(m)]), ha=grid.pixel_area_m2 / 1e4
        )
        print(name, m[2025].shape, f"{time.time() - t:.0f} s", flush=True)


def run(folder, names):
    """One row per place, class, cut-off, horizon and method."""
    rows = []
    for n in names:
        p = Path(folder) / f"{n.replace(' ', '_')}.npz"
        if not p.exists():
            continue
        z = np.load(p)
        maps, ha = dict(zip(z["years"].tolist(), z["maps"])), float(z["ha"])
        total = maps[2025].size * ha
        for cut in CUTS:
            past = amounts({y: m for y, m in maps.items() if y <= cut}, ha)
            for h in AHEAD:
                if cut + h > 2025:
                    continue
                truth = amounts({y: m for y, m in maps.items() if y <= cut + h}, ha)
                for c in CLASSES:
                    if max(past[c].values()) < 0.005 * total:  # hardly present here
                        continue
                    for m in METHODS:
                        f = forecast(past[c], h, m, total)
                        rows.append(
                            {
                                "place": n,
                                "cls": c,
                                "cut": cut,
                                "h": h,
                                "method": m,
                                "now": f["now"],
                                "pred": f["value"],
                                "true": truth[c][cut + h],
                                "total": total,
                                "scale": f["scale"],
                            }
                        )
    return rows


def widths(rows):
    """80 % of the past errors were smaller than width x usual step."""
    return {
        c: round(
            float(
                np.quantile(
                    [
                        abs(r["pred"] - r["true"]) / step(r["scale"], r["h"], r["total"])
                        for r in rows
                        if r["cls"] == c and r["method"] == TESTED[c]
                    ],
                    0.8,
                )
            ),
            2,
        )
        for c in CLASSES
    }


def held(rows, width):
    ok = {
        c: [
            abs(r["pred"] - r["true"]) <= half_width(c, r["scale"], r["h"], r["total"], width)
            for r in rows
            if r["cls"] == c and r["method"] == TESTED[c]
        ]
        for c in CLASSES
    }
    return {c: round(float(np.mean(v)), 3) for c, v in ok.items() if v} | {
        "all": round(float(np.mean(sum(ok.values(), []))), 3)
    }


def chosen(rows):
    """The chosen method of each class against "nothing changes", with the number of places where it was closer."""
    out = {}
    for c in CLASSES:
        a, b = ([r for r in rows if r["cls"] == c and r["method"] == m] for m in (TESTED[c], "no change"))
        places = sorted({r["place"] for r in a})
        better = sum(
            relative_error([r for r in a if r["place"] == p]) < relative_error([r for r in b if r["place"] == p])
            for p in places
        )
        out[c] = {
            "method": TESTED[c],
            "error_pct_of_land": round(relative_error(a), 3),
            "no_change": round(relative_error(b), 3),
            "places": len(places),
            "better_in": better if TESTED[c] != "no change" else None,
        }
    return out


def table(rows, methods=METHODS):
    out = {}
    for c in [*CLASSES, "all"]:
        for h in (*AHEAD, 0):
            r = [x for x in rows if (c == "all" or x["cls"] == c) and (h == 0 or x["h"] == h)]
            base = relative_error([x for x in r if x["method"] == "no change"])
            out[f"{c}|{h or 'all'}"] = {"n": len(r) // len(METHODS), "no change": base} | {
                m: relative_error([x for x in r if x["method"] == m]) for m in methods if m != "no change"
            }
    return out


if __name__ == "__main__":
    if sys.argv[1] == "fetch":
        fetch(sys.argv[2])
    elif sys.argv[1] == "built":
        built(*sys.argv[2:4])
    elif sys.argv[1] == "tree-loss":
        tree_loss(*sys.argv[2:4])
    else:
        names = [p[0] for p in PLACES]
        dev, test = run(sys.argv[2], names[0::2]), run(sys.argv[2], names[1::2])
        d = {"choose": table(dev), "rows_choose": dev, "width": widths(dev)}
        print("width", d["width"], "held", held(dev, d["width"]))
        for k, v in d["choose"].items():
            print(k, v["n"], {m: round(x, 3) for m, x in v.items() if m != "n"})
        if len(sys.argv) > 4:  # the final test is only opened on purpose
            d |= {"test": table(test), "rows_test": test}
            print("FINAL TEST")
            for k, v in d["test"].items():
                print(k, v["n"], {m: round(x, 3) for m, x in v.items() if m != "n"})
            d |= {"chosen_test": chosen(test), "held_test": held(test, d["width"])}
            print(json.dumps(d["chosen_test"], indent=1), d["held_test"])
        json.dump(d, open(sys.argv[3], "w"))
