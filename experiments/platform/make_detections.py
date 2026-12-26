"""Detections for the event-linking experiment: every AOI of a split, consecutive Sentinel-2 dates at least `gap` months apart,
CNN and index detector, each detection tagged with the human-labelled building IDs it touches."""

import sys, pickle, os
import numpy as np, torch
from cnn_data import *
from rasterio.transform import Affine
from rasterio.crs import CRS
from rasterio.features import rasterize
from shapely.geometry import shape
from shapely.ops import transform as T
from pyproj import Transformer
from terramind.raster_analysis import Grid
from terramind.mask_detections import detections_from_mask
from terramind.learned_model import SiameseUNet
import torch.nn.functional as F

torch.set_num_threads(int(os.environ.get("THREADS", "2")))
split, ckdir, out, gap = sys.argv[1], sys.argv[2], sys.argv[3], int(sys.argv[4])
import glob

nets = []
for f in sorted(glob.glob(f"{ckdir}/cnn_seed*.pt")):
    ck = torch.load(f, weights_only=True)
    n = SiameseUNet(width=ck["width"])
    n.load_state_dict(ck["state"])
    n.eval()
    nets.append((n, np.array(ck["mean"], "f4"), np.array(ck["std"], "f4"), ck["threshold"]))
THR = float(sys.argv[5]) if len(sys.argv) > 5 else float(np.mean([n[3] for n in nets]))


def prob(b, a):
    H, W = b.shape[1:]
    s = 0
    for n, m, sd, _ in nets:
        p = lambda x: F.pad(
            torch.from_numpy(((x.astype("f4") / 1e4) - m[:, None, None]) / sd[:, None, None])[None],
            (0, -W % 8, 0, -H % 8),
            mode="replicate",
        )
        with torch.no_grad():
            s = s + torch.sigmoid(n(p(b), p(a)))[0, :H, :W].numpy()
    return s / len(nets)


res = {}
for a in load(split):
    H, W = a.shape
    g = Grid(CRS.from_epsg(a.epsg), Affine(*a.transform), W, H, abs(a.transform[0] * a.transform[4]))
    inv = Transformer.from_crs(4326, a.epsg, always_xy=True)
    sel = [0]
    for i in range(1, len(a.m)):
        if a.m[i] - a.m[sel[-1]] >= gap:
            sel.append(i)
    dets = []
    for i, j in zip(sel, sel[1:]):
        v = a.V[i] & a.V[j]
        ref = lambda k: {
            "item_id": IDX[a.name]["scenes"][k]["item_id"],
            "date": a.dates[k],
            "collection": "sentinel-2-l2a",
            "platform": "",
            "cloud_cover_pct": 0,
        }
        P = prob(a.X[i], a.X[j])
        d = idx(a.X[i], a.X[j], "ndbi")
        dets += detections_from_mask(
            v & (P >= THR),
            P,
            g,
            category="new_construction_signal",
            direction="increase",
            detector="cnn-v1",
            index="cnn",
            threshold=THR,
            before=ref(i),
            after=ref(j),
            min_pixels=4,
            max_detections=400,
            score_fn=lambda m, n: m,
            score_method="cnn",
        )
        dets += detections_from_mask(
            v & (d >= 0.2),
            d,
            g,
            category="builtup_or_bare_increase_signal",
            direction="increase",
            detector="index-threshold-v1",
            index="ndbi",
            threshold=0.2,
            before=ref(i),
            after=ref(j),
            min_pixels=6,
            max_detections=400,
            score_fn=lambda m, n: min(1, m),
            score_method="index",
        )
    tr = Affine(*a.transform) * Affine.scale(1 / 5)
    for d in dets:  # building IDs first labelled inside the whole study window and under the detection
        G = T(inv.transform, shape(d["geometry"]))
        m = rasterize([(G, 1)], out_shape=a.sub.shape, transform=tr, dtype="uint8") > 0
        ids, c = np.unique(a.sub[m], return_counts=True)
        d["buildings"] = [
            int(k) for k, n in zip(ids, c) if k > 0 and n >= 4 and a.m[sel[0]] < a.first[k] <= a.m[sel[-1]]
        ]
    res[a.name] = dict(dets=dets, dates=[a.dates[k] for k in sel])
    print(
        a.name,
        len(sel),
        sum(d["index"] == "cnn" for d in dets),
        sum(d["index"] == "ndbi" for d in dets),
        sum(bool(d["buildings"]) for d in dets if d["index"] == "cnn"),
        flush=True,
    )
pickle.dump(dict(res=res, thr=THR, nets=len(nets)), open(out, "wb"))
