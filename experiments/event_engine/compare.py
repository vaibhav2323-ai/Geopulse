"""Compare the linking methods of the app itself (terramind.event_engine.process_detections) on labelled development areas.

  python compare.py DATA.pkl --methods distance:building:5 confidence rules geometry:building:5:0.45 [--out results.json]

DATA.pkl is one of the files of the linking study (area -> detections with the objects they touch). Use development areas to choose
settings. Files of final-test areas are refused unless --frozen is given, which allows exactly one method list and no tuning.
A method is NAME[:place[:metres[:least geometry score]]], with "+merge" added for automatic merging.
"""
import argparse
import copy
import json
import pickle
import sys
import time
from multiprocessing import Pool
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "experiments" / "linking_study")]
SKIP = {"utm", "before_mean", "after_mean", "objects", "other", "step", "unclear"}


def config(text):
    from terramind.event_engine import AssociationConfig

    merge = text.endswith("+merge")
    p = text.removesuffix("+merge").split(":")
    k = dict(method=p[0])
    if merge:
        k["auto_merge"] = True
    if len(p) > 1:
        k["place"] = p[1]
    if len(p) > 2:
        k["distance_m"] = {"new_construction_signal": float(p[2])}
    if len(p) > 3:
        k["min_geometry_score"] = float(p[3])
    return AssociationConfig(**k)


def one(job):
    import numpy as np
    from linking import score, truth_matrix
    from terramind.event_engine import process_detections

    area, rec, text = job
    dets = copy.deepcopy([{k: v for k, v in d.items() if k not in SKIP} for d in rec["dets"]])
    for d in dets:      # the prepared files carry no image names; without them the same outline on two dates counts as the same image pair
        for role in ("before", "after"):
            d[role]["item_id"] = d[role]["item_id"] or d[role]["date"]
    t = time.process_time()
    res = process_detections(dets, [], roi_id=None, roi_name="x", provenance={"run_id": "r"}, cfg=config(text))
    used = time.process_time() - t
    home = {d["detection_id"]: e["event_id"] for e in res["events"].values() if e["lifecycle_state"] != "resolved" for d in e["detection_records"]}
    ids = {e: i for i, e in enumerate(sorted(set(home.values())))}
    label = np.array([ids[home[d["detection_id"]]] if d["detection_id"] in home else len(ids) + i for i, d in enumerate(rec["dets"])], int)
    truth = truth_matrix(rec["dets"])
    return text, area, score(rec["dets"], label, truth), used, len(dets), continuity(label, truth)


def continuity(label, truth):
    """Per place seen on two or more dates: share of its detections in the event that holds most of them. Per event with a labelled place:
    share of its detections that belong to its main place."""
    import numpy as np

    L, M, _, _, off, step, _ = truth
    own = label[L]
    kept = [float(np.unique(own[k], return_counts=True)[1].max() / len(k)) for o in range(M.shape[1]) if len(np.unique(step[k := np.flatnonzero(M[:, o])])) > 1]
    beside = np.bincount(label[off], minlength=int(label.max()) + 1) if len(off) else np.zeros(int(label.max()) + 1)
    pure = [float(M[k := np.flatnonzero(own == e)].sum(0).max() / (len(k) + beside[e])) for e in np.unique(own)]
    return kept, pure


def main():
    from linking import rates

    a = argparse.ArgumentParser()
    a.add_argument("data")
    a.add_argument("--methods", nargs="+", required=True)
    a.add_argument("--out")
    a.add_argument("--max", type=int, default=10**9, help="leave out areas with more detections than this")
    a.add_argument("--frozen", action="store_true")
    o = a.parse_args()
    if {"final", "unseen"} & set(Path(o.data).stem.split("_")) and not o.frozen:
        raise SystemExit("These are final-test areas. Settings must not be chosen on them.")
    data = {k: v for k, v in pickle.load(open(o.data, "rb")).items() if len(v["dets"]) <= o.max}
    jobs = sorted(((k, v, m) for m in o.methods for k, v in data.items()), key=lambda j: -len(j[1]["dets"]))
    rows = {m: {} for m in o.methods}
    spent = {m: [0.0, 0] for m in o.methods}
    more = {m: ([], []) for m in o.methods}
    with Pool(4) as pool:
        for m, area, r, used, n, (kept, pure) in pool.imap_unordered(one, jobs):
            if r:
                rows[m][area] = r
                more[m][0].extend(kept)
                more[m][1].extend(pure)
            spent[m][0] += used
            spent[m][1] += n
    table = {}
    for m in o.methods:
        x = rates(list(rows[m].values()))
        x |= {"continuity": sum(more[m][0]) / max(1, len(more[m][0])), "purity": sum(more[m][1]) / max(1, len(more[m][1]))}
        table[m] = {**x, "per_area": rows[m], "areas": len(rows[m]), "ms_per_detection": 1000 * spent[m][0] / spent[m][1]}
        print(f"{m:34s} accuracy {x['assa_area']:.3f}  pooled {x['assa']:.3f}  fragmented {x['split']:.3f}  mixed {x['mixed']:.3f}  "
              f"continuity {x['continuity']:.3f}  purity {x['purity']:.3f}  {table[m]['ms_per_detection']:.2f} ms/detection", flush=True)
    if o.out:
        Path(o.out).write_text(json.dumps({"data": Path(o.data).name, "areas": len(data), "detections": sum(len(v["dets"]) for v in data.values()), "methods": table}, indent=1))


if __name__ == "__main__":
    main()
