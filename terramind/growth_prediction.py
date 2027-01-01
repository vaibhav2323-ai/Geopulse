"""Prediction for upcoming years: how much built-up land a region will have, and where it is most likely to appear.

Input: Impact Observatory 10 m annual land-cover maps (2017 onwards, CC-BY-4.0). They are a third-party model's output, so
this module predicts *mapped* built-up area, not surveyed buildings.

  How much: the yearly built-up area of the region -> damped trend with an 80 % interval -> net growth per horizon.
  Where:    a gradient-boosting classifier learns, from past years only, which non-built cells became built `h` years later
            (features: distance to and density of built-up land, recent growth nearby, land-cover class, water, slope), then
            the predicted growth is placed on the cells with the highest likelihood.

Every function takes a `cutoff` year and never touches a later map, so past-year tests use exactly the code that makes the
real prediction."""
from __future__ import annotations

import os
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from typing import Any

import numpy as np
from scipy import stats
from scipy.ndimage import distance_transform_edt, gaussian_filter, uniform_filter

from .geo import bbox_to_polygon, roi_bounds
from .raster_analysis import Grid, make_grid, read_band, roi_mask

LULC_URL = "https://io-10m-annual-lulc.s3.us-west-2.amazonaws.com"
FIRST_YEAR, LAST_YEAR = 2017, 2025
BUILT, WATER, CLOUD = 7, 1, 10
_BANDS = "CDEFGHJKLMNPQRSTUVWX"
MODEL = "geopulse-growth-v1"


