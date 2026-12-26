"""Change detections for linking: network patches between consecutive dates, with geometry, spectra and the labelled objects they touch.
usage: detect.py REPO sn7 DATA FOLDS.json NETS OUT.pkl  |  detect.py REPO smart DATA ANNOTATIONS NETS OUT.pkl"""

import sys, json, glob, os, pickle, time

sys.path.insert(0, sys.argv[1])
import numpy as np, torch
import torch.nn.functional as F
from rasterio.crs import CRS
from rasterio.features import rasterize, geometry_mask
from rasterio.transform import Affine
from shapely.geometry import shape
from shapely.ops import transform as reproject
from pyproj import Transformer
from terramind.raster_analysis import Grid
from terramind.mask_detections import detections_from_mask
from terramind.learned_model import SiameseUNet

GAP, MIN_PIXELS, MAX_PATCHES = 4, 4, 2000
UNCLEAR_M = 20.0  # a patch this close to an object that it does not touch is neither on nor off it
TILE, PAD = 512, 32


def load_net(path):
    ck = torch.load(path, weights_only=True)
    n = SiameseUNet(width=ck["width"])
    n.load_state_dict(ck["state"])
    n.eval()
    return n, np.array(ck["mean"], "f4")[:, None, None], np.array(ck["std"], "f4")[:, None, None], ck["threshold"]


def probability(nets, b, a):
    """Mean probability of the networks, read in overlapping tiles so that large regions fit in memory."""
    H, W = b.shape[1:]
    out = np.zeros((H, W), "f4")
    for r in range(0, H, TILE):
        for c in range(0, W, TILE):
            r0, c0, r1, c1 = max(0, r - PAD), max(0, c - PAD), min(H, r + TILE + PAD), min(W, c + TILE + PAD)
            h, w = min(H, r + TILE) - r, min(W, c + TILE) - c
            for n, m, s, _ in nets:
                t = lambda x: F.pad(
                    torch.from_numpy((x[:, r0:r1, c0:c1].astype("f4") / 1e4 - m) / s)[None],
                    (0, -(c1 - c0) % 8, 0, -(r1 - r0) % 8),
                    mode="replicate",
                )
                with torch.no_grad():
                    p = torch.sigmoid(n(t(b), t(a)))[0].numpy()
                out[r : r + h, c : c + w] += p[r - r0 : r - r0 + h, c - c0 : c - c0 + w] / len(nets)
    return out


def months(d):
    return int(d[:4]) * 12 + int(d[5:7]) - 1


def patches(nets, X, V, dates, transform, epsg):
    grid = Grid(CRS.from_epsg(epsg), Affine(*transform), X.shape[3], X.shape[2], abs(transform[0] * transform[4]))
    utm = Transformer.from_crs(4326, epsg, always_xy=True)
    sel = [0]
    for i in range(1, len(dates)):
        if months(dates[i]) - months(dates[sel[-1]]) >= GAP:
            sel.append(i)
    thr, out = float(np.mean([n[3] for n in nets])), []
    for step, (i, j) in enumerate(zip(sel, sel[1:])):
        P, ok = probability(nets, X[i], X[j]), V[i] & V[j]
        ref = lambda k: {
            "item_id": "",
            "date": dates[k],
            "collection": "sentinel-2-l2a",
            "platform": "",
            "cloud_cover_pct": 0,
        }
        D = detections_from_mask(
            ok & (P >= thr),
            P,
            grid,
            category="new_construction_signal",
            direction="increase",
            detector="cnn",
            index="cnn",
            threshold=thr,
            before=ref(i),
            after=ref(j),
            min_pixels=MIN_PIXELS,
            max_detections=MAX_PATCHES,
            score_fn=lambda m, n: m,
            score_method="cnn",
        )
        for d in D:
            g = reproject(utm.transform, shape(d["geometry"]))
            x0, y0, x1, y1 = g.bounds
            c0, r0 = (
                max(0, int((x0 - transform[2]) / transform[0]) - 1),
                max(0, int((y1 - transform[5]) / transform[4]) - 1),
            )
            c1, r1 = int((x1 - transform[2]) / transform[0]) + 2, int((y0 - transform[5]) / transform[4]) + 2
            win = (slice(r0, r1), slice(c0, c1))
            sub = X[i][(slice(None),) + win]
            m = geometry_mask(
                [g], out_shape=sub.shape[1:], transform=Affine(*transform) * Affine.translation(c0, r0), invert=True
            )
            if not m.any():
                m[:] = True
            d.update(
                utm=g,
                step=step,
                before_mean=X[i][(slice(None),) + win][:, m].mean(1) / 1e4,
                after_mean=X[j][(slice(None),) + win][:, m].mean(1) / 1e4,
            )
        out += D
    return out, sel, thr


