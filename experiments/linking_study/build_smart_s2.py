"""Sentinel-2 stacks for the IARPA SMART regions (independent, human-labelled construction sites).

For every region: one clear scene per quarter between 2018-01 and 2021-08, five bands on a 10 m UTM grid, a clear-pixel mask,
and the site polygons with their status. usage: build_smart_s2.py REPO SMART_ANNOTATIONS OUT_DIR [REGION ...]"""

import sys, os, json, glob, time

sys.path.insert(0, sys.argv[1])
ANN, OUT = sys.argv[2], sys.argv[3]
from datetime import date
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
import numpy as np
from terramind import aws_service
from terramind.raster_analysis import make_grid, read_reflectance, clear_mask
from terramind.sensors import SENTINEL2_L2A_AWS as P
from terramind.stac_service import search_observations, observation_to_item

ROLES = ["blue", "green", "red", "nir", "swir16"]
START, END, MIN_CLEAR, TRIES = date(2018, 1, 1), date(2021, 8, 31), 0.90, 6


def run(region):
    t0 = time.time()
    try:
        if os.path.exists(f"{OUT}/{region}.npz"):
            return json.load(open(f"{OUT}/{region}.json"))
        feats = json.load(open(f"{ANN}/region_models/{region}.geojson"))["features"]
        roi = next(f["geometry"] for f in feats if f["properties"]["type"] == "region")
        grid = make_grid(roi, 10.0, max_dimension=5000)
        found = search_observations(
            aws_service.AwsCatalog(workers=16), roi, START, END, profile=P, max_cloud=40, max_items=5000
        )
        obs = [o for o in found["observations"] if (o.roi_coverage_pct or 0) >= 99.0]
        share = 1.0
        if (
            len(obs) < 40
        ):  # the region crosses a tile edge: keep the one tile that covers most of it, the rest stays masked
            tile = lambda o: o.item_id.split("_")[1]
            cover = {}
            for o in found["observations"]:
                cover.setdefault(tile(o), []).append(o.roi_coverage_pct or 0)
            top = max(cover, key=lambda k: np.quantile(cover[k], 0.9))
            full = np.quantile(cover[top], 0.9)
            obs = [o for o in found["observations"] if tile(o) == top and (o.roi_coverage_pct or 0) >= full - 1]
            it = observation_to_item(min(obs, key=lambda o: o.cloud_cover_pct))
            share = float(clear_mask(it, grid, P)[0].mean())  # what the tile can cover at best
        quarters = {}
        for o in obs:
            d = date.fromisoformat(o.date)
            quarters.setdefault((d.year, (d.month - 1) // 3), []).append(o)

        def best(cands):
            for o in sorted(cands, key=lambda o: o.cloud_cover_pct)[:TRIES]:
                try:
                    it = observation_to_item(o)
                    c, _ = clear_mask(it, grid, P)
                    if c.mean() < MIN_CLEAR * share:
                        continue
                    b = np.stack([read_reflectance(it, r, grid, P) for r in ROLES])
                    v = c & np.isfinite(b).all(0)
                    if v.mean() >= MIN_CLEAR * share:
                        return o, np.clip(np.nan_to_num(b) * 10000, 0, 20000).astype(np.uint16), v
                except Exception as ex:
                    print(region, o.item_id, type(ex).__name__, str(ex)[:80], flush=True)

        with ThreadPoolExecutor(2) as ex:
            got = [r for r in ex.map(best, [quarters[k] for k in sorted(quarters)]) if r]
        if len(got) < 3:
            return {"region": region, "error": f"only {len(got)} clear scenes of {len(obs)}"}
        meta = {
            "region": region,
            "epsg": grid.crs.to_epsg(),
            "transform": list(grid.transform)[:6],
            "shape": [grid.height, grid.width],
            "candidates": len(obs),
            "covered": float(share),
            "scenes": [{"item_id": o.item_id, "date": o.date, "clear": float(v.mean())} for o, _, v in got],
            "sec": round(time.time() - t0),
        }
        np.savez_compressed(f"{OUT}/{region}.npz", X=np.stack([b for _, b, _ in got]), V=np.stack([v for *_, v in got]))
        json.dump(meta, open(f"{OUT}/{region}.json", "w"), indent=1)
        return meta
    except Exception as ex:
        return {"region": region, "error": f"{type(ex).__name__}: {ex}"}


if __name__ == "__main__":
    os.makedirs(OUT, exist_ok=True)
    regions = sys.argv[4:] or sorted(os.path.basename(f)[:-8] for f in glob.glob(f"{ANN}/region_models/*.geojson"))
    with ProcessPoolExecutor(2) as ex:
        for r in ex.map(run, regions):
            print(r["region"], r.get("error") or (len(r["scenes"]), r["shape"], r["sec"]), flush=True)
