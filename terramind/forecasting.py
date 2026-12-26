"""Forecast for one Change Event: how its spectral signal and its affected area may develop.

The event's own history decides everything. Five simple models are back-tested on that history (rolling origin: fit on the
past, predict the next dates, compare), the one with the lowest error is used, and its past errors give the interval. If the
history is too short, or no model could be tested, the forecast is refused with a reason. A forecast is never an observation."""
from __future__ import annotations

from datetime import date, timedelta
from typing import Any

import numpy as np

MODEL_VERSION = "event-forecast-v1"
MIN_OBSERVATIONS = 8
MIN_SPAN_DAYS = 540
HORIZONS_DAYS = (91, 182, 365)
MAX_HORIZON_DAYS = 3 * 365
COVERAGE = 0.80


def _t(days: np.ndarray, origin: float) -> np.ndarray:
    return (np.asarray(days, float) - origin) / 365.25


def m_persistence(d, y, q):
    return np.full(len(q), y[-1])


def m_seasonal_naive(d, y, q):
    """The observation closest to the same day one or more years earlier."""
    out = []
    for x in q:
        k = np.arange(1, 6)
        cand = np.abs(d[:, None] - (x - 365.25 * k)[None, :])
        i, _ = np.unravel_index(np.argmin(cand), cand.shape)
        out.append(y[i] if cand.min() <= 60 else y[-1])
    return np.array(out)


def m_smoothing(d, y, q, tau: float = 180.0):
    """Exponentially weighted mean; the weight halves about every four months."""
    w = np.exp(-(d[-1] - d) / tau)
    return np.full(len(q), float((w * y).sum() / w.sum()))


def m_trend(d, y, q):
    """Theil-Sen line, robust to single bad dates."""
    i, j = np.triu_indices(len(d), 1)
    s = np.median((y[j] - y[i]) / (d[j] - d[i]))
    return np.median(y - s * d) + s * np.asarray(q, float)


def m_harmonic(d, y, q):
    """Yearly cycle plus a lightly penalised trend."""
    def X(x):
        t = _t(x, d[-1])
        return np.stack([np.ones_like(t), t, np.sin(2 * np.pi * t), np.cos(2 * np.pi * t)], 1)

    A = X(d)
    P = np.diag([1e-6, 0.3, 0.1, 0.1])
    return X(np.asarray(q, float)) @ np.linalg.solve(A.T @ A + P, A.T @ y)


MODELS = {"persistence": m_persistence, "seasonal_naive": m_seasonal_naive, "exponential_smoothing": m_smoothing,
          "robust_trend": m_trend, "harmonic_trend": m_harmonic}


def _bucket(h: float) -> int:
    return int(np.argmin([abs(h - x) for x in HORIZONS_DAYS]))


def backtest(days: np.ndarray, y: np.ndarray, *, min_train: int = 5, max_horizon: int = 420) -> dict[str, list[tuple[float, float, float]]]:
    """Rolling origin. Returns per model a list of (horizon in days, prediction, truth)."""
    out: dict[str, list] = {k: [] for k in MODELS}
    for n in range(min_train, len(y)):
        q = days[n:][days[n:] - days[n - 1] <= max_horizon]
        if not len(q):
            continue
        for k, f in MODELS.items():
            p = f(days[:n], y[:n], q)
            out[k] += [(float(a - days[n - 1]), float(b), float(c)) for a, b, c in zip(q, p, y[n:n + len(q)])]
    return out


def select_model(bt: dict[str, list]) -> tuple[str, dict[str, float]]:
    mae = {k: float(np.mean([abs(p - t) for _, p, t in v])) for k, v in bt.items() if v}
    best = min(mae, key=mae.get)
    # Prefer the simplest model unless another one is clearly (5 %) better on this history.
    return ("persistence" if mae["persistence"] <= 1.05 * mae[best] else best), mae


def half_width(rows: list[tuple[float, float, float]], horizon: float, coverage: float = COVERAGE) -> float:
    """Finite-sample quantile of past absolute errors at a similar horizon (split-conformal style)."""
    e = np.array([abs(p - t) for h, p, t in rows if _bucket(h) == _bucket(horizon)])
    if len(e) < 4:
        e = np.array([abs(p - t) for _, p, t in rows])
    k = min(len(e), int(np.ceil((len(e) + 1) * coverage)))
    return float(np.sort(e)[k - 1])


