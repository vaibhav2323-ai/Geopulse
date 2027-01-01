"""Runs the extra detectors (`cnn` = learned building change, `sar` = Sentinel-1 radar) next to the index detector, on the same
grid, dates and area, so that every detection reaches the same Change Event Engine."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date
import logging
from typing import Any, Callable

import numpy as np

from .models import Observation
from .raster_analysis import Grid, roi_mask
from .sensors import SensorProfile

log = logging.getLogger("terramind.detectors")
DETECTORS = ("index", "cnn", "sar")
CNN_MAX_CELL_M = 15.0      # trained on 10 m pixels: coarser cells hide the buildings it looks for
SAR_MAX_CELL_M = 40.0


def _entry(before: str, after: str, res: dict, key: str) -> dict:
    v = res["valid"]
    return {"before": before, "after": after, "detections": res["detections"], "values": res[key], "valid": v,
            "threshold": res.get("threshold", res.get("threshold_db"))}


def run_cnn(pairs: list[tuple[Observation, Observation]], grid: Grid, profile: SensorProfile, geometry: dict, *, item_loader=None,
            say: Callable[[str], None] = lambda m: None, stacks: dict | None = None) -> dict[str, Any]:
    """`stacks`: bands that were already read for these observations (item id -> (reflectance, clear)); missing ones are read."""
    from . import learned_change as lc

    if not profile.key.startswith("sentinel-2"):
        return {"status": "not_available", "reason": f"the learned detector was trained on Sentinel-2, not on {profile.display_name}", "pairs": []}
    if grid.resolution_m > CNN_MAX_CELL_M:
        return {"status": "not_available", "reason": f"cells are {grid.resolution_m:.0f} m; the learned detector needs {CNN_MAX_CELL_M:.0f} m or finer. Choose a smaller area.", "pairs": []}
    try:
        lc.load_models()
    except lc.ModelUnavailable as exc:
        return {"status": "not_available", "reason": str(exc), "pairs": []}
    out, errors, stacks = [], [], {} if stacks is None else stacks
    for i, (b, a) in enumerate(pairs):
        say(f"Neural network: {b.date} against {a.date} ({i + 1}/{len(pairs)})")
        try:
            out.append(_entry(b.date, a.date, lc.detect(b, a, grid, profile, geometry, item_loader=item_loader, stacks=stacks), "probability"))
        except Exception as exc:  # one unreadable image must not lose the other pairs; it is reported
            log.warning("CNN pair %s-%s failed: %s", b.date, a.date, exc)
            errors.append(f"{b.date} to {a.date}: {type(exc).__name__}: {str(exc)[:200]}")
        later = {o.item_id for p in pairs[i + 1:] for o in p}
        for k in [k for k in stacks if k not in later]:
            del stacks[k]
    return {"status": "ok" if out else "failed", "detector": lc.DETECTOR, "pairs": out, "errors": errors,
            "reason": None if out else "; ".join(errors)}


def run_sar(dates: list[str], grid: Grid, geometry: dict, *, catalog=None, threshold_db: float | None = None, first_last: bool = False,
            say: Callable[[str], None] = lambda m: None, composites: dict | None = None) -> dict[str, Any]:
    from . import sar_analysis as sa

    if grid.resolution_m > SAR_MAX_CELL_M:
        return {"status": "not_available", "reason": f"cells are {grid.resolution_m:.0f} m; radar change needs {SAR_MAX_CELL_M:.0f} m or finer. Choose a smaller area.", "pairs": []}
    say("Finding Sentinel-1 radar scenes")
    try:
        days = [date.fromisoformat(d) for d in dates]
        pairs = [(days[0], days[-1])] if first_last else list(zip(days, days[1:]))
        known = [{"date": d.isoformat(), "scenes": [d]} for d in days]         # an earlier year that is part of the series anyway is not read a second time
        ser = sa.series(geometry, days, catalog=catalog, extra=sorted({x for b, a in pairs if (x := sa.same_month_before(b, a)) and not sa.earlier_years(b.isoformat(), a.isoformat(), known)}))
    except RuntimeError as exc:
        return {"status": "not_available", "reason": str(exc), "pairs": []}
    groups = ser["groups"]
    if len(groups) < 2:
        return {"status": "not_available", "reason": f"radar scenes were found for only {len(groups)} of {len(dates)} dates", "pairs": [], "missing": ser["missing"]}
    steps = [(groups[0], groups[-1])] if first_last else list(zip(groups, groups[1:]))
    out, errors, comps = [], [], {} if composites is None else composites
    _read_composites([g["scenes"] for g in ([groups[0], groups[-1]] if first_last else groups)] + list(ser["extra"].values()), grid, comps, say)
    kw = {} if threshold_db is None else {"threshold_db": threshold_db}
    for i, (b, a) in enumerate(steps):
        say(f"Radar: {b['date']} against {a['date']} ({i + 1}/{len(steps)})")
        try:
            extra = ser["extra"].get(sa.same_month_before(date.fromisoformat(b["date"]), date.fromisoformat(a["date"])))
            r = sa.detect(b["scenes"], a["scenes"], grid, geometry, composites=comps, references=sa.earlier_years(b["date"], a["date"], groups) or [extra], **kw)
            out.append(_entry(b["date"], a["date"], r, "change_db") | ({"season_check": r["season_check"]} if r["season_check"] else {}))
        except Exception as exc:
            log.warning("Radar pair %s-%s failed: %s", b["date"], a["date"], exc)
            errors.append(f"{b['date']} to {a['date']}: {type(exc).__name__}: {str(exc)[:200]}")
    levels = {g["date"]: comps.get(tuple(s.product_id for s in g["scenes"])) for g in groups}
    scenes = {g["date"]: [{"product_id": s.product_id, "date": s.date, "platform": s.platform} for s in g["scenes"]] for g in groups}
    return {"status": "ok" if out else "failed", "detector": sa.DETECTOR, "track": ser["track"], "pairs": out, "missing": ser["missing"], "errors": errors,
            "scenes": scenes, "levels": {d: c for d, c in levels.items() if c}, "reason": None if out else "; ".join(errors)}


def _read_composites(groups: list[list], grid: Grid, comps: dict, say: Callable[[str], None]) -> None:
    """Read the radar images of several dates at the same time. A date that fails is left out here; its pair tries again and reports it."""
    from . import sar_analysis as sa

    todo = {k: g for g in groups if (k := tuple(s.product_id for s in g)) not in comps}
    say(f"Reading radar images of {len(todo)} dates")
    with ThreadPoolExecutor(3) as pool:
        jobs = {pool.submit(sa.composite, g, grid): k for k, g in todo.items()}
        try:
            for n, f in enumerate(as_completed(jobs), 1):
                if f.exception() is None:
                    comps[jobs[f]] = f.result()
                say(f"Read radar images of {n} of {len(todo)} dates")
        finally:
            pool.shutdown(wait=False, cancel_futures=True)


def update_series(event: dict, dated_layers: dict[str, list[tuple[str, np.ndarray, np.ndarray]]], grid: Grid, min_pixels: int = 3) -> None:
    """Mean of every index inside the event outline per date, merged with what earlier runs stored.
    `dated_layers`: name -> [(date, values, valid)]."""
    if not event.get("geometry"):
        return
    inside = roi_mask(event["geometry"], grid)
    total = int(inside.sum())
    if total < min_pixels:
        return
    # Only the few cells around the outline are looked at; the whole grid once per event and date took most of the time here.
    rows_, cols_ = np.flatnonzero(inside.any(1)), np.flatnonzero(inside.any(0))
    box = np.s_[rows_[0]:rows_[-1] + 1, cols_[0]:cols_[-1] + 1]
    inside = inside[box]
    store = event.setdefault("observation_series", {})
    for name, layers in dated_layers.items():
        rows = {r["date"]: r for r in store.get(name, [])}
        for d, values, valid in layers:
            values = values[box]
            m = inside & valid[box] & np.isfinite(values)
            n = int(m.sum())
            if n >= min_pixels and n >= 0.5 * total:
                v = values[m]
                rows[d] = {"date": d, "mean": round(float(v.mean()), 4), "std": round(float(v.std()), 4), "pixels": n, "clear_pct": round(100 * n / total, 1)}
        if rows:
            store[name] = [rows[d] for d in sorted(rows)]
