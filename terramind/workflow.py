"""End-to-end ROI investigation workflow used by both the Streamlit app and the CLI.

ROI + period -> catalogue search (all observations) -> de-duplication -> temporal sampling
-> load + quality-mask each observation on a common grid -> index time series
-> pairwise change -> vector detections -> Change Event association/persistence -> report.
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, TimeoutError as StillRunning
from dataclasses import asdict, dataclass, field
from datetime import date, timedelta
from typing import Any, Callable
import logging
import threading
import uuid

import numpy as np

from . import __version__
from . import blockstore, event_store, persistence, resources, riverbed, sites
from .detectors import DETECTORS, run_cnn, run_sar, update_series
from .forecasting import forecast_event
from .learned_change import stack_from_scene
from .change_analysis import analyze_pairs, build_pairs, load_sequence, time_series_table
from .event_engine import AssociationConfig, config_dict, process_detections
from .config import patch_limit
from .geo import area_km2, roi_bounds
from .raster_analysis import make_grid
from .sensors import get_profile
from .sensors import SensorProfile
from .stac_service import coverage_gaps, search_observations, select_observations


def open_catalog_for(profile: SensorProfile):
    """Open the STAC catalogue that serves `profile` (Planetary Computer or Copernicus Data Space)."""
    if profile.provider == "copernicus-dataspace":
        from .copernicus_service import open_catalog as open_cdse

        return open_cdse()
    if profile.provider == "aws-open-data":
        from .aws_service import open_catalog as open_aws

        return open_aws()
    from .stac_service import open_catalog

    return open_catalog()


@dataclass
class InvestigationParams:
    roi_name: str
    geometry: dict
    start: date
    end: date
    sensor: str = "sentinel-2-l2a"
    max_cloud: float = 30.0
    strategy: str = "best_per_quarter"
    max_observations: int = 8
    season_months: list[int] = field(default_factory=list)
    index: str = "ndvi"
    extra_indices: list[str] = field(default_factory=list)
    threshold: float = 0.2
    resolution_m: float | None = None
    pair_mode: str = "consecutive"
    min_pixels: int = 6
    min_clear_fraction: float = 0.3
    max_grid_dimension: int = 1000
    max_roi_km2: float = 2500.0
    detectors: list[str] = field(default_factory=lambda: ["index"])   # any of detectors.DETECTORS

    def to_dict(self) -> dict:
        d = asdict(self)
        d["start"], d["end"] = self.start.isoformat(), self.end.isoformat()
        return d


def validate(params: InvestigationParams) -> list[str]:
    errors = []
    if params.end <= params.start:
        errors.append("End date must be after start date.")
    if params.end > date.today():
        errors.append("End date cannot be in the future.")
    try:
        a = area_km2(params.geometry)
        if a > params.max_roi_km2:
            errors.append(f"ROI area {a:.0f} km² exceeds the limit of {params.max_roi_km2:.0f} km² for one analysis. Use the large-area analysis, which splits it into tiles.")
    except Exception as exc:
        errors.append(f"Invalid ROI geometry: {exc}")
    profile = get_profile(params.sensor)
    if params.index not in profile.supported_indices:
        errors.append(f"{params.index.upper()} is not supported by {profile.display_name}.")
    unknown = [d for d in params.detectors if d not in DETECTORS]
    if unknown or not params.detectors:
        errors.append(f"Unknown detector {unknown}. Known: {', '.join(DETECTORS)}." if unknown else "Choose at least one detector.")
    return errors


class SourceMismatchError(ValueError):
    """Observations were discovered with a different provider/sensor than the one requested."""


def check_observations_match_profile(observations: list, profile: SensorProfile, found: dict | None = None) -> None:
    """Refuse to analyse observations from another catalogue (asset names and access differ per provider).

    Root cause of the "item has no 'B02_10m' asset" failure: Planetary Computer observations were
    analysed with the Copernicus profile after the sensor was switched without searching again.
    """
    found_sensor = (found or {}).get("sensor")
    wrong = [o for o in observations if o.provider != profile.provider]
    if (found_sensor and found_sensor != profile.key) or wrong:
        source = found_sensor or (wrong[0].provider if wrong else "another source")
        raise SourceMismatchError(
            f"The selected observations come from '{source}', but the analysis source is '{profile.display_name}'. "
            "Search the catalogue again with the selected source (Observations tab) before running the analysis.")


def discover(params: InvestigationParams, catalog: Any | None = None, max_items: int = 500) -> dict[str, Any]:
    profile = get_profile(params.sensor)
    catalog = catalog or open_catalog_for(profile)
    found = search_observations(catalog, params.geometry, params.start, params.end, profile=profile,
                                max_cloud=params.max_cloud, max_items=max_items, months=params.season_months or None)
    found["sensor"] = profile.key
    found["provider"] = profile.provider
    found["gaps_quarter"] = coverage_gaps(found["observations"], params.start, params.end, "quarter", params.season_months or None)
    return found


def clearest_season(geometry: dict, end: date, *, sensor: str = "sentinel-2-l2a-aws", catalog: Any | None = None, years: int = 2) -> list[int]:
    """The three months in a row with the most clear images here in the last `years` years.

    Comparing the same season of every year keeps harvests and monsoon greening from looking like change. The months must have
    been clear in every one of these years; among equals the ones closest to the end date win. Empty = no season stands out."""
    p = InvestigationParams("season", geometry, end - timedelta(days=365 * years), end, sensor=sensor, max_cloud=20.0)
    count: dict[int, dict[int, set]] = {m: {} for m in range(1, 13)}
    for o in discover(p, catalog)["observations"]:
        if (o.roi_coverage_pct or 100) >= 80:
            d = date.fromisoformat(o.date)
            count[d.month].setdefault((end - d).days // 365, set()).add(o.date)
    best, score = [], (0, 0, 0)
    for m in range(1, 13):
        window = [(m - 1 + k) % 12 + 1 for k in range(3)]
        per_year = [len(set().union(*(count[w].get(y, set()) for w in window))) for y in range(years)]
        gap = min((window[1] - end.month) % 12, (end.month - window[1]) % 12)
        s = (min(min(per_year), 4), -gap, sum(per_year))    # four clear dates a year are plenty; then the most recent season
        if s[0] > 0 and s > score:
            best, score = sorted(window), s
    return best


class _Stopped(RuntimeError):
    pass


class _RadarAhead:
    """Reads the radar images while the optical images are still loading: both mostly wait for the archive.

    It assumes that every chosen date will be usable. If some turn out too cloudy, `result` runs the radar part again for the
    dates that are left and only reads what is missing, so the outcome is the same as running it afterwards.
    `later` does run it afterwards: on a computer with little memory the radar images and the building network should not be in memory together."""

    def __init__(self, dates: list[str], grid: Any, geometry: dict, catalog: Any, first_last: bool, later: bool = False):
        from .sar_service import shared_catalog

        self.args, self.first_last = (grid, geometry), first_last
        self.catalog, self.composites = catalog or shared_catalog(), {}
        self.dates, self.message, self.stop = list(dates), "Finding Sentinel-1 radar scenes", False
        self.pool = ThreadPoolExecutor(1)
        self.job = None if later else self.pool.submit(self._run, self.dates, self._note)

    def _note(self, message: str) -> None:
        if self.stop:
            raise _Stopped()
        self.message = message

    def _run(self, dates: list[str], say: Callable[[str], None]) -> dict:
        return run_sar(dates, *self.args, catalog=self.catalog, first_last=self.first_last, say=say, composites=self.composites)

    def result(self, dates: list[str], say: Callable[[str], None]) -> dict:
        if self.job is None:
            resources.give_back_memory()
            return self._run(dates, say)
        while True:
            say(self.message)       # also raises here when the job was cancelled
            try:
                radar = self.job.result(timeout=1.0)
                break
            except StillRunning:
                if self.job.done():     # the radar part itself ended with a timeout
                    radar = None
                    break
            except Exception:           # e.g. a lost connection: try once more, now in the open
                radar = None
                break
        return radar if radar is not None and radar["status"] == "ok" and dates == self.dates else self._run(dates, say)

    def close(self) -> None:
        self.stop = True
        self.pool.shutdown(wait=False, cancel_futures=True)


def run_investigation(
    params: InvestigationParams,
    *,
    catalog: Any | None = None,
    discovered: dict | None = None,
    selected_ids: list[str] | None = None,
    persist: bool = True,
    assoc_cfg: AssociationConfig | None = None,
    progress: Callable[[str, float], None] | None = None,
    item_loader=None,
    same_day_loader=None,
    sar_catalog=None,
    light: bool = False,            # no pictures of each pair, for callers that only store the changes
) -> dict[str, Any]:
    errors = validate(params)
    if errors:
        raise ValueError(" ".join(errors))
    profile = get_profile(params.sensor)
    run_id = "RUN-" + uuid.uuid4().hex[:10].upper()
    say = progress or (lambda msg, frac: None)

    say("Using the observations from your catalogue search" if discovered else "Searching the satellite catalogue", 0.05)
    found = discovered or discover(params, catalog)
    all_obs = found["observations"]
    if selected_ids:
        chosen = [o for o in all_obs if o.item_id in set(selected_ids)]
    else:
        chosen = select_observations(all_obs, params.strategy, params.max_observations, params.season_months or None)
    check_observations_match_profile(chosen, profile, found)
    if len(chosen) < 2:
        raise RuntimeError(f"Only {len(chosen)} observation(s) available after filtering; at least 2 are required. "
                           "Widen the date range, raise the cloud limit or change the sampling strategy.")

    resolution = params.resolution_m or profile.native_resolution_m
    grid = make_grid(params.geometry, resolution_m=resolution, max_dimension=params.max_grid_dimension)
    indices = tuple(dict.fromkeys([params.index, *params.extra_indices, "ndvi"]))
    indices = tuple(i for i in indices if i in profile.supported_indices)

    say(f"Loading {len(chosen)} observations onto a {grid.width} x {grid.height} grid", 0.08)

    def load_progress(done: int, total: int, label: str) -> None:
        say(f"Loaded {done}/{total} observations (latest: {label})", 0.1 + 0.7 * done / max(total, 1))

    if profile.provider == "copernicus-dataspace":
        # Configure CDSE S3 access in the main thread before parallel reads (raises a clear error if keys are missing).
        from .copernicus_service import configure_gdal

        configure_gdal()
    ahead = _RadarAhead([o.date for o in chosen], grid, params.geometry, sar_catalog, params.pair_mode == "first_last", later=resources.small()) if "sar" in params.detectors else None
    if item_loader is None and blockstore.enabled():      # the yearly maps for the river-bed check arrive while the images load
        threading.Thread(target=riverbed.warm, args=(grid, params.geometry), daemon=True).start()
    try:
        return _analyse(params, profile, run_id, say, found, chosen, grid, indices, ahead, load_progress, item_loader, same_day_loader, persist, assoc_cfg, light)
    finally:
        if ahead:
            ahead.close()


def _analyse(params, profile, run_id, say, found, chosen, grid, indices, ahead, load_progress, item_loader, same_day_loader, persist, assoc_cfg, light=False) -> dict[str, Any]:
    """Load the chosen images, run every detector and store the events."""
    all_obs = found["observations"]
    loaded = load_sequence(chosen, grid, profile, indices, params.geometry, min_clear_fraction=params.min_clear_fraction,
                           item_loader=item_loader, same_day_loader=same_day_loader, progress=load_progress, keep_bands="cnn" in params.detectors)
    usable = loaded["usable"]
    ts = time_series_table(loaded["ordered"], loaded["scenes"])
    if len(usable) < 2:
        raise RuntimeError("Fewer than two observations had enough clear pixels over the ROI. "
                           f"Processing log: {loaded['log']}")

    say("Comparing observations", 0.85)
    pairs = build_pairs(usable, params.pair_mode)
    pair_results = analyze_pairs(pairs, loaded["scenes"], grid, index=params.index, threshold=params.threshold,
                                 min_pixels=params.min_pixels, keep_arrays=not light)
    detections = [d for p in pair_results for d in p.get("detections", [])] if "index" in params.detectors else []
    learned = radar = None
    if "cnn" in params.detectors:
        stacks = {}
        for o in usable:
            scene = loaded["scenes"][o.item_id]
            stack = stack_from_scene(scene)
            scene.pop("bands", None)
            if stack is not None:
                stacks[o.item_id] = stack
        learned = run_cnn(pairs, grid, profile, params.geometry, item_loader=item_loader, say=lambda m: say(m, 0.87), stacks=stacks)
        stacks.clear()       # the largest arrays of a part, not needed any more
        detections += [d for p in learned["pairs"] for d in p["detections"]]
    if "sar" in params.detectors:
        radar = ahead.result([o.date for o in usable], lambda m: say(m, 0.9))
        detections += [d for p in radar["pairs"] for d in p["detections"]]

    if item_loader is None and detections:
        say("Checking which marks lie in a river bed", 0.91)
        try:
            riverbed.mark(detections, grid, params.geometry)
        except Exception as exc:        # a help for the ranking, never a reason to lose the analysis
            logging.getLogger(__name__).warning("River beds were not checked: %s", exc)

    layers = {i: [(o.date, loaded["scenes"][o.item_id]["indices"][i], loaded["scenes"][o.item_id]["valid"]) for o in usable] for i in indices}
    ctx = {"params": params, "profile": profile, "grid": grid, "run_id": run_id, "chosen": chosen, "say": say, "persist": persist, "assoc_cfg": assoc_cfg}
    linked = _link_and_store(ctx, detections, layers, radar, {
        "catalogue_count": found["catalogue_count"], "unique": len(all_obs), "processed": len(usable),
        "pairs": len(pair_results), "log": loaded["log"], "detectors_run": detectors_run(params.detectors, learned, radar)}, max((o.acquired_at for o in all_obs), default=None))
    say("Done", 1.0)
    return {
        "run_id": run_id, "params": params.to_dict(), "profile": profile, "grid": grid,
        "found": found, "chosen": chosen, "loaded": loaded, "time_series": ts, "pairs": pair_results,
        "detections": detections, "learned": learned, "radar": radar, **linked,
    }


def detectors_run(asked: list[str], learned: dict | None, radar: dict | None) -> list[str]:
    """The methods that really worked in this run. One that was asked for but had no model, no scenes or too coarse cells is left out."""
    state = {"cnn": learned, "sar": radar}
    return [d for d in asked if d not in state or (state[d] or {}).get("status") == "ok"]


def _link_and_store(ctx: dict, detections: list[dict], layers: dict, radar: dict | None, summary: dict, latest: str | None) -> dict[str, Any]:
    """Shared last part of every analysis: link detections to Change Events, extend each event's observation series and
    forecast, and save events and run."""
    ctx["say"]("Associating detections with Change Events", 0.92)
    if not ctx["persist"]:
        return _linked(ctx, detections, layers, radar, summary, latest)
    event_store.init_db()
    # Reading the events of the area, linking and saving happen as one step per project. Two analyses of the same place that end together
    # would otherwise both miss the other's new events and store the same change twice.
    with event_store.lock("linking"):
        event_store.still_mine()
        return _linked(ctx, detections, layers, radar, summary, latest)


def _linked(ctx: dict, detections: list[dict], layers: dict, radar: dict | None, summary: dict, latest: str | None) -> dict[str, Any]:
    params, profile, grid, assoc_cfg = ctx["params"], ctx["profile"], ctx["grid"], ctx["assoc_cfg"]
    roi_id, existing = None, []
    if ctx["persist"]:
        roi = event_store.find_roi_by_geometry(params.geometry)
        roi_id = roi["roi_id"] if roi else event_store.save_roi(params.roi_name, params.geometry, collection=profile.key if profile else "sentinel-1-grd", max_cloud=params.max_cloud)
        existing = event_store.load_events_for_association(roi_id, roi_bounds(params.geometry))
    provenance = {
        "run_id": ctx["run_id"], "provider": profile.provider if profile else "aws-open-data", "collection": profile.collection if profile else "sentinel-1-grd",
        "processing": {"index": params.index, "threshold": params.threshold, "analysis_cell_m": round(grid.resolution_m, 2),
                       "native_resolution_m": profile.native_resolution_m if profile else 10, "min_pixels": params.min_pixels, "detectors": params.detectors,
                       "pair_mode": params.pair_mode, "mask": profile.mask_method if profile else "none (radar)", "crs": str(grid.crs)},
        "association_config": config_dict(assoc_cfg or AssociationConfig()),
        "software": f"GeoPulse {__version__}",
    }
    assoc = process_detections(detections, existing, roi_id=roi_id, roi_name=params.roi_name, provenance=provenance, cfg=assoc_cfg)
    for d, comp in ((radar or {}).get("levels") or {}).items():
        for pol, v in comp.items():
            layers.setdefault(f"sar_{pol.lower()}_db", []).append((d, v, np.isfinite(v)))
    touched = [assoc["events"][eid] for eid in assoc["created"] + assoc["updated"]]
    for ev in touched:
        if ev["lifecycle_state"] != "resolved":
            update_series(ev, layers, grid)
            ev["forecast"] = forecast_event(ev)
            ev["persistence"] = persistence.of_event(ev)
    if ctx["persist"]:
        event_store.upsert_change_events(touched)
        event_store.save_run(ctx["run_id"], roi_id, params.to_dict(), [o.summary() for o in ctx["chosen"]], {
            **summary, "patches_kept": patch_limit(grid.km2), "detections": len(detections), "events_created": len(assoc["created"]),
            "events_updated": len(assoc["updated"]), "detections_linked": len(assoc["linked"]),
            "merges": len(assoc["merges"]), "demerges": len(assoc["demerges"])})
        event_store.mark_roi_checked(roi_id, latest)
        sites.settle()
    return {"roi_id": roi_id, "association": assoc, "events": touched}


def run_radar_investigation(params: InvestigationParams, *, dates: list[date] | None = None, persist: bool = True, assoc_cfg: AssociationConfig | None = None,
                            progress: Callable[[str, float], None] | None = None, sar_catalog=None) -> dict[str, Any]:
    """Radar-only analysis for areas or seasons where no clear optical image exists. Dates default to an even spread."""
    say = progress or (lambda msg, frac: None)
    grid = make_grid(params.geometry, resolution_m=params.resolution_m or 10.0, max_dimension=params.max_grid_dimension)
    if dates is None:
        n = max(2, min(params.max_observations, 6))
        days = (params.end - params.start).days
        dates = [params.start + timedelta(days=round(i * days / (n - 1))) for i in range(n)]
    radar = run_sar([d.isoformat() for d in dates], grid, params.geometry, catalog=sar_catalog, first_last=params.pair_mode == "first_last",
                    say=lambda m: say(m, 0.5))
    if radar["status"] != "ok":
        raise RuntimeError(f"Radar analysis is not possible here: {radar['reason']}")
    detections = [d for p in radar["pairs"] for d in p["detections"]]
    run_id = "RUN-" + uuid.uuid4().hex[:10].upper()
    ctx = {"params": params, "profile": None, "grid": grid, "run_id": run_id, "chosen": [], "say": say, "persist": persist, "assoc_cfg": assoc_cfg}
    linked = _link_and_store(ctx, detections, {}, radar, {"processed": len(radar["levels"]), "pairs": len(radar["pairs"]), "log": radar["errors"], "detectors_run": ["sar"]}, None)
    return {"run_id": run_id, "params": params.to_dict(), "grid": grid, "detections": detections, "radar": radar, **linked}


def check_for_new_observations(roi: dict, *, catalog: Any | None = None, until: date | None = None) -> dict[str, Any]:
    """Watchlist foundation: query the catalogue for acquisitions newer than the last one seen.

    Note: polling a catalogue only finds what the provider has *published*; acquisition time,
    publication time and processing time differ.
    """
    profile = get_profile(roi.get("collection") or "sentinel-2-l2a")
    last = roi.get("last_seen_acquisition")
    start = date.fromisoformat(last[:10]) if last else date(date.today().year, 1, 1)
    found = search_observations(catalog or open_catalog_for(profile), roi["geometry"], start, until or date.today(), profile=profile,
                                max_cloud=roi.get("max_cloud") or 100.0, max_items=200)
    new = [o for o in found["observations"] if not last or o.acquired_at > last]
    event_store.mark_roi_checked(roi["roi_id"], max((o.acquired_at for o in new), default=None))
    return {"roi_id": roi["roi_id"], "new_observations": new, "checked_from": start.isoformat()}
