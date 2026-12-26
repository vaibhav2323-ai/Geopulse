import json, numpy as np
from paths import SN7_S2 as D

SP = json.load(open(f"{D}/split.json"))
IDX = {x["aoi"]: x for x in json.load(open(f"{D}/index.json"))}
COV = 0.25  # a 10 m pixel is "new construction" when new footprints cover at least this share of it


class AOI:
    def __init__(s, a):
        z = np.load(f"{D}/{a}.npz")
        s.name = a
        s.X = z["X"]
        s.V = z["V"]
        s.m = z["smonth"]
        s.sub = z["sub"].astype(np.int32)
        s.first = np.concatenate([[10**8], z["first"]])
        s.last = np.concatenate([[-1], z["last"]])
        s.transform = z["transform"]
        s.epsg = int(z["epsg"])
        s.dates = [c["date"] for c in IDX[a]["scenes"]]
        H, W = s.X.shape[2:]
        s.shape = (H, W)
        s.fsub = s.first[s.sub].reshape(H, 5, W, 5).transpose(0, 2, 1, 3).reshape(H, W, 25)

    def label(s, i, j, cov=COV):
        """share of each pixel covered by footprints first labelled after scene i and up to scene j"""
        c = ((s.fsub > s.m[i]) & (s.fsub <= s.m[j])).mean(-1)
        return c >= cov


def load(split):
    return [AOI(a) for a in sorted(SP["split"]) if SP["split"][a] == split]


def idx(b, a, name):
    B = {"blue": 0, "green": 1, "red": 2, "nir": 3, "swir16": 4}
    p = {"ndvi": ("nir", "red"), "ndbi": ("swir16", "nir"), "mndwi": ("green", "swir16")}[name]
    f = lambda x: (x[B[p[0]]].astype("f4") - x[B[p[1]]]) / np.maximum(x[B[p[0]]].astype("f4") + x[B[p[1]]], 1)
    return f(a) - f(b)
