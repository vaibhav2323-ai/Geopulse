"""Longer image history for one Change Event, so that its forecast has enough past to learn from and to be tested on.

An analysis compares a handful of images. This reads the clearest image of every month over several years, but only for the
small window around the event, stores the mean index inside the outline for each date and calculates the forecast again."""
from __future__ import annotations

from datetime import date, timedelta
from typing import Any, Callable

from . import event_store, persistence
from .detectors import update_series
from .forecasting import forecast_event

YEARS = 5                   # the years before the change show what is normal for the season
MAX_IMAGES = 72
MAX_CELLS = 400


def extend_history(event_id: str, *, years: int = YEARS, max_cloud: float = 40.0, catalog: Any = None, today: date | None = None,
                   say: Callable[[str, float], None] = lambda m, f: None, item_loader=None) -> dict[str, Any]:
    from .change_analysis import load_sequence
    from .raster_analysis import make_grid
    from .sensors import INDEX_DEFINITIONS, get_profile
    from .stac_service import search_observations, select_observations
    from .workflow import open_catalog_for

    ev = event_store.get_change_event(event_id)
    if ev is None:
        raise ValueError("This event no longer exists.")
    today = today or date.today()
    profile = get_profile("sentinel-2-l2a-aws")
    index = ev.get("index") if ev.get("index") in INDEX_DEFINITIONS else "ndbi"   # radar and network events: the built-up signal
    start = today - timedelta(days=int(365.25 * years))
    if ev.get("first_observed_at"):         # an old change: also the two years before it
        start = min(start, date.fromisoformat(ev["first_observed_at"][:10]) - timedelta(days=int(365.25 * 2.5)))
    start = max(date(2017, 1, 1), start)
    say(f"Looking for monthly images since {start}", 0.05)
    found = search_observations(catalog or open_catalog_for(profile), ev["geometry"], start, today, profile=profile, max_cloud=max_cloud, max_items=2000)
    obs = select_observations(found["observations"], "best_per_month", MAX_IMAGES)
    if not obs:
        raise ValueError("No usable image was found for this place.")
    grid = make_grid(ev["geometry"], profile.native_resolution_m, MAX_CELLS)
    say(f"Reading {len(obs)} images", 0.15)
    seq = load_sequence(obs, grid, profile, (index,), ev["geometry"], min_clear_fraction=0.5, item_loader=item_loader, max_workers=6,
                        progress=lambda n, of, d: say(f"Read {n} of {of} images", 0.15 + 0.7 * n / of))
    layers = {index: [(o.date, seq["scenes"][o.item_id]["indices"][index], seq["scenes"][o.item_id]["valid"]) for o in seq["usable"]]}
    say("Testing the forecast on this event's own past", 0.9)
    with event_store.lock("linking"):
        event_store.still_mine()
        ev = event_store.get_change_event(event_id)      # another job may have changed it while the images were read
        update_series(ev, layers, grid, min_pixels=1)
        ev["forecast"] = forecast_event(ev, index=index)
        ev["persistence"] = persistence.of_event(ev)
        event_store.upsert_change_event(ev)
    return ev["forecast"]