def run_sn7(data, folds_path, nets_dir):
    from areas import Area, index

    idx, fo, res = index(data), json.load(open(folds_path)), {}
    for a in sorted(fo["fold"]):
        A = Area(data, a, idx[a])
        nets = [load_net(f"{nets_dir}/fold{fo['fold'][a]}.pt")]
        dets, sel, thr = patches(nets, A.X, A.V, A.dates, A.transform, A.epsg)
        tr = Affine(*A.transform) * Affine.scale(1 / 5)
        lo, hi = A.m[sel[0]], A.m[sel[-1]]
        fx, fy = A.transform[0] / 5, A.transform[4] / 5
        for d in dets:
            x0, y0, x1, y1 = d["utm"].bounds
            c0, r0 = max(0, int((x0 - A.transform[2]) / fx) - 1), max(0, int((y1 - A.transform[5]) / fy) - 1)
            S = A.sub[r0 : int((y0 - A.transform[5]) / fy) + 2, c0 : int((x1 - A.transform[2]) / fx) + 2]
            m = (
                rasterize([(d["utm"], 1)], out_shape=S.shape, transform=tr * Affine.translation(c0, r0), dtype="uint8")
                > 0
            )
            ids, n = np.unique(S[m], return_counts=True)
            d["objects"] = [int(k) for k, q in zip(ids, n) if k > 0 and q >= 4 and lo < A.first[k] <= hi]
            pad = int(UNCLEAR_M / fx) + 1
            r1, c1 = max(0, r0 - pad), max(0, c0 - pad)
            S = A.sub[r1 : r0 + S.shape[0] + pad, c1 : c0 + S.shape[1] + pad]
            f = A.first[S]
            m = (
                rasterize(
                    [(d["utm"].buffer(UNCLEAR_M), 1)],
                    out_shape=S.shape,
                    transform=tr * Affine.translation(c1, r1),
                    dtype="uint8",
                )
                > 0
            )
            d["unclear"] = not d["objects"] and bool((m & (f > lo) & (f <= hi)).any())
        res[a] = dict(dets=dets, dates=[A.dates[k] for k in sel], group=fo["group"][a], fold=fo["fold"][a], thr=thr)
        report(a, res[a])
    return res


def run_smart(data, ann, nets_dir):
    nets, res = [load_net(p) for p in sorted(glob.glob(f"{nets_dir}/*.pt"))], {}
    for f in sorted(glob.glob(f"{data}/*.json")):
        meta = json.load(open(f))
        a = meta["region"]
        z = np.load(f"{data}/{a}.npz")
        dates = [s["date"] for s in meta["scenes"]]
        dets, sel, thr = patches(nets, z["X"], z["V"], dates, tuple(meta["transform"]), meta["epsg"])
        t = Transformer.from_crs(4326, meta["epsg"], always_xy=True)
        sites = [
            (
                p["properties"]["site_id"],
                p["properties"]["status"],
                reproject(t.transform, shape(p["geometry"])).buffer(0),
            )
            for p in json.load(open(f"{ann}/region_models/{a}.geojson"))["features"]
            if p["properties"]["type"] != "region"
        ]
        for d in dets:
            hit = [
                (s, st) for s, st, g in sites if g.intersects(d["utm"]) and g.intersection(d["utm"]).area >= 100
            ]  # at least one pixel inside the site
            d["objects"] = [s for s, st in hit if st.startswith("positive")]
            d["other"] = [st for s, st in hit if not st.startswith("positive")]
            d["unclear"] = not d["objects"] and (
                "ignore" in d["other"]
                or any(st.startswith("positive") and g.distance(d["utm"]) <= UNCLEAR_M for s, st, g in sites)
            )
        res[a] = dict(
            dets=dets,
            dates=[dates[k] for k in sel],
            group=None,
            thr=thr,
            sites=[(s, st, g.area / 1e4) for s, st, g in sites],
        )
        report(a, res[a])
    return res


def report(a, r):
    print(
        a,
        len(r["dates"]),
        "dates",
        len(r["dets"]),
        "patches",
        sum(bool(d["objects"]) for d in r["dets"]),
        "labelled",
        flush=True,
    )


if __name__ == "__main__":
    torch.set_num_threads(int(os.environ.get("THREADS", "4")))
    t0 = time.time()
    kind, data, extra, nets, out = sys.argv[2:7]
    pickle.dump({"sn7": run_sn7, "smart": run_smart}[kind](data, extra, nets), open(out, "wb"))
    print("seconds", round(time.time() - t0))
