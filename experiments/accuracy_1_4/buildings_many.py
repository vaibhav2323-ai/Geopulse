"""Several images per side for new buildings (PROTOCOL.md, section 2).
buildings_many.py choose       10 places: threshold for the present three networks with the mean features of up to three images per side
buildings_many.py test         15 places, counted once with that threshold"""
import json
import multiprocessing
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "detection_1_3")]
import buildings as B  # noqa: E402
import numpy as np  # noqa: E402

NETS = B.paths.DATA.parent / "cnn"


def scores(a, only=None):
    import torch
    from train_many import Many, predict

    torch.set_num_threads(1)
    R = lambda i: a.X[i].astype("f4") / 1e4
    k, p = min(3, len(a.m) // 2), 0
    for f in sorted(NETS.glob("cnn_seed*.pt")):
        c = torch.load(f, weights_only=True)
        net = Many(width=c["width"])
        net.load_state_dict(c["state"])
        net.eval()
        p = p + predict(net, a, list(range(k)), list(range(len(a.m) - k, len(a.m))), np.array(c["mean"], "f4"), np.array(c["std"], "f4")) / 3
    return {"now": B.net(R(0), R(-1)), "three": p}, {"now": 0, "three": 0}


def area(args):
    B.scores = scores
    return B.area(args)


if __name__ == "__main__":
    what = sys.argv[1]
    names = sorted(k for k, v in B.SP["split"].items() if v == ("val" if what == "choose" else "test"))
    file = HERE / "buildings_many.json"
    got = json.loads(file.read_text()) if file.exists() else {}
    if what == "test" and "test" in got:
        sys.exit("The 15 places were already counted.")
    at = {} if what == "choose" else {"now": 0.33, "three": got["choose"]["three"]["threshold"]}
    with ProcessPoolExecutor(2, mp_context=multiprocessing.get_context("spawn")) as pool:
        rows = list(pool.map(area, [(n, None, at) for n in names]))
    step = lambda t: int(np.argmin(abs(B.GRID - t)))
    if what == "choose":
        got["choose"] = {}
        for k in ("now", "three"):
            f = [float(B.f1(B.table(rows, k, i).sum(0))) for i in range(len(B.GRID))]
            got["choose"][k] = {"threshold": round(float(B.GRID[int(np.argmax(f))]), 2), "f1": round(max(f), 3)}
    else:
        pick = np.random.default_rng(0).integers(0, len(rows), (10000, len(rows)))
        ref = B.table(rows, "now", step(0.33))
        got["test"] = {}
        for k, t in at.items():
            c = B.table(rows, k, step(t))
            s, d = c.sum(0), B.f1(c[pick].sum(1)) - B.f1(ref[pick].sum(1))
            b, p = np.sum([r["buildings"][k] for r in rows], 0), np.sum([r["patches"][k] for r in rows], 0)
            got["test"][k] = {"precision": round(s[0] / (s[0] + s[1]), 3), "recall": round(s[0] / (s[0] + s[2]), 3), "f1": round(float(B.f1(s)), 3), "iou": round(s[0] / s.sum(), 3), "difference_95": [round(float(x), 3) for x in np.percentile(d, [2.5, 97.5])],
                             "better_places": int((B.f1(c) > B.f1(ref)).sum()), "found_by_size": [round(x[1] / x[0], 3) for x in b], "patches": int(p[0]), "patches_on_new_building": round(p[1] / p[0], 3)}
    file.write_text(json.dumps(got, indent=1))
    print(json.dumps(got, indent=1))
