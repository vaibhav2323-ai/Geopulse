"""Experiment A: neural network, radar and learned baselines against the existing index-threshold method.

usage: exp_a_detection.py <folder with cnn_seed*.pt> <output folder>
Truth: SpaceNet 7 human-tracked building footprints. A 10 m pixel is positive when buildings first labelled after the
first image and up to the last image cover at least 25 % of it. Every threshold is chosen on the validation areas; the
test areas are scored once, on the same clear pixels for every method.
"""

import csv, glob, json, os, platform, subprocess, sys, time
from datetime import datetime, timezone
import paths  # noqa: E402
import numpy as np
import torch
import torch.nn.functional as F
from scipy.ndimage import binary_dilation, label as components
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import average_precision_score
from cnn_data import load, idx
from terramind.learned_model import SiameseUNet

CK, OUT = sys.argv[1], sys.argv[2]
os.makedirs(OUT, exist_ok=True)
torch.set_num_threads(int(os.environ.get("THREADS", "4")))
S1 = paths.SN7_S1
t0 = time.time()
nets = []
for f in sorted(glob.glob(f"{CK}/cnn_seed*.pt")):
    ck = torch.load(f, weights_only=True)
    n = SiameseUNet(width=ck["width"])
    n.load_state_dict(ck["state"])
    n.eval()
    nets.append((n, np.array(ck["mean"], "f4"), np.array(ck["std"], "f4"), ck["seed"]))


def net_prob(net, b, a):
    n, m, s, _ = net
    H, W = b.shape[1:]
    p = lambda x: F.pad(
        torch.from_numpy((x.astype("f4") / 1e4 - m[:, None, None]) / s[:, None, None])[None],
        (0, -W % 8, 0, -H % 8),
        mode="replicate",
    )
    with torch.no_grad():
        return torch.sigmoid(n(p(b), p(a)))[0, :H, :W].numpy()


def scores(a):
    b, f = a.X[0], a.X[-1]
    per = [net_prob(n, b, f) for n in nets]
    s = {"cnn": np.mean(per, 0)}
    s |= {f"cnn_seed{n[3]}": p for n, p in zip(nets, per)}
    dv, db = idx(b, f, "ndvi"), idx(b, f, "ndbi")
    s |= {"ndvi_loss": -dv, "ndbi_gain": db, "either": np.maximum(-dv, db), "abs_ndvi": np.abs(dv)}
    p = f"{S1}/{a.name}.npz"
    if os.path.exists(p):
        z = np.load(p)
        if z["before"].shape[1:] == a.shape:
            d = z["after"] - z["before"]
            s["radar_gain"], s["radar_abs"] = d.mean(0), np.abs(d).max(0)
    return s


def pixel_features(a):
    b, f = a.X[0].astype("f4") / 1e4, a.X[-1].astype("f4") / 1e4
    return np.concatenate([b, f, f - b, np.stack([idx(a.X[0], a.X[-1], k) for k in ("ndvi", "ndbi", "mndwi")])])


class Area:
    def __init__(self, a):
        self.name, self.v, self.y, self.s = a.name, a.V[0] & a.V[-1], a.label(0, -1), scores(a)
        self.dates, self.feat = (a.dates[0], a.dates[-1]), pixel_features(a)
        rad = self.s.get("radar_gain")
        self.vr = self.v & np.isfinite(rad) if rad is not None else None
        if self.vr is not None and not self.vr.any():
            self.vr = None  # the radar composite has no usable pixel


rng = np.random.default_rng(0)
X, Y = [], []
for a in load("train"):
    v = a.V[0] & a.V[-1]
    y = a.label(0, -1)[v]
    f = pixel_features(a)[:, v].T
    k = np.r_[np.flatnonzero(y), rng.choice(np.flatnonzero(~y), min((~y).sum(), 20000), replace=False)]
    X.append(f[k])
    Y.append(y[k])
gb = HistGradientBoostingClassifier(max_iter=300, learning_rate=0.06, class_weight="balanced", random_state=0).fit(
    np.concatenate(X), np.concatenate(Y)
)
sets = {s: [Area(a) for a in load(s)] for s in ("val", "test")}
for s in sets.values():
    for a in s:
        a.s["pixel_ml"] = gb.predict_proba(a.feat.reshape(len(a.feat), -1).T)[:, 1].reshape(a.y.shape)
        del a.feat
lg = lambda p: np.log(np.clip(p, 1e-4, 1 - 1e-4) / (1 - np.clip(p, 1e-4, 1 - 1e-4)))
fx = lambda a, m: np.stack([lg(a.s["cnn"][m]), a.s["radar_gain"][m], a.s["radar_abs"][m]], 1)
vr = [a for a in sets["val"] if a.vr is not None and a.vr.sum() > 0]
fus = LogisticRegression(C=1.0, class_weight="balanced", max_iter=500).fit(
    np.concatenate([fx(a, a.vr) for a in vr]), np.concatenate([a.y[a.vr] for a in vr])
)
for s in sets.values():
    for a in s:
        if a.vr is not None:
            q = np.zeros(a.y.shape, "f4")
            q[a.vr] = fus.predict_proba(fx(a, a.vr))[:, 1]
            a.s["cnn_radar"] = q