def lulc_href(lon: float, lat: float, year: int) -> str:
    zone = min(60, max(1, int((lon + 180) // 6) + 1))
    return f"{LULC_URL}/{zone:02d}{_BANDS[min(19, max(0, int((lat + 80) // 8)))]}_{year}.tif"


def wide_geometry(geometry: dict, margin_km: float) -> dict:
    w, s, e, n = roi_bounds(geometry)
    dy = margin_km / 111.0
    dx = dy / max(0.2, np.cos(np.radians((s + n) / 2)))
    return bbox_to_polygon(w - dx, s - dy, e + dx, n + dy)


def read_years(grid: Grid, geometry: dict, years: list[int], reader=None) -> dict[int, np.ndarray]:
    from rasterio.enums import Resampling

    w, s, e, n = roi_bounds(geometry)

    def one(y):
        if reader:
            return reader(y, grid)
        a = np.zeros((grid.height, grid.width), np.uint8)
        # An area can straddle two map sheets (UTM zone / latitude band).
        for href in sorted({lulc_href(x, yy, y) for x in (w, e) for yy in (s, n)}):
            b = read_band(href, grid, Resampling.nearest)
            a = np.where(np.isfinite(b) & (b > 0), b, a).astype(np.uint8)
        return a

    with ThreadPoolExecutor(5) as pool:
        return dict(zip(years, pool.map(one, years)))


def stable_built(maps: dict[int, np.ndarray], upto: int) -> dict[int, np.ndarray]:
    """Built-up masks using maps up to `upto` only. A single-year flicker (built, not built, built) is filled; clouds and
    gaps keep the previous year's state. No later year is consulted for the last map."""
    ys = [y for y in sorted(maps) if y <= upto]
    out, prev = {}, None
    for y in ys:
        m = maps[y]
        b = m == BUILT
        if prev is not None:
            b = np.where((m == 0) | (m == CLOUD), prev, b)
        out[y] = b
        prev = b
    for a, b, c in zip(ys, ys[1:], ys[2:]):
        out[b] = out[b] | (out[a] & out[c])
    return out


# ------------------------------------------------------------------------------------------------ how much

def forecast_area(years: list[int], area: list[float], horizon: int, coverage: float = 0.80, damping: float = 0.9) -> dict:
    """Damped local trend: start from the last value and add the mean yearly change, shrinking by `damping` each year.
    The interval comes from the spread of the yearly changes (Student t), growing with the square root of the horizon."""
    y = np.asarray(area, float)
    if len(y) < 3:
        return {"status": "not_available", "reason": f"needs at least 3 yearly maps, found {len(y)}"}
    steps = np.diff(y) / np.diff(np.asarray(years, float))
    mu, sd, n = float(steps.mean()), float(steps.std(ddof=1)), len(steps)
    t = float(stats.t.ppf(0.5 + coverage / 2, n - 1))
    out, value = [], float(y[-1])
    for h in range(1, horizon + 1):
        value += mu * damping ** (h - 1)
        half = t * sd * np.sqrt(h + h * h / n)
        out.append({"year": int(years[-1]) + h, "horizon": h, "value": value, "low": max(0.0, value - half), "high": value + half})
    return {"status": "ok", "model": "damped mean-change trend", "coverage": coverage, "mean_yearly_change": mu, "n_years": len(y), "forecast": out}


# ------------------------------------------------------------------------------------------------ where

FEATURES = ["distance_to_built_m", "built_share_50m", "built_share_150m", "built_share_500m", "built_share_1500m",
            "recent_growth_150m", "recent_growth_500m", "recent_growth_1500m", "distance_to_recent_growth_m", "distance_to_water_m", "slope",
            "is_trees", "is_flooded_veg", "is_crops", "is_bare", "is_rangeland"]


def features(maps: dict[int, np.ndarray], built: dict[int, np.ndarray], year: int, res: float, slope: np.ndarray, lookback: int = 2) -> np.ndarray:
    b = built[year].astype(np.float32)
    base = max(min(built), year - lookback)
    growth = (built[year] & ~built[base]).astype(np.float32) / max(1, year - base)
    share = lambda x, m: uniform_filter(x, max(3, int(round(2 * m / res)) | 1))
    dist = lambda m: np.minimum(distance_transform_edt(~m) * res, 5000).astype(np.float32) if m.any() else np.full(m.shape, 5000, np.float32)
    lc = maps[year]
    return np.stack([dist(built[year]), share(b, 50), share(b, 150), share(b, 500), share(b, 1500),
                     share(growth, 150), share(growth, 500), share(growth, 1500), dist(growth > 0), dist(lc == WATER), slope,
                     *[(lc == c).astype(np.float32) for c in (2, 4, 5, 8, 11)]], -1).astype(np.float32)


def candidates(maps, built, year) -> np.ndarray:
    return ~built[year] & (maps[year] != 0) & (maps[year] != CLOUD)


@dataclass
class GrowthModel:
    clf: Any
    horizon: int
    trained_pairs: list[tuple[int, int]]
    samples: int


def _half_the_cores():
    """Limit the classifier to half the processor cores. Its threads wait for each other in a busy loop, so with every core
    taken and the language model working beside it, a fit of seconds did not finish within minutes."""
    import sklearn.ensemble  # noqa: F401  the limit only reaches libraries that are already loaded
    from threadpoolctl import threadpool_limits

    return threadpool_limits(max(1, (os.cpu_count() or 2) // 2), user_api="openmp")


def train_growth(maps, built, cutoff: int, horizon: int, res: float, slope, *, max_samples: int = 200_000, seed: int = 0,
                 exclude: np.ndarray | None = None) -> GrowthModel:
    """Learn from every pair (start, start + horizon) that ends at or before the cutoff year."""
    from sklearn.ensemble import HistGradientBoostingClassifier

    first = min(built) + 1  # one year of history is needed for the recent-growth features
    pairs = [(y, y + horizon) for y in range(first, cutoff - horizon + 1)] or [(min(built), min(built) + horizon)]
    pairs = [p for p in pairs if p[1] <= cutoff]
    if not pairs:
        raise ValueError(f"No training pair of {horizon} years ends by {cutoff}.")
    rng, X, Y = np.random.default_rng(seed), [], []
    for a, b in pairs:
        c = candidates(maps, built, a) & (maps[b] != 0)
        if exclude is not None:
            c &= ~exclude
        idx = np.flatnonzero(c)
        idx = rng.choice(idx, min(len(idx), max_samples // len(pairs)), replace=False)
        X.append(features(maps, built, a, res, slope).reshape(-1, len(FEATURES))[idx])
        Y.append(built[b].ravel()[idx])
    X, Y = np.concatenate(X), np.concatenate(Y)
    if Y.sum() < 50:
        raise ValueError("Too little past growth to learn from (fewer than 50 changed cells).")
    clf = HistGradientBoostingClassifier(max_iter=200, learning_rate=0.06, max_leaf_nodes=31, min_samples_leaf=100, l2_regularization=1.0, random_state=seed)
    with _half_the_cores():
        clf.fit(X, Y)
    return GrowthModel(clf, horizon, pairs, len(Y))


def likelihood(model: GrowthModel, maps, built, year: int, res: float, slope) -> np.ndarray:
    f = features(maps, built, year, res, slope)
    with _half_the_cores():
        p = model.clf.predict_proba(f.reshape(-1, f.shape[-1]))[:, 1].reshape(built[year].shape)
    return np.where(candidates(maps, built, year), p, np.nan).astype(np.float32)


def neighbour_baseline(maps, built, year: int, res: float) -> np.ndarray:
    """Simple rule: growth happens next to land that is already built (built share within 150 m, then nearness)."""
    b = built[year].astype(np.float32)
    s = gaussian_filter(b, 75 / res) + 1e-6 / (1 + distance_transform_edt(~built[year]))
    return np.where(candidates(maps, built, year), s, np.nan).astype(np.float32)


def allocate(score: np.ndarray, n_cells: int, region: np.ndarray) -> np.ndarray:
    """The `n_cells` highest-scoring cells inside `region`."""
    s = np.where(region & np.isfinite(score), score, -np.inf).ravel()
    n = int(min(max(0, n_cells), np.isfinite(s).sum()))
    out = np.zeros(s.size, bool)
    if n:
        out[np.argpartition(-s, n - 1)[:n]] = True
    return out.reshape(score.shape)


def figure_of_merit(pred: np.ndarray, obs: np.ndarray, region: np.ndarray) -> dict:
    """Pontius et al. (2008): hits / (hits + misses + false alarms)."""
    p, o = pred & region, obs & region
    h, m, f = int((p & o).sum()), int((~p & o).sum()), int((p & ~o).sum())
    return {"hits": h, "misses": m, "false_alarms": f, "figure_of_merit": h / max(1, h + m + f)}


# ------------------------------------------------------------------------------------------------ put together

@dataclass
class RegionData:
    grid: Grid
    maps: dict[int, np.ndarray]
    slope: np.ndarray
    roi: np.ndarray


def load_region(geometry: dict, *, margin_km: float = 8.0, resolution_m: float = 20.0, years: list[int] | None = None, reader=None, dem=None) -> RegionData:
    """Read the maps for the region plus a margin; the margin gives the model more past growth to learn from."""
    wide = wide_geometry(geometry, margin_km)
    grid = make_grid(wide, resolution_m, max_dimension=2000)
    maps = read_years(grid, wide, years or list(range(FIRST_YEAR, LAST_YEAR + 1)), reader)
    if dem is None:
        from .sar_service import dem_on_grid

        dem = dem_on_grid(grid)
    gy, gx = np.gradient(gaussian_filter(dem.astype(np.float32), 1.5), grid.resolution_m)
    return RegionData(grid, maps, np.hypot(gx, gy).astype(np.float32), roi_mask(geometry, grid))


def predict_region(data: RegionData, cutoff: int, horizons: tuple[int, ...] = (1, 3, 5), seed: int = 0) -> dict:
    """Amount and location of built-up land `h` years after `cutoff`, using only maps up to the cutoff."""
    res, ha = data.grid.resolution_m, data.grid.pixel_area_m2 / 1e4
    built = stable_built(data.maps, cutoff)
    ys = sorted(built)
    area = [float((built[y] & data.roi).sum() * ha) for y in ys]
    amount = forecast_area(ys, area, max(horizons))
    out = {"model": MODEL, "cutoff": cutoff, "years": ys, "built_ha": area, "amount": amount, "horizons": {}}
    if amount["status"] != "ok":
        return out
    for h in horizons:
        span = min(h, max(1, (cutoff - min(ys)) // 2))  # long horizons reuse the longest span the past can teach
        try:
            model = train_growth(data.maps, built, cutoff, span, res, data.slope, seed=seed)
            score = likelihood(model, data.maps, built, cutoff, res, data.slope)
            note = {"trained_on": model.trained_pairs, "samples": model.samples, "span_years": span}
        except ValueError as exc:
            score, note = neighbour_baseline(data.maps, built, cutoff, res), {"fallback": str(exc)}
        f = amount["forecast"][h - 1]
        n = int(round(max(0.0, f["value"] - area[-1]) / ha))
        out["horizons"][h] = {"year": cutoff + h, "area_ha": f["value"], "low_ha": f["low"], "high_ha": f["high"], "new_cells": n,
                              "likelihood": score, "allocation": allocate(score, n, data.roi), "training": note}
    return out
