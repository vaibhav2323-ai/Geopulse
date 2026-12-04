"""End-to-end ROI investigation workflow used by both the Streamlit app and the CLI.

ROI + period -> catalogue search (all observations) -> de-duplication -> temporal sampling
-> load + quality-mask each observation on a common grid -> index time series
-> pairwise change -> vector detections -> Change Event association/persistence -> report.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import date
from typing import Any, Callable
import uuid

from . import __version__
from . import event_store
from .change_analysis import analyze_pairs, build_pairs, load_sequence, time_series_table
from .event_engine import AssociationConfig, config_dict, process_detections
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
            errors.append(f"ROI area {a:.0f} km² exceeds the prototype limit of {params.max_roi_km2:.0f} km².")
    except Exception as exc:
        errors.append(f"Invalid ROI geometry: {exc}")
    profile = get_profile(params.sensor)
    if params.index not in profile.supported_indices:
        errors.append(f"{params.index.upper()} is not supported by {profile.display_name}.")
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
                                max_cloud=params.max_cloud, max_items=max_items)
    found["sensor"] = profile.key
    found["provider"] = profile.provider
    found["gaps_quarter"] = coverage_gaps(found["observations"], params.start, params.end, "quarter")
    return found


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
    loaded = load_sequence(chosen, grid, profile, indices, params.geometry, min_clear_fraction=params.min_clear_fraction,
                           item_loader=item_loader, same_day_loader=same_day_loader, progress=load_progress)
    usable = loaded["usable"]
    ts = time_series_table(loaded["ordered"], loaded["scenes"])
    if len(usable) < 2:
        raise RuntimeError("Fewer than two observations had enough clear pixels over the ROI. "
                           f"Processing log: {loaded['log']}")

    say("Comparing observations", 0.85)
    pairs = build_pairs(usable, params.pair_mode)
    pair_results = analyze_pairs(pairs, loaded["scenes"], grid, index=params.index, threshold=params.threshold,
                                 min_pixels=params.min_pixels)
    detections = [d for p in pair_results for d in p.get("detections", [])]

    say("Associating detections with Change Events", 0.92)
    roi_id = None
    existing: list[dict] = []
    if persist:
        event_store.init_db()
        roi = event_store.find_roi_by_geometry(params.geometry)
        roi_id = roi["roi_id"] if roi else event_store.save_roi(params.roi_name, params.geometry, collection=profile.key, max_cloud=params.max_cloud)
        existing = event_store.load_events_for_association(roi_id, roi_bounds(params.geometry))
    provenance = {
        "run_id": run_id, "provider": profile.provider, "collection": profile.collection,
        "processing": {"index": params.index, "threshold": params.threshold, "analysis_cell_m": round(grid.resolution_m, 2),
                       "native_resolution_m": profile.native_resolution_m, "min_pixels": params.min_pixels,
                       "pair_mode": params.pair_mode, "mask": profile.mask_method, "crs": str(grid.crs)},
        "association_config": config_dict(assoc_cfg or AssociationConfig()),
        "software": f"TerraMind {__version__}",
    }
    assoc = process_detections(detections, existing, roi_id=roi_id, roi_name=params.roi_name, provenance=provenance, cfg=assoc_cfg)
    touched = [assoc["events"][eid] for eid in assoc["created"] + assoc["updated"]]
    if persist:
        for ev in touched:
            event_store.upsert_change_event(ev)
        event_store.save_run(run_id, roi_id, params.to_dict(), [o.summary() for o in chosen], {
            "catalogue_count": found["catalogue_count"], "unique": len(all_obs), "processed": len(usable),
            "pairs": len(pair_results), "detections": len(detections), "events_created": len(assoc["created"]),
            "events_updated": len(assoc["updated"]), "log": loaded["log"],
        })
        latest = max((o.acquired_at for o in all_obs), default=None)
        event_store.mark_roi_checked(roi_id, latest)
    say("Done", 1.0)
    return {
        "run_id": run_id, "roi_id": roi_id, "params": params.to_dict(), "profile": profile, "grid": grid,
        "found": found, "chosen": chosen, "loaded": loaded, "time_series": ts, "pairs": pair_results,
        "detections": detections, "association": assoc, "events": touched,
    }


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
