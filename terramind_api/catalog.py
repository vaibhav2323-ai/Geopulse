"""Static descriptions served by GET /api/meta: presets, analysis types, sensors, indices, enumerations.

Values here are *descriptions* of what the existing code does (taken from `terramind.sensors`,
`terramind.stac_service`, `terramind.change_analysis`, `terramind.event_engine`). They are not new algorithms.
"""
from __future__ import annotations

from dataclasses import asdict, fields

from terramind.comparison import CHANGE_PALETTES, DEFAULT_PALETTE
from terramind.event_engine import ALLOWED_TRANSITIONS, LIFECYCLE_STATES, REVIEW_STATUSES, AssociationConfig
from terramind.sensors import INDEX_DEFINITIONS, PROFILES, SIGNAL_LABELS
from terramind.visualization import INDEX_DISPLAY
from terramind.workflow import InvestigationParams

# Same bounding boxes (west, south, east, north) as the Streamlit dashboard's PRESETS in app.py
# (a test checks that both lists stay identical).
PRESETS: dict[str, tuple[float, float, float, float]] = {
    "Akurdi / Pimpri (Pune, India)": (73.75, 18.63, 73.80, 18.68),
    "Pimpri-Chinchwad wider area (Pune, India)": (73.72, 18.58, 73.86, 18.72),
    "Navi Mumbai airport area (India)": (73.03, 18.97, 73.10, 19.03),
    "Thane Creek (Mumbai / Thane, India)": (72.9425, 19.0543, 72.9833, 19.1752),
    "Manhattan (New York, USA)": (-74.02, 40.70, -73.93, 40.82),
    "Rondônia forest frontier (Brazil)": (-63.10, -9.80, -63.00, -9.70),
}

