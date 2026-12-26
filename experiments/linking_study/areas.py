"""SpaceNet 7 areas on Sentinel-2: loading, labels, and geographic folds."""

import json
import os
import numpy as np

COVER = 0.25  # a 10 m pixel is new construction when new footprints cover at least this share of it
NEAR_KM = 250.0  # areas closer than this stay in the same fold


class Area:
    def __init__(self, root, name, meta):
        z = np.load(f"{root}/{name}.npz")
        self.name = name
        self.first = np.concatenate([[10**8], z["first"]])
        self.m = z["smonth"]
        self.transform, self.epsg = tuple(z["transform"]), int(z["epsg"])
        self.dates = [s["date"] for s in meta["scenes"]]
        # large arrays are unpacked once and memory-mapped, so that several training runs share them
        d = f"{root}/open/{name}"
        if not os.path.exists(f"{d}/done"):
            os.makedirs(d, exist_ok=True)
            H, W = z["X"].shape[2:]
            kind = np.uint16 if len(self.first) < 65536 else np.int32
            sub = z["sub"].astype(kind)
            np.save(f"{d}/X.npy", z["X"])
            np.save(f"{d}/V.npy", z["V"])
            np.save(f"{d}/sub.npy", sub)
            np.save(f"{d}/sub10.npy", sub.reshape(H, 5, W, 5).transpose(0, 2, 1, 3).reshape(H, W, 25))
            open(f"{d}/done", "w").close()
        if not os.path.exists(
            f"{d}/built.npy"
        ):  # per scene: how many of the 25 sub-pixels carry a footprint labelled by then
            f = self.first[np.load(f"{d}/sub10.npy")]
            np.save(f"{d}/built.npy", np.stack([(f <= m).sum(-1).astype(np.uint8) for m in self.m]))
        self.built = np.load(f"{d}/built.npy", mmap_mode="r")
        self.X, self.V, self.sub, self._sub10 = (
            np.load(f"{d}/{k}.npy", mmap_mode="r") for k in ("X", "V", "sub", "sub10")
        )
        self.shape = self.X.shape[2:]

    def coverage(self, i, j):
        """Share of each pixel covered by footprints first labelled after scene i and up to scene j."""
        return (np.asarray(self.built[j]) - np.asarray(self.built[i])) / 25

    def label(self, i, j, cover=COVER):
        return self.coverage(i, j) >= cover


def index(root):
    return {r["aoi"]: r for r in json.load(open(f"{root}/index.json")) if "scenes" in r}


def distance_km(a, b):
    p, q = np.radians(a), np.radians(b)
    h = np.sin((q[1] - p[1]) / 2) ** 2 + np.cos(p[1]) * np.cos(q[1]) * np.sin((q[0] - p[0]) / 2) ** 2
    return 6371 * 2 * np.arcsin(np.sqrt(h))


def groups(centres, near=NEAR_KM):
    """Single-linkage groups of places closer than `near` km."""
    names = sorted(centres)
    g = {n: n for n in names}
    for i, a in enumerate(names):
        for b in names[:i]:
            if g[a] != g[b] and distance_km(centres[a], centres[b]) < near:
                old, new = g[a], g[b]
                g = {k: (new if v == old else v) for k, v in g.items()}
    return g


def folds(root, k=5):
    """Whole groups are dealt to k folds, largest amount of new construction first, always to the lightest fold."""
    idx = index(root)
    centres = {a: ((r["bbox"][0] + r["bbox"][2]) / 2, (r["bbox"][1] + r["bbox"][3]) / 2) for a, r in idx.items()}
    g = groups(centres)
    amount = {}
    for a in idx:
        A = Area(root, a, idx[a])
        amount[a] = float(A.label(0, -1).sum())
    by = {}
    for a, q in g.items():
        by.setdefault(q, []).append(a)
    load, count, out = np.zeros(k), np.zeros(k), {}
    limit = int(np.ceil(len(idx) / k)) + 1
    for q in sorted(by, key=lambda q: -sum(amount[a] for a in by[q])):
        f = min(
            (f for f in range(k) if count[f] + len(by[q]) <= limit or count[f] == count.min()), key=lambda f: load[f]
        )
        for a in by[q]:
            out[a] = f
        load[f] += sum(amount[a] for a in by[q])
        count[f] += len(by[q])
    return {"fold": out, "group": g, "positives": amount, "centre": centres}
