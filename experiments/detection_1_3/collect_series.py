"""Monthly Sentinel-2 series (NDVI, MNDWI) of 36 windows of 3 km, with the maps of other groups that describe them.
Hansen Global Forest Change 2023, ESA WorldCover 2021, JRC Global Surface Water 1984-2021. usage: collect_series.py OUT_FOLDER"""
from concurrent.futures import ProcessPoolExecutor
from datetime import date
import math
import multiprocessing
import os
from pathlib import Path
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import numpy as np

# name: (lon, lat, what was looked for, half). Half "dev" is used to choose the rule, "test" once at the end. Chosen from general knowledge of the places, alternating.
SITES = {
    "rondonia": (-63.20, -9.70, "forest", "dev"), "para": (-54.90, -7.40, "forest", "test"), "borneo": (113.30, -1.90, "forest", "dev"), "sumatra": (102.40, -0.70, "forest", "test"),
    "sweden": (16.30, 63.60, "forest", "dev"), "columbia": (-122.80, 53.60, "forest", "test"), "portugal": (-8.05, 40.05, "forest", "dev"), "oregon": (-123.20, 44.60, "forest", "test"),
    "congo": (24.60, 0.70, "forest", "dev"), "chile": (-72.70, -37.60, "forest", "test"), "latvia": (25.60, 57.30, "forest", "dev"), "georgia": (-82.40, 32.10, "forest", "test"),
    "punjab": (75.60, 30.60, "crop", "dev"), "iowa": (-93.60, 42.30, "crop", "test"), "maharashtra": (74.60, 19.30, "crop", "dev"), "france": (2.60, 48.20, "crop", "test"),
    "nile": (31.00, 30.90, "crop", "dev"), "ukraine": (32.50, 49.50, "crop", "test"), "henan": (114.50, 34.40, "crop", "dev"), "matogrosso": (-55.50, -12.60, "crop", "test"),
    "argentina": (-61.50, -33.50, "crop", "dev"), "wales": (148.00, -34.10, "crop", "test"), "kansas": (-99.50, 38.10, "crop", "dev"), "konya": (32.90, 37.60, "crop", "test"),
    "tonlesap": (104.10, 12.75, "water", "dev"), "sylhet": (91.10, 24.60, "water", "test"), "niger": (-4.20, 15.10, "water", "dev"), "mamiraua": (-65.10, -2.60, "water", "test"),
    "gerd": (35.08, 11.05, "water", "dev"), "brahmaputra": (89.70, 25.20, "water", "test"), "mead": (-114.38, 36.38, "water", "dev"), "sesan": (106.20, 13.65, "water", "test"),
    "kerala": (76.40, 9.55, "water", "dev"), "okavango": (22.85, -19.45, "water", "test"), "pantanal": (-57.30, -18.00, "water", "dev"), "xingu": (-51.95, -3.35, "water", "test"),
}


def ref_tiles(lon, lat):
    x, y = math.floor(lon / 10) * 10, math.ceil(lat / 10) * 10
    ns, ew = f"{abs(y):02d}{'N' if y >= 0 else 'S'}", f"{abs(x):03d}{'E' if x >= 0 else 'W'}"
    g = "https://storage.googleapis.com/"
    for k in ("lossyear", "treecover2000"):
        yield k, f"{g}earthenginepartners-hansen/GFC-2023-v1.11/Hansen_GFC-2023-v1.11_{k}_{ns}_{ew}.tif"
    for k in ("seasonality", "transitions"):
        yield k, f"{g}global-surface-water/downloads2021/{k}/{k}_{abs(x)}{'E' if x >= 0 else 'W'}_{abs(y)}{'N' if y >= 0 else 'S'}v1_4_2021.tif"
    a, b = math.floor(lon / 3) * 3, math.floor(lat / 3) * 3
    yield "worldcover", f"https://esa-worldcover.s3.eu-central-1.amazonaws.com/v200/2021/map/ESA_WorldCover_10m_2021_v200_{'N' if b >= 0 else 'S'}{abs(b):02d}{'E' if a >= 0 else 'W'}{abs(a):03d}_Map.tif"


def run(job):
    name, out = job
    p = Path(out) / f"{name}.npz"
    if p.exists():
        return name, "there"
    from rasterio.enums import Resampling

    from terramind.change_analysis import load_sequence
    from terramind.raster_analysis import make_grid, read_band
    from terramind.sensors import get_profile
    from terramind.stac_service import search_observations, select_observations
    from terramind.workflow import open_catalog_for
    lon, lat, kind, half = SITES[name]
    t, dy = time.time(), 1500 / 111_000
    dx = dy / math.cos(math.radians(lat))
    geo = {"type": "Polygon", "coordinates": [[[lon - dx, lat - dy], [lon + dx, lat - dy], [lon + dx, lat + dy], [lon - dx, lat + dy], [lon - dx, lat - dy]]]}
    try:
        prof = get_profile("sentinel-2-l2a-aws")
        grid = make_grid(geo, 20, 400)
        found = search_observations(open_catalog_for(prof), geo, date(2018, 6, 1), date(2023, 12, 31), profile=prof, max_cloud=60, max_items=4000)
        obs = select_observations(found["observations"], "best_per_month", 67)
        seq = load_sequence(obs, grid, prof, ("ndvi", "mndwi"), geo, min_clear_fraction=0.2, max_workers=8)
        S = [(o.date, seq["scenes"][o.item_id]) for o in seq["usable"]]
        ref, missing = {}, []
        for k, u in ref_tiles(lon, lat):
            try:
                ref[k] = read_band(u, grid, Resampling.nearest)
            except Exception as exc:
                missing.append(f"{k}: {str(exc)[:80]}")
        np.savez_compressed(p, dates=np.array([d for d, _ in S]), ndvi=np.stack([np.where(s["valid"], s["indices"]["ndvi"], np.nan) for _, s in S]).astype("f2"),
                            mndwi=np.stack([np.where(s["valid"], s["indices"]["mndwi"], np.nan) for _, s in S]).astype("f2"), **ref)
        return name, f"{len(S)} dates, {time.time() - t:.0f} s {missing or ''}"
    except Exception as exc:
        return name, f"FAILED {type(exc).__name__}: {str(exc)[:200]}"


if __name__ == "__main__":
    os.makedirs(sys.argv[1], exist_ok=True)
    with ProcessPoolExecutor(4, mp_context=multiprocessing.get_context("spawn")) as pool:
        for r in pool.map(run, [(n, sys.argv[1]) for n in SITES]):
            print(*r, flush=True)
