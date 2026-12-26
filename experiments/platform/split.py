"""Fixed geographic split: AOIs closer than ~250 km stay together, groups are balanced by amount of new construction."""

import json, numpy as np
from paths import SN7_S2 as D

r = [x for x in json.load(open(f"{D}/index.json")) if "scenes" in x]
a = [x["aoi"] for x in r]
xy = np.array([[(x["bbox"][0] + x["bbox"][2]) / 2, (x["bbox"][1] + x["bbox"][3]) / 2] for x in r])
g = list(range(len(a)))
for i in range(len(a)):
    for j in range(i):
        d = np.hypot((xy[i, 0] - xy[j, 0]) * 111 * np.cos(np.radians(xy[i, 1])), (xy[i, 1] - xy[j, 1]) * 111)
        if d < 250:
            gi, gj = g[i], g[j]
            g = [gj if k == gi else k for k in g]
amt = []
for x in a:
    z = np.load(f"{D}/{x}.npz")
    fm = np.concatenate([[10**8], z["first"]])
    m = z["smonth"]
    amt.append(float(((fm[z["sub"]] > m[0]) & (fm[z["sub"]] <= m[-1])).mean()))
G = {}
for i, k in enumerate(g):
    G.setdefault(k, []).append(i)
order = sorted(G.values(), key=lambda ix: -sum(amt[i] for i in ix))
out = {}
pat = [
    "train",
    "test",
    "train",
    "val",
    "train",
    "train",
    "test",
    "train",
    "train",
    "val",
    "train",
    "test",
]  # systematic by rank, no result was looked at
for n, ix in enumerate(order):
    for i in ix:
        out[a[i]] = pat[n % len(pat)]
json.dump(
    {
        "split": out,
        "group": {a[i]: int(g[i]) for i in range(len(a))},
        "new_fraction": dict(zip(a, amt)),
        "center": {a[i]: xy[i].tolist() for i in range(len(a))},
    },
    open(f"{D}/split.json", "w"),
    indent=1,
)
import collections

print(collections.Counter(out.values()), len(G))
for s in ("train", "val", "test"):
    print(s, round(sum(amt[i] for i in range(len(a)) if out[a[i]] == s), 4))
