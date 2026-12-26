"""Radar patches for the SMART regions and a combined optical + radar detection file.
Each combination of date step and sensor counts as its own observation, so optical and radar patches of the same dates can be linked.
usage: detect_radar.py REPO OPTICAL.pkl S1_DIR S2_DIR ANNOTATIONS OUT.pkl"""

import sys, json, os, pickle, copy

sys.path.insert(0, sys.argv[1])
import numpy as np
from rasterio.crs import CRS
from rasterio.features import geometry_mask
from rasterio.transform import Affine
from shapely.geometry import shape
from shapely.ops import transform as reproject
from pyproj import Transformer
from terramind.raster_analysis import Grid
from terramind.mask_detections import detections_from_mask

DB, MIN_PIXELS, UNCLEAR_M = 3.0, 6, 20.0

if __name__ == "__main__":
    opt, s1, s2, ann, out = sys.argv[2:7]
    O = pickle.load(open(opt, "rb"))
    res = {}
    for a, r in O.items():
        if not os.path.exists(f"{s1}/{a}.npz"):
            continue
        meta = json.load(open(f"{s2}/{a}.json"))
        tr = tuple(meta["transform"])
        vv = np.load(f"{s1}/{a}.npz")["vv"].astype("f4")
        z = np.load(f"{s2}/{a}.npz")
        dates = [s["date"] for s in meta["scenes"]]
        X = z["X"]
        grid = Grid(CRS.from_epsg(meta["epsg"]), Affine(*tr), vv.shape[2], vv.shape[1], abs(tr[0] * tr[4]))
        utm = Transformer.from_crs(4326, meta["epsg"], always_xy=True)
        D = copy.deepcopy(r["dets"])
        for d in D:
            d["sensor"], d["interval"], d["step"] = 0, d["step"], d["step"] * 2
        geo = [
            (
                p["properties"]["site_id"],
                p["properties"]["status"],
                reproject(utm.transform, shape(p["geometry"])).buffer(0),
            )
            for p in json.load(open(f"{ann}/region_models/{a}.geojson"))["features"]
            if p["properties"]["type"] != "region"
        ]
        cover = np.asarray(X[0].any(0))
        for k in range(len(r["dates"]) - 1):
            diff = vv[k + 1] - vv[k]
            ok = np.isfinite(diff) & cover
            if ok.mean() < 0.3:
                continue
            ref = lambda q: {
                "item_id": "",
                "date": r["dates"][q],
                "collection": "sentinel-1-grd",
                "platform": "",
                "cloud_cover_pct": 0,
            }
            i, j = dates.index(r["dates"][k]), dates.index(r["dates"][k + 1])
            R = detections_from_mask(
                ok & (np.nan_to_num(diff) >= DB),
                np.nan_to_num(diff),
                grid,
                category="radar_increase_signal",
                direction="increase",
                detector="sar",
                index="sar",
                threshold=DB,
                before=ref(k),
                after=ref(k + 1),
                min_pixels=MIN_PIXELS,
                max_detections=3000,
                score_fn=lambda m, n: min(1, m / 6),
                score_method="sar",
            )
            for d in R:
                g = reproject(utm.transform, shape(d["geometry"]))
                x0, y0, x1, y1 = g.bounds
                c0, r0 = max(0, int((x0 - tr[2]) / tr[0]) - 1), max(0, int((y1 - tr[5]) / tr[4]) - 1)
                w = (slice(r0, int((y0 - tr[5]) / tr[4]) + 2), slice(c0, int((x1 - tr[2]) / tr[0]) + 2))
                sub = X[i][(slice(None),) + w]
                m = geometry_mask(
                    [g], out_shape=sub.shape[1:], transform=Affine(*tr) * Affine.translation(c0, r0), invert=True
                )
                if not m.any():
                    m[:] = True
                hit = [(s, st) for s, st, q in geo if q.intersects(g) and q.intersection(g).area >= 100]
                d.update(
                    utm=g,
                    sensor=1,
                    interval=k,
                    step=2 * k + 1,
                    before_mean=sub[:, m].mean(1) / 1e4,
                    after_mean=X[j][(slice(None),) + w][:, m].mean(1) / 1e4,
                    objects=[s for s, st in hit if st.startswith("positive")],
                    other=[st for s, st in hit if not st.startswith("positive")],
                )
                d["unclear"] = not d["objects"] and (
                    "ignore" in d["other"]
                    or any(st.startswith("positive") and q.distance(g) <= UNCLEAR_M for s, st, q in geo)
                )
            D += R
        res[a] = dict(r, dets=D)
        print(
            a,
            sum(d["sensor"] == 0 for d in D),
            "optical",
            sum(d["sensor"] for d in D),
            "radar",
            sum(d["sensor"] and bool(d["objects"]) for d in D),
            "radar on sites",
            flush=True,
        )
    pickle.dump(res, open(out, "wb"))
