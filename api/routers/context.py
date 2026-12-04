"""Context layers: io-lulc land cover (Planetary Computer) and OSM road length (ohsome API v2)."""
from __future__ import annotations

from fastapi import APIRouter, HTTPException

from ..common import resolve_area
from ..schemas import LandcoverIn, RoadsIn
from ..state import get_state

router = APIRouter(prefix="/context", tags=["context"])


@router.post("/landcover")
def landcover(body: LandcoverIn) -> dict:
    from terramind.landcover_service import class_composition, find_item, read_landcover
    from terramind.raster_analysis import make_grid, roi_mask
    from terramind.stac_service import open_catalog

    _, geom = resolve_area(body.area)
    try:
        cat = open_catalog()
        g = make_grid(geom, 10.0, 800)
        msk = roi_mask(geom, g)
        comps, missing = {}, []
        for yr in dict.fromkeys((int(body.year_a), int(body.year_b))):
            item, y = find_item(cat, geom, yr)
            if item is None:
                missing.append(yr)
                continue
            comps[str(y)] = class_composition(read_landcover(item, g), msk, g.pixel_area_m2)
    except Exception as exc:
        raise HTTPException(502, f"Land-cover retrieval failed: {exc}") from exc
    return {"compositions": comps, "missing_years": missing,
            "source": "Impact Observatory / Esri 10 m annual LULC (2017–2023), CC-BY-4.0",
            "caveat": "Model output with its own errors, not ground truth."}


@router.post("/roads")
def roads(body: RoadsIn) -> dict:
    st = get_state()
    if not st.settings.core.ohsome_enabled:
        raise HTTPException(412, "The ohsome API v2 requires a free API key. Add OHSOME_API_KEY to api/.env and restart the API.")
    from terramind.ohsome_service import feature_length_series

    _, geom = resolve_area(body.area)
    try:
        res = feature_length_series(geom, body.start.replace(month=1, day=1), body.end, api_key=st.settings.core.ohsome_api_key,
                                    base_url=st.settings.core.ohsome_api_url)
    except Exception as exc:
        raise HTTPException(502, str(exc)) from exc
    return {**res, "caveat": "Mapped length reflects OSM editing history, not construction dates. © OpenStreetMap contributors (ODbL)."}