def forecast_series(dates: list[str], values: list[float], horizons_days=HORIZONS_DAYS, *, lower=-1.0, upper=1.0) -> dict[str, Any]:
    pts = sorted({d[:10]: v for d, v in zip(dates, values) if v is not None and np.isfinite(v)}.items())
    if len(pts) < MIN_OBSERVATIONS:
        return {"status": "not_available", "reason": f"needs at least {MIN_OBSERVATIONS} dated observations, this event has {len(pts)}"}
    days = np.array([date.fromisoformat(d).toordinal() for d, _ in pts], float)
    y = np.array([v for _, v in pts], float)
    if days[-1] - days[0] < MIN_SPAN_DAYS:
        return {"status": "not_available", "reason": f"needs a history of at least {MIN_SPAN_DAYS} days, this event has {int(days[-1] - days[0])}"}
    bt = backtest(days, y)
    name, mae = select_model(bt)
    hs = [h for h in horizons_days if h <= MAX_HORIZON_DAYS]
    pred = MODELS[name](days, y, days[-1] + np.array(hs, float))
    out = []
    for h, p in zip(hs, pred):
        w = half_width(bt[name], h)
        out.append({"date": (date.fromordinal(int(days[-1])) + timedelta(days=h)).isoformat(), "horizon_days": h,
                    "value": round(float(np.clip(p, lower, upper)), 4), "low": round(float(np.clip(p - w, lower, upper)), 4),
                    "high": round(float(np.clip(p + w, lower, upper)), 4),
                    "beyond_tested_horizon": h > 420})
    return {"status": "ok", "model": name, "model_version": MODEL_VERSION, "coverage": COVERAGE, "points": out,
            "history_points": len(y), "last_observation": pts[-1][0],
            "backtest": {"mae": {k: round(v, 5) for k, v in mae.items()}, "comparisons": len(bt[name]), "method": "rolling origin on this event's own history"}}


def area_progress(event: dict) -> list[tuple[str, float]]:
    """Cumulative affected area (ha) after each supporting detection."""
    from .geo import area_ha, union_geometries

    dets = sorted(event["detection_records"], key=lambda d: d["after"]["date"])
    out, geoms = [], []
    for d in dets:
        geoms.append(d["geometry"])
        out.append((d["after"]["date"], round(area_ha(union_geometries(geoms)), 4)))
    return list(dict(out).items())


def forecast_event(event: dict, horizons_days=HORIZONS_DAYS, index: str | None = None) -> dict[str, Any]:
    """The event document's `forecast` field."""
    series = event.get("observation_series") or {}
    index = index or (event.get("index") if event.get("index") in series else next(iter(series), None))
    note = ("Conditional on the past pattern continuing; it is a model output, not an observation, and cannot foresee a decision "
            "such as stopping or starting construction.")
    base = {"generated_by": MODEL_VERSION, "note": note}
    if not index:
        return {"status": "not_available", "reason": "no observation series is stored for this event", **base}
    rows = series[index]
    f = forecast_series([r["date"] for r in rows], [r["mean"] for r in rows], horizons_days)
    out = {**f, **base, "quantity": f"mean {index.upper()} inside the event outline", "index": index}
    prog = area_progress(event)
    if len({d for d, _ in prog}) >= 4:
        first, last = date.fromisoformat(prog[0][0]), date.fromisoformat(prog[-1][0])
        steps = np.diff([a for _, a in prog])
        yrs = max((last - first).days / 365.25, 0.25)
        rate = float(steps.sum() / yrs)
        sd = float(np.std(steps, ddof=1)) if len(steps) > 1 else 0.0
        out["area"] = {"quantity": "affected area (ha)", "method": "mean growth since the first detection, halving every year", "history": [{"date": d, "ha": a} for d, a in prog],
                       "points": [{"date": (last + timedelta(days=h)).isoformat(), "horizon_days": h,
                                   "value": round(prog[-1][1] + rate * (1 - 0.5 ** (h / 365.25)) / np.log(2), 3),
                                   "low": prog[-1][1], "high": round(prog[-1][1] + rate * h / 365.25 + 1.28 * sd * np.sqrt(max(1, h / 182)), 3)} for h in horizons_days],
                       "note": "The range is a rule of thumb (no growth to undiminished growth), not a tested interval."}
    else:
        out["area"] = {"status": "not_available", "reason": f"needs detections on at least 4 dates, this event has {len({d for d, _ in prog})}"}
    return out
