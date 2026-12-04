"""Health, status, study areas, sensors, indices, legends, palettes and place search."""
from __future__ import annotations

from functools import lru_cache

import numpy as np
from fastapi import APIRouter, HTTPException, Query

from terramind import __version__, event_store
from terramind import copernicus_service as cdse
from terramind.comparison import CHANGE_PALETTES, DEFAULT_PALETTE, DIFFERENCE_STOPS, INTENSITY_STOPS, palette_hex
from terramind.legends import INDEX_COLORS, INDEX_HELP, TIPS, change_legend_html, index_help
from terramind.sensors import INDEX_DEFINITIONS, SIGNAL_LABELS, STAC_PROFILES
from terramind.visualization import INDEX_DISPLAY

from ..common import study_areas
from ..geocode import forward_search, reverse
from ..state import get_state

router = APIRouter(tags=["meta"])


@router.get("/health")
def health() -> dict:
    return {"status": "ok", "version": __version__}


@router.get("/status")
def status() -> dict:
    st = get_state()
    cs = cdse.credential_status()
    return {
        "software_version": __version__,
        "database": {"path": str(event_store.DB_PATH), "separate_from_original": True},
        "providers": [
            {"id": "pc-s2", "name": "Planetary Computer STAC · Sentinel-2 L2A", "status": "implemented",
             "detail": "multi-date search, de-duplication, SCL masking, baseline-04.00 offset correction"},
            {"id": "pc-landsat", "name": "Planetary Computer STAC · Landsat C2 L2", "status": "implemented",
             "detail": "QA_PIXEL masking, scale/offset; Landsat-7 SLC-off flagged"},
            {"id": "io-lulc", "name": "Impact Observatory annual land cover", "status": "implemented",
             "detail": "context composition for area and changes (2017–2023)"},
            {"id": "ohsome", "name": "ohsome API v2 (OSM history)", "status": "implemented" if st.settings.core.ohsome_enabled else "needs_key",
             "detail": "mapped road-length series" + ("" if st.settings.core.ohsome_enabled else "; set OHSOME_API_KEY in api/.env")},
            {"id": "cdse-s2", "name": "Copernicus Data Space · Sentinel-2 L2A", "status": "implemented",
             "detail": f"public search; pixel reads with S3 keys ({'set' if cs['s3_keys'] else 'not set'}); "
                       f"product download with account ({'set' if cs['account'] else 'not set'})"},
            {"id": "cdse-s1", "name": "Copernicus Data Space · Sentinel-1 GRD", "status": "partial",
             "detail": "catalogue search only; SAR analysis pending"},
            {"id": "nisar", "name": "NISAR radar", "status": "planned", "detail": ""},
            {"id": "future", "name": "Evidence RAG, Neo4j, agents, forecasting", "status": "planned",
             "detail": "event schema already reserves fields"},
        ],
        "copernicus_credentials": cs,
        "run_cache": {"size": st.settings.run_cache_size, "in_memory": st.jobs.results.keys(),
                      "note": "Completed runs are kept in memory only; an API restart or eviction requires re-running."},
    }


@router.get("/study-areas")
def get_study_areas() -> dict:
    return study_areas()


@router.get("/sensors")
def sensors() -> list[dict]:
    return [{"key": p.key, "name": p.display_name, "provider": p.provider, "collection": p.collection,
             "native_resolution_m": p.native_resolution_m, "supported_indices": list(p.supported_indices),
             "mask_method": p.mask_method, "notes": list(getattr(p, "notes", []) or [])} for p in STAC_PROFILES.values()]


@lru_cache(maxsize=8)
def _ramp_stops(cmap_name: str, n: int = 9) -> list[str]:
    from matplotlib import colormaps

    cmap = colormaps[cmap_name]
    return ["#{:02x}{:02x}{:02x}".format(*(int(c * 255) for c in cmap(t)[:3])) for t in np.linspace(0, 1, n)]


@router.get("/indices")
def indices() -> list[dict]:
    out = []
    for key, d in INDEX_DEFINITIONS.items():
        vmin, vmax, cmap = INDEX_DISPLAY.get(key, (-1.0, 1.0, "viridis"))
        out.append({"key": key, "label": d["label"], "description": d["description"], "bands": list(d["bands"]),
                    "decrease_signal": d["decrease"], "increase_signal": d["increase"],
                    "decrease_label": SIGNAL_LABELS.get(d["decrease"]), "increase_label": SIGNAL_LABELS.get(d["increase"]),
                    "help": INDEX_HELP.get(key, {}), "help_text": index_help(key), "series_colour": INDEX_COLORS.get(d["label"].split()[0]),
                    "display": {"min": vmin, "max": vmax, "colormap": cmap, "stops": _ramp_stops(cmap), "unit": "index value (unitless, −1 to 1)"}})
    return out


@router.get("/legends")
def legends() -> dict:
    """Legend definitions shared with the Streamlit app (`legends.py`, `comparison.py`, `visualization.py`)."""
    to_hex = lambda c: "#{:02x}{:02x}{:02x}".format(*c)  # noqa: E731
    # Event-category colours are defined once, in results_view.py (same values as app.py); imported lazily.
    from terramind.results_view import CATEGORY_COLORS

    return {
        "category_colours": dict(CATEGORY_COLORS),
        "palettes": {name: palette_hex(name) for name in CHANGE_PALETTES}, "default_palette": DEFAULT_PALETTE,
        "intensity_stops": [to_hex(c) for c in INTENSITY_STOPS], "difference_stops": [to_hex(c) for c in DIFFERENCE_STOPS],
        "tips": TIPS, "signal_labels": SIGNAL_LABELS,
        "class_names": {"decrease": "Decreased", "increase": "Increased", "moderate": "Moderate change", "unchanged": "Stable",
                        "not_comparable": "No data (cloud / shadow / missing)"},
    }


@router.get("/legends/change")
def change_legend(index: str = "ndvi", threshold: float = Query(0.2, gt=0, le=1), moderate: float | None = None,
                  palette: str | None = None, show_unchanged: bool = False, period: str = "") -> dict:
    from ..runview import palette_name

    if index not in INDEX_DEFINITIONS:
        raise HTTPException(404, f"Unknown index {index}")
    pal = palette_hex(palette_name(palette))
    return {"palette": pal, "html": change_legend_html(pal, index=index, threshold=threshold, moderate_threshold=moderate,
                                                       show_unchanged=show_unchanged, period=period or None)}


@router.get("/geocode/search")
def geocode_search(q: str = Query(..., min_length=2, max_length=200), limit: int = Query(6, ge=1, le=10)) -> dict:
    return forward_search(q, limit)


@router.get("/geocode/reverse")
def geocode_reverse(lat: float = Query(..., ge=-90, le=90), lon: float = Query(..., ge=-180, le=180)) -> dict:
    return reverse(lat, lon)
