"""How much land each cover class will hold in the coming years: trees, crops, water, built-up and so on.

The input are the yearly 10 m land-cover maps that the growth prediction uses. Several simple methods are kept here, because
`experiments/platform/landcover_backtest.py` compares all of them with "nothing changes" on past years; `CHOSEN` holds what won for each class."""
from __future__ import annotations

from typing import Any

import numpy as np

CLASSES = {"trees": 2, "crops": 5, "water": 1, "wetland": 4, "grass and shrub": 11, "bare ground": 8, "built-up": 7}
METHODS = ("no change", "trend", "half trend", "median step", "smooth trend")

# The method that was closest on past years in 24 places, per class. On 24 other places the trends for crops, bare ground and built-up
# land beat "nothing changes" again. The one for water did not, so water has no trend here. Trees, wetland and grass jump up and down between the yearly maps, and no trend beat "nothing changes" there.
CHOSEN = {"trees": "no change", "crops": "half trend", "water": "no change", "wetland": "no change", "grass and shrub": "no change", "bare ground": "half trend", "built-up": "half trend"}
# Half width of the 80 % range in usual yearly steps, measured on the same 24 places.
WIDTH: dict[str, float] = {"trees": 1.15, "crops": 0.95, "water": 0.75, "wetland": 1.05, "grass and shrub": 1.39, "bare ground": 0.5, "built-up": 0.94}


def amounts(maps: dict[int, np.ndarray], ha: float, inside: np.ndarray | None = None) -> dict[str, dict[int, float]]:
    """Hectares of each class per year. Cells hidden by cloud in one year keep the class of the year before."""
    out: dict[str, dict[int, float]] = {c: {} for c in CLASSES}
    prev = None
    for y in sorted(maps):
        m = maps[y]
        if prev is not None:
            m = np.where((m == 0) | (m == 10), prev, m)
        prev = m
        n = np.bincount(m[inside].ravel() if inside is not None else m.ravel(), minlength=12)
        for c, k in CLASSES.items():
            out[c][y] = float(n[k] * ha)
    return out


def forecast(series: dict[int, float], ahead: int, method: str, total: float) -> dict[str, Any]:
    """Value `ahead` years after the last map. `scale` is the usual size of a yearly step here and carries the uncertainty."""
    y = np.array([series[k] for k in sorted(series)])
    steps = np.diff(y)
    now = float(y[-1])
    damp = sum(0.9 ** i for i in range(ahead))
    if method == "no change":
        v = now
    elif method == "trend":
        v = now + steps.mean() * damp
    elif method == "half trend":
        v = now + 0.5 * steps.mean() * damp
    elif method == "median step":
        v = now + float(np.median(steps)) * damp
    else:      # Holt: level and slope adapt to the newest years, so that one odd map does not carry the whole forecast
        level, slope = y[0], 0.0
        for v_ in y[1:]:
            old = level
            level = 0.6 * v_ + 0.4 * (level + 0.9 * slope)
            slope = 0.3 * (level - old) + 0.7 * 0.9 * slope
        v = level + slope * damp
    return {"now": now, "value": float(np.clip(v, 0, total)), "scale": float(np.sqrt((steps ** 2).mean()))}


def half_width(cls: str, scale: float, ahead: int, total: float, width: dict[str, float] | None = None) -> float:
    return (width or WIDTH)[cls] * step(scale, ahead, total)


def step(scale: float, ahead: int, total: float) -> float:
    """The usual change after `ahead` years. 0.1 % of the land is added, because a class that never moved can still start to."""
    return (scale + 0.001 * total) * ahead ** 0.5


def relative_error(rows: list[dict]) -> float:
    """Mean of the absolute errors, each in percent of the land of its place, so that no place outweighs the others."""
    return float(np.mean([100 * abs(r["pred"] - r["true"]) / r["total"] for r in rows])) if rows else float("nan")


TESTED = {True: "On average closer to the later maps than \"nothing changes\" in the test on past years of 48 places.", False: "No trend beat \"nothing changes\" in the test on past years of 48 places, so today's amount is shown with its usual ups and downs."}


def outlook(maps: dict[int, np.ndarray], inside: np.ndarray, ha: float, horizons: tuple[int, ...]) -> dict[str, Any]:
    """Past and expected amount of every cover class, and what turned into what between the first and the last map."""
    past = amounts(maps, ha, inside)
    ys = sorted(maps)
    total = float(inside.sum() * ha)
    out = []
    for c, series in past.items():
        if c == "built-up" or max(series.values()) < 0.005 * total:       # built-up land has its own prediction
            continue
        rows = []
        for h in horizons:
            f = forecast(series, h, CHOSEN[c], total)
            w = half_width(c, f["scale"], h, total)
            rows.append({"year": ys[-1] + h, "ha": round(f["value"], 1), "low_ha": round(max(0.0, f["value"] - w), 1), "high_ha": round(min(total, f["value"] + w), 1), "tested_horizon": h <= 3})
        trend = CHOSEN[c] != "no change"
        out.append({"cover": c, "trend": trend, "basis": TESTED[trend], "history": [{"year": y, "ha": round(v, 1)} for y, v in series.items()], "horizons": rows})
    name = {k: c for c, k in CLASSES.items()}
    a, b = maps[ys[0]], maps[ys[-1]]
    pair, n = np.unique(a[inside].astype(int) * 100 + b[inside], return_counts=True)
    turned = sorted(({"from": name[k // 100], "to": name[k % 100], "ha": round(float(v * ha), 1)} for k, v in zip(pair.tolist(), n.tolist()) if k // 100 != k % 100 and k // 100 in name and k % 100 in name), key=lambda r: -r["ha"])
    return {"classes": sorted(out, key=lambda c: -c["history"][-1]["ha"]), "turned": turned[:8], "turned_from": ys[0], "turned_to": ys[-1], "range": "80 %"}