print("prepared", round(time.time() - t0), "s", flush=True)


def conf(a, key, t, mask):
    p = (a.s[key] >= t) & mask
    y = a.y & mask
    tp = int((p & y).sum())
    fp = int(p.sum()) - tp
    fn = int(y.sum()) - tp
    return np.array([tp, fp, fn, int(mask.sum()) - tp - fp - fn], float)


def met(c):
    tp, fp, fn, tn = c
    p, r = tp / max(tp + fp, 1), tp / max(tp + fn, 1)
    return dict(
        precision=p,
        recall=r,
        f1=2 * tp / max(2 * tp + fp + fn, 1),
        iou=tp / max(tp + fp + fn, 1),
        false_positive_rate=fp / max(fp + tn, 1),
        tp=int(tp),
        fp=int(fp),
        fn=int(fn),
        tn=int(tn),
    )


def tune(key, areas, mk):
    v = np.concatenate([a.s[key][getattr(a, mk)] for a in areas])
    grid = np.unique(np.quantile(v, 1 - np.geomspace(1e-4, 0.3, 80)))
    best = max(grid, key=lambda t: met(sum(conf(a, key, t, getattr(a, mk)) for a in areas))["f1"])
    return float(best)


def relaxed(areas, key, t, mk):
    """Same decision, but a building pixel one cell away still counts: map registration is about one pixel."""
    st = np.ones((3, 3), bool)
    hitp = np_ = hitr = nr = 0
    for a in areas:
        m = getattr(a, mk)
        p, y = (a.s[key] >= t) & m, a.y & m
        hitp += (p & binary_dilation(y, st)).sum()
        np_ += p.sum()
        hitr += (y & binary_dilation(p, st)).sum()
        nr += y.sum()
    P, R = hitp / max(np_, 1), hitr / max(nr, 1)
    return dict(precision_1px=P, recall_1px=R, f1_1px=2 * P * R / max(P + R, 1e-9))


def patches(areas, key, t, mk, min_px=4):
    """Patch view: share of true building patches touched, and share of predicted patches that touch one."""
    st = np.ones((3, 3), bool)
    th = tn = ph = pn = 0
    for a in areas:
        m = getattr(a, mk)
        p, y = (a.s[key] >= t) & m, a.y & m
        for src, other, which in ((y, p, "t"), (p, y, "p")):
            L, n = components(src, st)
            if not n:
                continue
            size = np.bincount(L.ravel())[1:]
            hit = np.zeros(n + 1, bool)
            hit[np.unique(L[binary_dilation(other, st)])] = True
            k = size >= min_px
            if which == "t":
                th += (hit[1:] & k).sum()
                tn += k.sum()
            else:
                ph += (hit[1:] & k).sum()
                pn += k.sum()
    return dict(
        patch_recall=float(th / max(tn, 1)),
        patch_precision=float(ph / max(pn, 1)),
        true_patches=int(tn),
        predicted_patches=int(pn),
    )


