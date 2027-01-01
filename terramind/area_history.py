"""Five years of monthly images for a whole analysed area, to say of every plant, soil and water change whether it lasted.

An analysis compares a few images, often one per year. That cannot tell a cut forest from a dry year. This reads the clearest image of every month once for the
area and judges all its changes with it, which is far cheaper than the same check for each change (event_history.py). Only the result is stored with a change,
so its own image series and its forecast stay as they are."""
from __future__ import annotations

from datetime import date, timedelta
from typing import Any, Callable

import numpy as np

from . import event_store, persistence, sites

YEARS, MAX_IMAGES, CHUNK = 5, 72, 12
CELL_M, MAX_CELLS = 20.0, 1000
MAX_KM2 = 200.0
MIN_CELLS = 2               # a change of 0.1 ha has two or three cells of 20 m
FAMILIES = {"vegetation", "water", "building"}          # building also holds "more bare or built-up ground", which is often a field after the harvest
FIRST = date(2017, 1, 1)


def events_of(roi_id: str) -> list[str]:
    with event_store._connect() as c:
        return [r[0] for r in c.execute("SELECT event_id FROM gp_event_index WHERE roi_id=? AND state!='resolved' AND family IN ('vegetation', 'water', 'building')", (roi_id,))]


def check_area(roi_id: str, *, years: int = YEARS, catalog: Any = None, today: date | None = None, item_loader=None, same_day_loader=None,
               say: Callable[[str, float], None] = lambda m, f: None) -> dict[str, Any]:
    """{images, events, kinds: {lasting: n, ...}}"""
    from rasterio.features import rasterize
    from rasterio.warp import transform_geom

    from .change_analysis import load_sequence
    from .geo import area_km2
    from .raster_analysis import make_grid
    from .sensors import get_profile
    from .stac_service import search_observations, select_observations
    from .workflow import open_catalog_for

    roi = event_store.get_roi(roi_id)
    ids = events_of(roi_id)
    out: dict[str, Any] = {"images": 0, "events": 0, "kinds": {}}
    if roi is None or not ids:
        return out
    if area_km2(roi["geometry"]) > MAX_KM2:
        raise ValueError(f"The five-year check covers areas up to {MAX_KM2:.0f} km². Open a single change to check it alone.")
    events = {i: ev for i in ids if (ev := event_store.get_change_event(i, with_history=False)) and ev.get("geometry")}
    pairs = {i: p for i, ev in events.items() if (p := persistence.pair_of(ev))}
    if not pairs:
        return out
    today = today or date.today()
    first = min(date.fromisoformat(p["before"]) for p in pairs.values())
    start = max(FIRST, min(today - timedelta(days=int(365.25 * years)), first - timedelta(days=int(365.25 * 2.5))))
    profile = get_profile("sentinel-2-l2a-aws")
    say(f"Looking for monthly images since {start}", 0.03)
    found = search_observations(catalog or open_catalog_for(profile), roi["geometry"], start, today, profile=profile, max_cloud=50, max_items=4000)
    obs = select_observations(found["observations"], "best_per_month", 12 * (today.year - start.year + 1))
    if len(obs) > 2 * MAX_IMAGES:
        obs = obs[:: 2]
    if not obs:
        raise ValueError("No usable image was found for this area.")
    grid = make_grid(roi["geometry"], CELL_M, MAX_CELLS)
    cells: dict[str, np.ndarray] = {}
    for i in pairs:
        m = rasterize([transform_geom("EPSG:4326", grid.crs, events[i]["geometry"])], out_shape=(grid.height, grid.width), transform=grid.transform, dtype=np.uint8, all_touched=False)
        at = np.flatnonzero(m)
        if len(at) >= MIN_CELLS:
            cells[i] = at
    rows: dict[str, list[tuple[str, float]]] = {i: [] for i in cells}
    obs = sorted(obs, key=lambda o: o.date)
    for k in range(0, len(obs), CHUNK):          # a year at a time, so that the memory does not grow with the number of images
        part = obs[k:k + CHUNK]
        seq = load_sequence(part, grid, profile, tuple(sorted({p["index"] for p in pairs.values()})), roi["geometry"], min_clear_fraction=0.2, item_loader=item_loader, same_day_loader=same_day_loader, max_workers=4,
                            progress=lambda n, of, d, k=k: say(f"Read {k + n} of {len(obs)} images", 0.05 + 0.85 * (k + n) / len(obs)))
        for o in seq["usable"]:
            sc = seq["scenes"][o.item_id]
            out["images"] += 1
            flat = {name: np.where(sc["valid"], v, np.nan).ravel() for name, v in sc["indices"].items()}
            for i, at in cells.items():
                v = flat[pairs[i]["index"]][at]
                ok = np.isfinite(v)
                if 2 * ok.sum() >= len(at) and ok.sum() >= MIN_CELLS:
                    rows[i].append((o.date, float(v[ok].mean())))
    if not out["images"]:
        why = next((r["error"] for r in seq["log"] if r.get("error")), "the area is under cloud in all of them")
        raise ValueError(f"None of the {len(obs)} images could be used: {why}")
    say("Comparing every change with the same season in other years", 0.93)
    with event_store.lock("linking"):
        event_store.still_mine()
        for i, r in rows.items():
            ev = event_store.get_change_event(i)        # another job may have changed it while the images were read
            p = ev and persistence.pair_of(ev)
            if not p or len(r) < 6:
                continue
            got = persistence.judge([d for d, _ in r], [v for _, v in r], p["before"], p["after"], index=p["index"])
            ev["persistence"] = got | p | {"images": len(r), "source": "area check", "checked_at": today.isoformat()}
            event_store.upsert_change_event(ev)
            out["events"] += 1
            out["kinds"][got["kind"]] = out["kinds"].get(got["kind"], 0) + 1
        sites.settle()
    return out


def summary(got: dict[str, Any]) -> str:
    k = got["kinds"]
    parts = [f"{k[x]} {w}" for x, w in (("lasting", "lasting"), ("yearly", "part of the yearly cycle"), ("returned", "back to the old state"), ("new", "too new to say"), ("unclear", "unclear")) if k.get(x)]
    return f"Five-year check on {got['images']} images: " + (", ".join(parts) if parts else "no change could be judged")


def due(run_params: dict, events: list[dict]) -> bool:
    """Whether an analysis is followed by this check."""
    from .geo import area_km2

    return area_km2(run_params["geometry"]) <= MAX_KM2 and any(d.get("index") in ("ndvi", "ndbi", "mndwi") for e in events for d in e.get("detection_records") or [])