# Prototype-mode analysis types. Each one is only a named combination of an existing index and extra indices.
ANALYSIS_TYPES = [
    {
        "key": "vegetation", "label": "Vegetation change", "kind": "spectral", "index": "ndvi", "extra_indices": ["ndbi", "mndwi"],
        "measures": "Change in NDVI, a ratio of near-infrared and red reflectance that is high for green, dense vegetation. Only places with plants on at least one of the two dates count.",
        "sources": "Sentinel-2 L2A (10 m) from AWS, Planetary Computer or Copernicus, or Landsat Collection 2 L2 (30 m).",
        "bands": "Red and near-infrared (Sentinel-2 B04, B08); scene-classification layer for cloud masking.",
        "output": "Before/after images, NDVI maps, NDVI-change map, gain/loss areas in hectares, change polygons, time series, Change Events.",
        "not": "It does not identify tree species, crops or the cause of the change (clearing, harvest, drought and construction all lower NDVI).",
    },
    {
        "key": "water", "label": "Water-body change", "kind": "spectral", "index": "mndwi", "extra_indices": ["ndwi", "ndvi"],
        "measures": "Change in MNDWI (green vs shortwave-infrared), which is high for open water.",
        "sources": "Sentinel-2 L2A or Landsat Collection 2 L2 (both have SWIR).",
        "bands": "Green and shortwave-infrared 1 (Sentinel-2 B03, B11 at 20 m, resampled to the analysis grid).",
        "output": "MNDWI maps, change map, area that became more / less water-like, polygons, time series.",
        "not": "It does not measure water depth, volume or flooding. Shadows, wet soil and dark roofs can look water-like.",
    },
    {
        "key": "builtup", "label": "Built-up / bare-surface signal", "kind": "spectral", "index": "ndbi", "extra_indices": ["ndvi", "mndwi"],
        "measures": "Change in NDBI (shortwave-infrared vs near-infrared), which is higher for roofs, roads and bare soil.",
        "sources": "Sentinel-2 L2A or Landsat Collection 2 L2 (both have SWIR).",
        "bands": "Near-infrared and shortwave-infrared 1 (Sentinel-2 B08, B11).",
        "output": "NDBI maps, change map, area with a rising / falling built-up or bare-surface signal, polygons, time series.",
        "not": "NDBI is not a building-detection model: bare soil, dry fields and quarries also raise it. It never confirms construction.",
    },
    {
        "key": "landcover", "label": "Land-cover transition", "kind": "landcover", "index": "ndvi", "extra_indices": [],
        "measures": "Compares two annual 10 m land-cover maps (9 classes) and reports which class became which, in hectares and percent.",
        "sources": "Impact Observatory / Esri 10 m Annual Land Use Land Cover (yearly maps 2017–2025), AWS Open Data, CC-BY-4.0.",
        "bands": "No satellite bands are read by GeoPulse; the maps are already classified by a third-party model.",
        "output": "Class maps for both years, transition-group map, transition matrix, class areas by year, findings, GeoTIFF/CSV/HTML.",
        "not": "It is not GeoPulse's model and not ground truth; differences can be classification errors. Annual maps cannot date a change within the year.",
    },
    {
        "key": "osm_context", "label": "Road and building context (OpenStreetMap)", "kind": "context", "index": "ndvi", "extra_indices": [],
        "measures": "Counts mapped buildings and road length in OpenStreetMap over time (ohsome API).",
        "sources": "OpenStreetMap full history via the ohsome API v2 (HeiGIT), ODbL. Needs an ohsome API key in the backend .env.",
        "bands": "None (vector map data, not imagery).",
        "output": "Monthly series of mapped buildings and road length for the area.",
        "not": "OSM edit dates are when someone mapped a feature, not when it was built. Coverage varies by city.",
    },
    {
        "key": "general", "label": "General multi-index comparison", "kind": "spectral", "index": "ndvi", "extra_indices": ["ndwi", "mndwi", "ndbi"],
        "measures": "Uses NDVI for change detection and reports every other index the sensor supports for comparison.",
        "sources": "Sentinel-2 L2A or Landsat Collection 2 L2.",
        "bands": "Green, red, near-infrared and shortwave-infrared 1.",
        "output": "Everything from the vegetation option plus NDWI, MNDWI and NDBI statistics and time series.",
        "not": "Detections and events are still based on one index (NDVI); the other indices are reported, not combined.",
    },
]

STRATEGIES = [
    {"key": "all", "label": "All observations", "help": "Keep every unique observation (then thin evenly to the maximum count)."},
    {"key": "best_per_month", "label": "Least cloudy per month", "help": "One observation per calendar month: the lowest scene cloud cover, then the highest ROI coverage."},
    {"key": "best_per_quarter", "label": "Least cloudy per quarter", "help": "One observation per three-month quarter (default)."},
    {"key": "best_per_year", "label": "Least cloudy per year", "help": "One observation per year; combine with season months to compare the same season each year."},
]

PAIR_MODES = [
    {"key": "consecutive", "label": "Consecutive", "help": "Compare each observation with the next one (1→2, 2→3, …)."},
    {"key": "baseline", "label": "Against the first", "help": "Compare every observation with the first one (1→2, 1→3, …)."},
    {"key": "first_last", "label": "First vs last", "help": "Only compare the first and the last observation."},
]

SENSOR_DETAILS = {
    "sentinel-2-l2a": {
        "short": "Sentinel-2 L2A", "provider_label": "Microsoft Planetary Computer", "sensor_type": "Optical multispectral (MSI)",
        "coverage": "Global land, 2017 onwards in L2A on Planetary Computer", "auth": "None (anonymous, links are signed automatically)",
        "status": "implemented", "status_note": "Verified with real images in Akurdi on 4 Dec 2026.",
    },
    "landsat-c2-l2": {
        "short": "Landsat C2 L2", "provider_label": "Microsoft Planetary Computer", "sensor_type": "Optical multispectral (TM / ETM+ / OLI)",
        "coverage": "Global land, 1982 onwards", "auth": "None",
        "status": "implemented", "status_note": "Offline tests and live catalogue check; a full analysis with real images has not been repeated since v0.5.0.",
    },
    "sentinel-2-l2a-cdse": {
        "short": "Sentinel-2 L2A (Copernicus)", "provider_label": "Copernicus Data Space Ecosystem", "sensor_type": "Optical multispectral (MSI)",
        "coverage": "Global land", "auth": "Catalogue search: none. Pixel reads: free CDSE S3 keys in the backend .env.",
        "status": "implemented", "status_note": "Verified with real images in December 2026, using Copernicus keys.",
    },
}

