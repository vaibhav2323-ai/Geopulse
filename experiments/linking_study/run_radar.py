"""Does radar add sites, and can radar and optical patches of one site be linked? SMART regions, fitted on the other region groups.
usage: run_radar.py REPO COMBINED.pkl OUT.json"""

import sys, json, pickle, warnings

warnings.simplefilter("ignore")
sys.path.insert(0, sys.argv[1])
from concurrent.futures import ProcessPoolExecutor
import numpy as np
from shapely.geometry import shape
import run_linking as L
from areas import groups as near


def no_engine(j):
    """The two GeoPulse engines need hours for this many patches and do not answer the question; their rows are removed below."""
    return j[0], np.arange(len(j[1]["dets"]))


L.v_rules = no_engine

if __name__ == "__main__":
    M = pickle.load(open(sys.argv[2], "rb"))
    out = {}
    with ProcessPoolExecutor(4) as ex:
        B = dict(ex.map(L.prepare, M.items()))
        gm = near({a: np.mean([shape(d["geometry"]).centroid.coords[0] for d in M[a]["dets"]], 0) for a in M})
        found = {}
        for a, r in M.items():
            o, s = ({x for d in r["dets"] if d["sensor"] == k for x in d["objects"]} for k in (0, 1))
            known = [(i, st, ha) for i, st, ha in r["sites"] if st.startswith("positive")]
            found[a] = dict(
                sites=len(known),
                optical=len(o),
                radar=len(s),
                both=len(o & s),
                radar_only=len(s - o),
                optical_patches=sum(d["sensor"] == 0 for d in r["dets"]),
                radar_patches=sum(d["sensor"] for d in r["dets"]),
                optical_on_site=sum(d["sensor"] == 0 and bool(d["objects"]) for d in r["dets"]),
                radar_on_site=sum(d["sensor"] and bool(d["objects"]) for d in r["dets"]),
            )
        out["found"] = found
        print({k: sum(f[k] for f in found.values()) for k in next(iter(found.values()))})
        L.MODELS = {"trees, all, even, constrained": ("trees+even+mono", "all")}
        res = L.experiment(B, L.deal(gm), 4)
        pickle.dump(res, open(sys.argv[3].replace(".json", ".pkl"), "wb"))
        out["all pairs"] = L.report("SMART optical + radar", B, gm, res)
    # learned link against the better of the two distance rules, and pair scores by the sensors involved
    R = out["all pairs"]
    b = L.bootstrap(
        {m: R["per_area"][m] for m in ("centroid distance", "trees, all, even, constrained")},
        R["areas"],
        R["groups"],
        "centroid distance",
    )
    out["learned against centre distance"] = b["trees, all, even, constrained"]["assa_area"]
    print(out["learned against centre distance"])
    out["pairs"] = {}
    for m in ("outline distance", "centroid distance", "trees, all, even, constrained"):
        c = {k: np.zeros(3) for k in ("optical-optical", "radar-radar", "optical-radar")}
        for a in R["areas"]:
            r = B[a]
            q = r["q"][r["use"]]
            y = r["y"][r["use"]]
            g = np.asarray(res[0][m][a])
            w = g[q[:, 0]] == g[q[:, 1]]
            t = np.array([d["sensor"] for d in r["dets"]])
            u = t[q[:, 0]] + t[q[:, 1]]
            for k, n in (("optical-optical", 0), ("radar-radar", 2), ("optical-radar", 1)):
                e = u == n
                c[k] += [(w & y & e).sum(), (w & ~y & e).sum(), (~w & y & e).sum()]
        out["pairs"][m] = {
            k: dict(tp=int(v[0]), fp=int(v[1]), fn=int(v[2]), f1=float(2 * v[0] / max(2 * v[0] + v[1] + v[2], 1)))
            for k, v in c.items()
        }
        print(m, out["pairs"][m])
    for k in ("all pairs",):
        for part in ("total", "ci", "per_area", "labelled_only"):
            [out[k][part].pop(m, None) for m in ("version 0.6 rules", "version 1.0 engine")]
    json.dump(out, open(sys.argv[3], "w"), indent=1)