SPEC = [
    ("existing_ndvi", "Existing: NDVI loss, T=0.20", "ndvi_loss", 0.2),
    ("existing_ndbi", "Existing: NDBI gain, T=0.20", "ndbi_gain", 0.2),
    ("existing_either", "Existing: either signal, T=0.20", "either", 0.2),
    ("tuned_ndvi", "NDVI loss, tuned threshold", "ndvi_loss", None),
    ("tuned_ndbi", "NDBI gain, tuned threshold", "ndbi_gain", None),
    ("pixel_ml", "Pixel-wise gradient boosting", "pixel_ml", None),
    ("cnn", "Neural network (ensemble)", "cnn", None),
] + [(f"cnn_seed{n[3]}", f"Neural network, run {n[3]}", f"cnn_seed{n[3]}", None) for n in nets]
RAD = [
    ("radar_fixed", "Radar change, 3 dB", "radar_abs", 3.0),
    ("radar_tuned", "Radar gain, tuned threshold", "radar_gain", None),
    ("cnn", "Neural network (ensemble)", "cnn", None),
    ("cnn_radar", "Neural network + radar", "cnn_radar", None),
    ("existing_ndbi", "Existing: NDBI gain, T=0.20", "ndbi_gain", 0.2),
]
R = {"tables": {}}
rows_area = []
for table, spec, mk in (("optical", SPEC, "v"), ("radar_subset", RAD, "vr")):
    val = [a for a in sets["val"] if getattr(a, mk) is not None and getattr(a, mk).any()]
    te = [a for a in sets["test"] if getattr(a, mk) is not None and getattr(a, mk).any()]
    draws = rng.integers(0, len(te), (2000, len(te)))
    C, out = {}, []
    for name, title, key, t in spec:
        fixed = t is not None
        t = t if fixed else tune(key, val, mk)
        c = np.array([conf(a, key, t, getattr(a, mk)) for a in te])
        C[name] = c
        boot = np.array([met(c[d].sum(0))["f1"] for d in draws])
        y = np.concatenate([a.y[getattr(a, mk)] for a in te])
        s = np.concatenate([a.s[key][getattr(a, mk)] for a in te])
        out.append(
            dict(
                method=name,
                title=title,
                threshold=t,
                threshold_from="fixed" if fixed else "validation areas",
                **met(c.sum(0)),
                average_precision=float(average_precision_score(y, s)),
                f1_low=float(np.quantile(boot, 0.025)),
                f1_high=float(np.quantile(boot, 0.975)),
                mean_area_f1=float(np.mean([met(x)["f1"] for x in c])),
                **relaxed(te, key, t, mk),
                **patches(te, key, t, mk),
                val_f1=met(sum(conf(a, key, t, getattr(a, mk)) for a in val))["f1"],
            )
        )
        rows_area += [
            dict(table=table, method=name, area=a.name, before=a.dates[0], after=a.dates[1], threshold=t, **met(x))
            for a, x in zip(te, c)
        ]
    diff = {}
    for name in C:
        if name != "cnn":
            d = np.array([met(C["cnn"][k].sum(0))["f1"] - met(C[name][k].sum(0))["f1"] for k in draws])
            diff[name] = dict(
                cnn_minus_method_f1=float(met(C["cnn"].sum(0))["f1"] - met(C[name].sum(0))["f1"]),
                low=float(np.quantile(d, 0.025)),
                high=float(np.quantile(d, 0.975)),
            )
    R["tables"][table] = dict(
        areas=[a.name for a in te],
        val_areas=[a.name for a in val],
        pixels=int(sum(getattr(a, mk).sum() for a in te)),
        positive_pixels=int(sum((a.y & getattr(a, mk)).sum() for a in te)),
        rows=out,
        difference_to_cnn=diff,
    )
    print(table, len(te), "areas")
    [
        print(
            f"  {r['title']:34s} t={r['threshold']:.3f} P {r['precision']:.3f} R {r['recall']:.3f} F1 {r['f1']:.3f} [{r['f1_low']:.3f},{r['f1_high']:.3f}] IoU {r['iou']:.3f} AP {r['average_precision']:.3f} F1(1px) {r['f1_1px']:.3f} patch R {r['patch_recall']:.2f} P {r['patch_precision']:.2f} val {r['val_f1']:.3f}"
        )
        for r in out
    ]
R["fusion_coefficients"] = dict(
    features=["logit_cnn", "radar_mean_change_db", "radar_max_abs_change_db"],
    coef=fus.coef_[0].tolist(),
    intercept=float(fus.intercept_[0]),
)
R["meta"] = dict(
    experiment="A: building change detection",
    run_at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
    seconds=round(time.time() - t0),
    hardware=f"{os.cpu_count()} CPU cores, no GPU",
    python=platform.python_version(),
    commit=subprocess.run(
        ["git", "rev-parse", "HEAD"], capture_output=True, text=True, cwd=os.path.dirname(os.path.abspath(__file__))
    ).stdout.strip(),
    seeds=[n[3] for n in nets],
    truth="SpaceNet 7 building footprints drawn and tracked by people (CC BY-SA 4.0)",
    images="Sentinel-2 L2A from AWS sentinel-cogs",
    positive_rule="new footprints cover at least 25 % of a 10 m pixel",
)
json.dump(R, open(f"{OUT}/exp_a.json", "w"), indent=1)
with open(f"{OUT}/exp_a_per_area.csv", "w", newline="") as fh:
    w = csv.DictWriter(fh, rows_area[0].keys())
    w.writeheader()
    w.writerows(rows_area)
# Example maps for the figures: the areas with the median, best and worst network F1 among those with enough new buildings.
k = [
    (
        met(conf(a, "cnn", next(r["threshold"] for r in R["tables"]["optical"]["rows"] if r["method"] == "cnn"), a.v))[
            "f1"
        ],
        a.name,
    )
    for a in sets["test"]
    if (a.y & a.v).sum() >= 200
]
k.sort()
pick = [k[-1][1], k[len(k) // 2][1], k[0][1]]
np.savez_compressed(
    f"{OUT}/exp_a_maps.npz",
    names=pick,
    **{f"{n}_{x}": next(a for a in sets["test"] if a.name == n).__dict__[x] for n in pick for x in ("y", "v")},
    **{
        f"{n}_{x}": next(a for a in sets["test"] if a.name == n).s[x].astype("f2")
        for n in pick
        for x in ("cnn", "ndbi_gain", "ndvi_loss")
    },
)
print("examples", pick, "seconds", round(time.time() - t0))