SENSOR_DETAILS["sentinel-2-l2a-aws"] = {
    "short": "Sentinel-2 L2A (AWS)", "provider_label": "AWS Open Data (Element 84 archive)", "sensor_type": "Optical multispectral (MSI)",
    "coverage": "Global land, 2017 onwards", "auth": "None",
    "status": "implemented", "status_note": "The default. Tested with real images in the four study regions.",
}

GLOSSARY_KEYS_FOR_UI = ["roi", "observation", "detection", "event", "ndvi", "ndwi", "mndwi", "ndbi", "threshold", "clear_fraction"]


def sensors() -> list[dict]:
    out = []
    for key, p in sorted(PROFILES.items(), key=lambda kv: kv[0] != "sentinel-2-l2a-aws"):  # default first
        d = SENSOR_DETAILS.get(key, {})
        out.append({
            "key": key, "display_name": p.display_name, "provider": p.provider, "collection": p.collection,
            "platform": p.platform_hint, "native_resolution_m": p.native_resolution_m,
            "bands": [{"role": r, "asset": a, "resolution_m": p.band_resolution_m.get(r)} for r, a in p.band_assets.items()],
            "mask_method": p.mask_method, "access": p.access, "license": p.license, "notes": list(p.notes),
            "supported_indices": p.supported_indices, **d,
        })
    return out


def indices() -> list[dict]:
    out = []
    for key, d in INDEX_DEFINITIONS.items():
        a, b = d["bands"]
        vmin, vmax, cmap = INDEX_DISPLAY.get(key, (-1, 1, "viridis"))
        out.append({"key": key, "label": d["label"], "description": d["description"], "bands": [a, b],
                    "formula": f"({a.upper()} − {b.upper()}) / ({a.upper()} + {b.upper()})",
                    "decrease_signal": d["decrease"], "increase_signal": d["increase"],
                    "decrease_label": SIGNAL_LABELS.get(d["decrease"]), "increase_label": SIGNAL_LABELS.get(d["increase"]),
                    "display_range": [vmin, vmax], "colormap": cmap})
    return out


def defaults() -> dict:
    p = InvestigationParams("ROI", {}, None, None)  # type: ignore[arg-type]
    d = {f.name: getattr(p, f.name) for f in fields(p) if f.name not in ("roi_name", "geometry", "start", "end")}
    d["moderate_threshold"] = None
    d["sensor"] = "sentinel-2-l2a-aws"
    d["palette"] = DEFAULT_PALETTE
    d["association"] = asdict(AssociationConfig())
    return d


def meta() -> dict:
    return {
        "presets": [{"name": n, "bbox": list(b)} for n, b in PRESETS.items()],
        "analysis_types": ANALYSIS_TYPES, "strategies": STRATEGIES, "pair_modes": PAIR_MODES,
        "sensors": sensors(), "indices": indices(), "signal_labels": SIGNAL_LABELS,
        "lifecycle_states": LIFECYCLE_STATES, "review_statuses": REVIEW_STATUSES,
        "allowed_transitions": {k: sorted(v) for k, v in ALLOWED_TRANSITIONS.items()},
        "palettes": {name: {k: "#%02x%02x%02x" % c for k, c in pal.items()} for name, pal in CHANGE_PALETTES.items()},
        "defaults": defaults(),
    }
