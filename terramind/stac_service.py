"""Search optical observations in the public Microsoft Planetary Computer STAC catalog.

Supports Sentinel-2 L2A and Landsat Collection 2 Level-2 through sensor profiles,
multi-observation retrieval with pagination, ROI coverage, de-duplication of
reprocessed/duplicate catalogue items, temporal sampling and gap reporting.
The v0.2 functions (`search_items`, `choose_observation_pair`, `item_summary`) are kept.
"""
from __future__ import annotations

from collections import defaultdict
from datetime import date, datetime, timedelta
from typing import Any, Iterable

from .geo import coverage_pct
from .models import Observation
from .sensors import SENTINEL2_L2A, STAC_PROFILES, SensorProfile

STAC_URL = "https://planetarycomputer.microsoft.com/api/stac/v1"
COLLECTION = "sentinel-2-l2a"


def open_catalog(url: str = STAC_URL):
    """Open the public STAC API and automatically sign asset URLs for reading."""
    import planetary_computer as pc
    from pystac_client import Client

    return Client.open(url, modifier=pc.sign_inplace)


def _cloud_cover(item: Any) -> float:
    props = item.properties if hasattr(item, "properties") else item.get("properties", {})
    value = props.get("eo:cloud_cover")
    try:
        return float(value) if value is not None else 100.0
    except (TypeError, ValueError):
        return 100.0


def _item_datetime(item: Any) -> datetime | None:
    if getattr(item, "datetime", None):
        return item.datetime
    props = item.properties if hasattr(item, "properties") else item.get("properties", {})
    raw = props.get("datetime") or props.get("start_datetime")
    if not raw:
        return None
    try:
        return datetime.fromisoformat(str(raw).replace("Z", "+00:00"))
    except ValueError:
        return None


def search_items(
    catalog: Any,
    geometry: dict,
    start: date,
    end: date,
    max_cloud: float,
    max_items: int = 100,
    collection: str = COLLECTION,
    page_limit: int = 250,
) -> list[Any]:
    """Return scenes intersecting the ROI and date interval, lowest cloud cover first.

    `page_limit` is the per-request page size; Copernicus Data Space rejects more than 100 for
    sentinel-2-l2a (LimitValidationError), Planetary Computer accepts 250.

    Cloud filtering is requested server-side (STAC query extension) and re-applied locally
    for catalogs that ignore it. pystac-client follows `next` links (pagination) up to max_items.
    """
    if end < start:
        raise ValueError("End date must be on or after start date.")
    kwargs: dict[str, Any] = dict(
        collections=[collection],
        intersects=geometry,
        datetime=f"{start.isoformat()}T00:00:00Z/{end.isoformat()}T23:59:59Z",
        max_items=max_items,
        limit=max(1, min(max_items, page_limit)),
    )
    if max_cloud < 100:
        kwargs["query"] = {"eo:cloud_cover": {"lte": max_cloud}}
    search = catalog.search(**kwargs)
    items = list(search.items())
    items = [item for item in items if _cloud_cover(item) <= max_cloud]
    items.sort(key=lambda item: (_cloud_cover(item), item.datetime.isoformat() if item.datetime else ""))
    return items


