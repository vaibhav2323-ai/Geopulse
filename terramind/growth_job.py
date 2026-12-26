"""Turn `growth_prediction.predict_region` into a stored result: amounts, map layers (GeoTIFF arrays) and plain statements."""
from __future__ import annotations

from typing import Any

import numpy as np

from .geo import area_km2
from . import landcover_forecast
from .growth_prediction import LAST_YEAR, WATER, load_region, predict_region, stable_built

LIMITS = [
    "Prediction, not observation: it continues the pattern of the past years and cannot foresee a new plan, law or project.",
    "It predicts the built-up class of the Impact Observatory annual land-cover map, which has its own errors, not surveyed buildings.",
    "Vertical growth, demolition and rebuilding on the same land are invisible to it.",
    "How much: tested on past years in 40 unseen places on six continents. It was closer than \"nothing changes\" in 30 of them, and the 80 % range held in 77 % of the tests. Where: tested in four study regions only, so the accuracy of the map elsewhere is unknown.",
]


def predict(geometry: dict, horizons: tuple[int, ...] = (1, 3, 5), *, cutoff: int = LAST_YEAR, max_km2: float = 5000.0, say=lambda m, f: None, reader=None, dem=None) -> dict[str, Any]:
    a = area_km2(geometry)
    if a > max_km2:
        raise ValueError(f"The area ({a:.0f} km²) is larger than the {max_km2:.0f} km² limit for one prediction.")
    if a < 0.05:
        raise ValueError("The area is too small for a prediction from 10 m land-cover maps.")
    say("Reading yearly land-cover maps, 2017 onwards", 0.1)
    data = load_region(geometry, resolution_m=20.0 if a < 1500 else 40.0, reader=reader, dem=dem)
    have = {y: float(np.isfinite(m).mean() and (m[data.roi] > 0).mean()) for y, m in data.maps.items()}
    if min(have.values()) < 0.5:
        raise RuntimeError("The yearly land-cover maps do not cover this area (it may be open sea or a polar region).")
    say("Learning from past growth and predicting", 0.5)
    res = predict_region(data, cutoff, tuple(sorted(set(horizons))))
    built = stable_built(data.maps, cutoff)
    ha = data.grid.pixel_area_m2 / 1e4
    roi_ha = float(data.roi.sum() * ha)
    out = {"model": res["model"], "cutoff_year": cutoff, "region_ha": round(roi_ha, 1), "cell_m": round(data.grid.resolution_m, 1),
           "history": [{"year": y, "built_ha": round(v, 1), "built_pct": round(100 * v / roi_ha, 2)} for y, v in zip(res["years"], res["built_ha"])],
           "source": "Impact Observatory / Esri 10 m Annual Land Cover (CC BY 4.0), AWS open data", "limits": LIMITS,
           "status": res["amount"]["status"], "reason": res["amount"].get("reason"), "horizons": [],
           "cover": landcover_forecast.outlook({y: m for y, m in data.maps.items() if y <= cutoff}, data.roi, ha, tuple(sorted(set(horizons))))}
    layers: dict[str, np.ndarray] = {"built_now": built[cutoff] & data.roi, "roi": data.roi, "water": (data.maps[cutoff] == WATER) & data.roi}
    now = res["built_ha"][-1]
    h_, w_ = data.roi.shape
    for h, r in res["horizons"].items():
        like = np.where(data.roi, r["likelihood"], np.nan).astype(np.float32)
        layers[f"likelihood_{h}"], layers[f"new_{h}"] = like, r["allocation"] & data.roi
        sect = []
        rows, cols = np.nonzero(data.roi)
        r0, r1, c0, c1 = rows.min(), rows.max() + 1, cols.min(), cols.max() + 1
        for i, ns in enumerate(("North", "Middle", "South")):
            for j, ew in enumerate(("west", "centre", "east")):
                sl = (slice(r0 + (r1 - r0) * i // 3, r0 + (r1 - r0) * (i + 1) // 3), slice(c0 + (c1 - c0) * j // 3, c0 + (c1 - c0) * (j + 1) // 3))
                sect.append({"sector": f"{ns} {ew}".replace("Middle centre", "Centre"), "new_ha": round(float(layers[f"new_{h}"][sl].sum() * ha), 2),
                             "mean_likelihood": round(float(np.nan_to_num(np.nanmean(like[sl]) if np.isfinite(like[sl]).any() else 0)), 4)})
        out["horizons"].append({"years_ahead": h, "year": r["year"], "built_ha": round(r["area_ha"], 1), "low_ha": round(r["low_ha"], 1), "high_ha": round(r["high_ha"], 1),
                                "change_ha": round(r["area_ha"] - now, 1), "change_pct": round(100 * (r["area_ha"] - now) / max(now, ha), 1),
                                "interval": "80 %", "tested_horizon": h <= 3, "training": r["training"], "sectors": sorted(sect, key=lambda s: -s["new_ha"])})
    return {"result": out, "layers": layers, "grid": data.grid}
