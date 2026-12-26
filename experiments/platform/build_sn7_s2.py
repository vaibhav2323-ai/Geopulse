"""Pair SpaceNet 7 human-labelled, tracked building footprints with Sentinel-2 L2A observations.

For each SpaceNet 7 training AOI: search the AWS Sentinel-2 archive over the labelled months, keep the clearest scene per
two-month period, read five bands and the SCL mask on the 10 m analysis grid, and burn for every building the month it is
first and last labelled. Output: one .npz per AOI and index.json with the scene ids (provenance)."""

import sys, os, json, glob, re, time

sys.path.insert(0, sys.argv[1])
MATCH, OUT = sys.argv[2], sys.argv[3]
from datetime import date
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
import numpy as np
from pyproj import Transformer
from rasterio.features import rasterize
from rasterio.transform import Affine
from shapely.geometry import shape
from shapely.ops import transform as T
from terramind import aws_service
from terramind.raster_analysis import make_grid, read_reflectance, clear_mask
from terramind.sensors import SENTINEL2_L2A_AWS as P
from terramind.stac_service import search_observations, observation_to_item
from terramind.geo import bbox_to_polygon

W = 40075016.685578488 / 8192
ROLES = ["blue", "green", "red", "nir", "swir16"]
SS = 5  # supersampling for footprint coverage (2 m)


def mi(s):
    y, m = re.split(r"[_-]", s)[:2]
    return int(y) * 12 + int(m) - 1


def run(aoi):
    t0 = time.time()
    try:
        x, y = (int(v) for v in aoi.split("_")[1:3])
        files = sorted(glob.glob(f"{MATCH}/{aoi}/*.geojson"))
        months = [mi(os.path.basename(f)[:7]) for f in files]
        geoms, first, last = {}, {}, {}
        for f, m in zip(files, months):
            for ft in json.load(open(f))["features"]:
                i = ft["properties"]["Id"]
                if not ft.get("geometry"):
                    continue
                first.setdefault(i, m)
                last[i] = m
                geoms.setdefault(i, ft["geometry"])
        xmin = -20037508.342789244 + x * W
        allc = np.array([shape(g).centroid.coords[0] for g in list(geoms.values())[:500]])
        cy = float(np.median(allc[:, 1]))
        cand = [-20037508.342789244 + y * W, 20037508.342789244 - (y + 1) * W]
        ymin = min(cand, key=lambda c: abs(c + W / 2 - cy))
        t = Transformer.from_crs(3857, 4326, always_xy=True)
        w, s = t.transform(xmin, ymin)
        e, n = t.transform(xmin + W, ymin + W)
        roi = bbox_to_polygon(w, s, e, n)
        grid = make_grid(roi, 10.0)
        start = date(months[0] // 12, months[0] % 12 + 1, 1)
        end = date(months[-1] // 12, months[-1] % 12 + 1, 28)
        found = search_observations(
            aws_service.AwsCatalog(workers=16), roi, start, end, profile=P, max_cloud=60, max_items=5000
        )
        obs = [o for o in found["observations"] if (o.roi_coverage_pct or 0) >= 99.5]
        buckets = {}
        for o in obs:
            buckets.setdefault(mi(o.date) // 2, []).append(o)
        scenes, X, V = [], [], []

        def best(os_):
            for o in sorted(os_, key=lambda o: o.cloud_cover_pct)[:5]:
                try:
                    it = observation_to_item(o)
                    c, _ = clear_mask(it, grid, P)
                    if c.mean() < 0.95:
                        continue
                    b = np.stack([read_reflectance(it, r, grid, P) for r in ROLES])
                    v = c & np.isfinite(b).all(0)
                    if v.mean() < 0.95:
                        continue
                    return o, b, v
                except Exception as ex:
                    err = ex
            return None

        with ThreadPoolExecutor(4) as ex:
            for r in ex.map(best, [buckets[k] for k in sorted(buckets)]):
                if r:
                    o, b, v = r
                    scenes.append(
                        {
                            "item_id": o.item_id,
                            "date": o.date,
                            "month": mi(o.date),
                            "clear": float(v.mean()),
                            "cloud": o.cloud_cover_pct,
                        }
                    )
                    X.append(np.clip(np.nan_to_num(b) * 10000, 0, 20000).astype(np.uint16))
                    V.append(v)
        if len(X) < 2:
            return {"aoi": aoi, "error": f"only {len(X)} clear scenes of {len(obs)}"}
        t2 = Transformer.from_crs(3857, grid.crs, always_xy=True)
        ids = sorted(geoms)
        H, Wd = grid.height, grid.width
        tr = grid.transform * Affine.scale(1 / SS)
        proj = [T(t2.transform, shape(geoms[i])) for i in ids]
        fm, lm = np.array([first[i] for i in ids]), np.array([last[i] for i in ids])
        # building index per 2 m sub-pixel (0 = none)
        sub = rasterize(
            ((g, k + 1) for k, g in enumerate(proj) if g.is_valid and not g.is_empty),
            out_shape=(H * SS, Wd * SS),
            transform=tr,
            fill=0,
            dtype="int32",
        )
        np.savez_compressed(
            f"{OUT}/{aoi}.npz",
            X=np.stack(X),
            V=np.stack(V),
            sub=sub,
            first=fm,
            last=lm,
            months=np.array(months),
            smonth=np.array([s_["month"] for s_ in scenes]),
            transform=np.array(grid.transform)[:6],
            epsg=grid.crs.to_epsg(),
        )
        return {
            "aoi": aoi,
            "bbox": [w, s, e, n],
            "scenes": scenes,
            "label_months": [min(months), max(months)],
            "buildings": len(ids),
            "shape": [H, Wd],
            "sec": round(time.time() - t0, 1),
        }
    except Exception as ex:
        return {"aoi": aoi, "error": f"{type(ex).__name__}: {ex}"}


if __name__ == "__main__":
    aois = sorted(os.listdir(MATCH))
    os.makedirs(OUT, exist_ok=True)
    res = []
    with ProcessPoolExecutor(6) as ex:
        for r in ex.map(run, aois):
            res.append(r)
            print(r["aoi"], r.get("error") or (len(r["scenes"]), r["buildings"], r["sec"]), flush=True)
    json.dump(res, open(f"{OUT}/index.json", "w"), indent=1)