def choose_observation_pair(
    catalog: Any,
    geometry: dict,
    start: date,
    end: date,
    max_cloud: float = 35.0,
    window_days: int = 180,
) -> tuple[Any, Any, dict]:
    """v0.2 behaviour: one low-cloud scene near the start and one near the end of the interval."""
    if end <= start:
        raise ValueError("Choose an end date later than the start date.")

    span_days = (end - start).days
    half = max(1, span_days // 2)
    window = min(window_days, max(30, span_days // 4)) if span_days >= 120 else half

    early_end = min(end, start + timedelta(days=window))
    late_start = max(start, end - timedelta(days=window))

    early_items = search_items(catalog, geometry, start, early_end, max_cloud)
    late_items = search_items(catalog, geometry, late_start, end, max_cloud)

    widened = False
    if not early_items:
        early_items = search_items(catalog, geometry, start, min(end, start + timedelta(days=span_days // 2)), 100.0)
        widened = True
    if not late_items:
        late_items = search_items(catalog, geometry, max(start, end - timedelta(days=span_days // 2)), end, 100.0)
        widened = True

    if not early_items:
        raise RuntimeError("No Sentinel-2 observations were found near the beginning of this period and ROI.")
    if not late_items:
        raise RuntimeError("No Sentinel-2 observations were found near the end of this period and ROI.")

    before = min(early_items, key=lambda item: (_cloud_cover(item), item.datetime.isoformat() if item.datetime else ""))
    after = min(late_items, key=lambda item: (_cloud_cover(item), item.datetime.isoformat() if item.datetime else ""))

    if before.id == after.id:
        all_items = search_items(catalog, geometry, start, end, 100.0)
        unique = [item for item in all_items if item.id != before.id]
        if unique:
            after = max(unique, key=lambda item: item.datetime.isoformat() if item.datetime else "")
        else:
            raise RuntimeError("Only one usable observation was found. Choose a wider date range or use another ROI.")

    details = {
        "early_search_start": start.isoformat(),
        "early_search_end": early_end.isoformat(),
        "late_search_start": late_start.isoformat(),
        "late_search_end": end.isoformat(),
        "cloud_filter_widened": widened,
        "early_candidates": len(early_items),
        "late_candidates": len(late_items),
    }
    return before, after, details


def item_summary(item: Any) -> dict:
    """Extract the small subset of source metadata shown in the v0.2 prototype."""
    return {
        "item_id": item.id,
        "date": item.datetime.date().isoformat() if item.datetime else "Unknown",
        "cloud_cover_pct": round(_cloud_cover(item), 2),
        "collection": item.collection_id or COLLECTION,
        "platform": item.properties.get("platform", "Unknown"),
        "mgrs_tile": item.properties.get("s2:mgrs_tile", "Unknown"),
    }


# ---------------------------------------------------------------------------
# v0.3 multi-observation workflow
# ---------------------------------------------------------------------------

def item_to_observation(item: Any, profile: SensorProfile, roi_geometry: dict | None = None) -> Observation:
    """Convert a pystac Item (or STAC item dict) to the provider-independent Observation model."""
    raw = item.to_dict() if hasattr(item, "to_dict") else dict(item)
    props = raw.get("properties", {})
    when = _item_datetime(item)
    acquired = when.isoformat().replace("+00:00", "Z") if when else str(props.get("datetime", "unknown"))
    epsg = props.get("proj:epsg") or props.get("proj:code")
    tile = props.get("s2:mgrs_tile")
    if not tile and str(props.get("grid:code", "")).startswith("MGRS-"):
        tile = str(props["grid:code"])[5:]  # CDSE STAC: "MGRS-43QCA"
    if not tile and props.get("landsat:wrs_path"):
        tile = f"WRS {props.get('landsat:wrs_path')}/{props.get('landsat:wrs_row')}"
    footprint = raw.get("geometry")
    obs = Observation(
        provider=profile.provider,
        collection=raw.get("collection") or profile.collection,
        item_id=str(raw.get("id")),
        acquired_at=acquired,
        platform=str(props.get("platform", profile.platform_hint)),
        sensor=", ".join(props.get("instruments", [])) or profile.display_name,
        native_resolution_m=profile.native_resolution_m,
        cloud_cover_pct=round(_cloud_cover(raw), 3),
        bands=[profile.band_assets[r] for r in profile.band_assets if profile.band_assets[r] in raw.get("assets", {})],
        crs=f"EPSG:{epsg}" if isinstance(epsg, int) else (str(epsg) if epsg else None),
        footprint=footprint,
        roi_coverage_pct=coverage_pct(roi_geometry, footprint) if roi_geometry else None,
        tile_id=tile,
        processing_baseline=props.get("s2:processing_baseline") or props.get("processing:version"),
        access=profile.access,
        license=profile.license,
        raw=raw,
    )
    obs.quality_flags = profile.quality_flags(props, when.date() if when else None)
    if obs.roi_coverage_pct is not None and obs.roi_coverage_pct < 99.0:
        obs.quality_flags.append("partial_roi_coverage")
    return obs


def _footprint_iou(a: dict | None, b: dict | None) -> float:
    if not a or not b:
        return 1.0  # without footprints, fall back to treating identical timestamps as duplicates
    from shapely.geometry import shape

    ga, gb = shape(a).buffer(0), shape(b).buffer(0)
    union = ga.union(gb).area
    return float(ga.intersection(gb).area / union) if union > 0 else 0.0


def _generation_key(obs: Observation) -> str:
    props = obs.raw.get("properties", {})
    return str(props.get("s2:generation_time") or props.get("created") or obs.item_id)


def deduplicate_observations(observations: Iterable[Observation]) -> tuple[list[Observation], list[dict]]:
    """Collapse catalogue duplicates and group same-day tiles.

    1. Exact duplicates: the same platform/tile/acquisition second (e.g. a product reprocessed
       later, or published twice with different relative-orbit numbers) -> keep the latest
       generation.
    2. Same-day observations of the same platform from different tiles/paths -> keep the tile
       with the best ROI coverage as primary and attach the others for mosaicking.
    Returns (unique_observations, removed_records).
    """
    removed: list[dict] = []
    exact: dict[tuple, Observation] = {}
    for obs in observations:
        key = (obs.platform, obs.tile_id, obs.acquired_at[:19])
        current = exact.get(key)
        if current is None:
            exact[key] = obs
            continue
        if _footprint_iou(obs.footprint, current.footprint) < 0.95:
            # Same datatake split into granules with different footprints: not a duplicate.
            # Keep both; the same-day step below mosaics them.
            exact[key + (obs.item_id,)] = obs
            continue
        keep, drop = (obs, current) if _generation_key(obs) > _generation_key(current) else (current, obs)
        exact[key] = keep
        removed.append({"item_id": drop.item_id, "reason": f"duplicate of {keep.item_id} (same platform/tile/time and footprint; older processing)"})

    by_day: dict[tuple, list[Observation]] = defaultdict(list)
    for obs in exact.values():
        by_day[(obs.platform, obs.date)].append(obs)
    unique: list[Observation] = []
    for group in by_day.values():
        group.sort(key=lambda o: (-(o.roi_coverage_pct or 0), o.cloud_cover_pct or 100))
        primary = group[0]
        if len(group) > 1:
            primary.raw.setdefault("_terramind_same_day", [])
            for other in group[1:]:
                if other.roi_coverage_pct is not None and other.roi_coverage_pct <= 0:
                    removed.append({"item_id": other.item_id, "reason": "same-day granule does not overlap the ROI"})
                    continue
                primary.raw["_terramind_same_day"].append(other.raw)
                removed.append({"item_id": other.item_id, "reason": f"same-day tile merged into {primary.item_id} for mosaicking"})
            if primary.raw["_terramind_same_day"]:
                primary.quality_flags = [f for f in primary.quality_flags if f != "partial_roi_coverage"]
                primary.quality_flags.append("same_day_mosaic")
        unique.append(primary)
    unique.sort(key=lambda o: o.acquired_at)
    return unique, removed


def search_observations(
    catalog: Any,
    geometry: dict,
    start: date,
    end: date,
    *,
    profile: SensorProfile = SENTINEL2_L2A,
    max_cloud: float = 100.0,
    max_items: int = 500,
    min_coverage_pct: float = 0.0,
) -> dict[str, Any]:
    """Discover all catalogue observations for the ROI/period (up to max_items).

    Returns {"observations": [...], "removed": [...], "catalogue_count": n, "truncated": bool}.
    """
    page_limit = 100 if profile.provider == "copernicus-dataspace" else 250
    items = search_items(catalog, geometry, start, end, max_cloud, max_items=max_items, collection=profile.collection,
                         page_limit=page_limit)
    observations = [item_to_observation(item, profile, geometry) for item in items]
    unique, removed = deduplicate_observations(observations)
    if min_coverage_pct > 0:
        kept = []
        for obs in unique:
            if obs.roi_coverage_pct is not None and obs.roi_coverage_pct < min_coverage_pct and "same_day_mosaic" not in obs.quality_flags:
                removed.append({"item_id": obs.item_id, "reason": f"ROI coverage {obs.roi_coverage_pct}% below {min_coverage_pct}%"})
            else:
                kept.append(obs)
        unique = kept
    return {
        "observations": unique,
        "removed": removed,
        "catalogue_count": len(items),
        "truncated": len(items) >= max_items,
        "collection": profile.collection,
        "max_cloud": max_cloud,
    }


def _bucket(obs_date: date, strategy: str) -> tuple:
    if strategy == "best_per_month":
        return (obs_date.year, obs_date.month)
    if strategy == "best_per_quarter":
        return (obs_date.year, (obs_date.month - 1) // 3 + 1)
    if strategy == "best_per_year":
        return (obs_date.year,)
    return (obs_date.isoformat(),)


def _quality_rank(obs: Observation) -> tuple:
    return (obs.cloud_cover_pct if obs.cloud_cover_pct is not None else 100.0, -(obs.roi_coverage_pct or 0))


def select_observations(
    observations: list[Observation],
    strategy: str = "best_per_quarter",
    max_count: int = 8,
    season_months: Iterable[int] | None = None,
) -> list[Observation]:
    """Reduce a long catalogue list to a processable, temporally spread sequence.

    strategy: all | best_per_month | best_per_quarter | best_per_year.
    season_months: optional months to keep (e.g. [11, 12, 1, 2] for dry-season comparisons),
    which reduces seasonal (phenology) differences between compared observations.
    Always keeps chronological order; if more than max_count remain, samples evenly while
    keeping the first and last observation.
    """
    pool = list(observations)
    if season_months:
        months = set(season_months)
        pool = [o for o in pool if int(o.date[5:7]) in months]
    if strategy != "all":
        best: dict[tuple, Observation] = {}
        for obs in pool:
            key = _bucket(date.fromisoformat(obs.date), strategy)
            if key not in best or _quality_rank(obs) < _quality_rank(best[key]):
                best[key] = obs
        pool = list(best.values())
    pool.sort(key=lambda o: o.acquired_at)
    if max_count and len(pool) > max_count:
        if max_count == 1:
            return [pool[-1]]
        step = (len(pool) - 1) / (max_count - 1)
        idx = sorted({round(i * step) for i in range(max_count)})
        pool = [pool[i] for i in idx]
    return pool


def coverage_gaps(observations: list[Observation], start: date, end: date, period: str = "quarter") -> list[str]:
    """List months/quarters in [start, end] without any observation in `observations`."""
    have = set()
    for obs in observations:
        d = date.fromisoformat(obs.date)
        have.add((d.year, d.month) if period == "month" else (d.year, (d.month - 1) // 3 + 1))
    gaps = []
    y, m = start.year, start.month
    seen = set()
    while (y, m) <= (end.year, end.month):
        key = (y, m) if period == "month" else (y, (m - 1) // 3 + 1)
        if key not in seen:
            seen.add(key)
            if key not in have:
                gaps.append(f"{y}-{m:02d}" if period == "month" else f"{y}-Q{key[1]}")
        m += 1
        if m > 12:
            y, m = y + 1, 1
    return gaps


def _strip_sas(raw: dict) -> dict:
    """Copy of a raw STAC item with any Azure SAS query (st/se/sp/sig…) removed from blob-storage asset hrefs.

    The catalogue client signs hrefs at search time (``modifier=pc.sign_inplace``) and those signed hrefs are stored in
    ``Observation.raw``. ``planetary_computer.sign`` leaves a URL that already carries ``st``/``se``/``sp`` untouched, so
    re-signing a stored item did nothing once the token had expired (about an hour after the search) and every read
    failed with "Read failed". Found on the team's laptop, 4 Dec 2026. Stripping the old token lets sign() issue a fresh one.
    """
    from copy import deepcopy
    from urllib.parse import urlsplit, urlunsplit

    out = deepcopy(raw)
    for asset in (out.get("assets") or {}).values():
        href = asset.get("href") if isinstance(asset, dict) else None
        if href and ".blob.core.windows.net" in href and "?" in href:
            parts = urlsplit(href)
            asset["href"] = urlunsplit((parts.scheme, parts.netloc, parts.path, "", parts.fragment))
    return out


def observation_to_item(obs: Observation, sign: bool = True):
    """Rebuild a (freshly signed) pystac Item from an Observation's raw STAC record."""
    import pystac

    raw = {k: v for k, v in obs.raw.items() if not k.startswith("_terramind")}
    if sign and obs.provider == "planetary-computer":
        raw = _strip_sas(raw)
    item = pystac.Item.from_dict(raw)
    if sign and obs.provider == "planetary-computer":
        import planetary_computer as pc

        item = pc.sign(item)
    return item


def same_day_items(obs: Observation, sign: bool = True) -> list:
    import pystac

    out = []
    for raw in obs.raw.get("_terramind_same_day", []):
        if sign and obs.provider == "planetary-computer":
            raw = _strip_sas(raw)
        item = pystac.Item.from_dict(raw)
        if sign and obs.provider == "planetary-computer":
            import planetary_computer as pc

            item = pc.sign(item)
        out.append(item)
    return out


__all__ = [
    "STAC_URL", "COLLECTION", "STAC_PROFILES", "open_catalog", "search_items", "choose_observation_pair",
    "item_summary", "item_to_observation", "deduplicate_observations", "search_observations",
    "select_observations", "coverage_gaps", "observation_to_item", "same_day_items",
]
