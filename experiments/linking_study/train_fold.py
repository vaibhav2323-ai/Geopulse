"""Train the Siamese change network without one geographic fold, so that this fold can be scored by a network that never saw it.
usage: train_fold.py REPO DATA FOLDS.json FOLD STEPS THREADS OUT_DIR"""

import sys, json, time

sys.path.insert(0, sys.argv[1])
import numpy as np, torch
import torch.nn.functional as F
from sklearn.metrics import average_precision_score
from terramind.learned_model import SiameseUNet
from areas import Area, index

DATA, FO, FOLD, STEPS, OUT = sys.argv[2], json.load(open(sys.argv[3])), int(sys.argv[4]), int(sys.argv[5]), sys.argv[7]
torch.set_num_threads(int(sys.argv[6]))
P, BATCH = 128, 12
rng = np.random.default_rng(FOLD)
torch.manual_seed(FOLD)
t0 = time.time()
idx = index(DATA)
fold = FO["fold"]
rest = sorted(a for a in fold if fold[a] != FOLD)
# the threshold and the checkpoint are chosen on whole held-back groups from the training side, never on the scored fold
gr = sorted({FO["group"][a] for a in rest})
rng.shuffle(gr)
held, n = set(), 0
for g in gr:
    if n >= 7:
        break
    held.add(g)
    n += sum(FO["group"][a] == g for a in rest)
tr = [Area(DATA, a, idx[a]) for a in rest if FO["group"][a] not in held]
va = [Area(DATA, a, idx[a]) for a in rest if FO["group"][a] in held]
s = np.concatenate([a.X[:, :, ::7, ::7].transpose(1, 0, 2, 3).reshape(5, -1) for a in tr], 1).astype("f4") / 1e4
mean, std = s.mean(1), s.std(1)
norm = lambda x: (x.astype("f4") / 1e4 - mean[:, None, None]) / std[:, None, None]
pairs = [
    (k, i, j) for k, a in enumerate(tr) for i in range(len(a.m)) for j in range(i + 1, len(a.m)) if a.m[j] - a.m[i] >= 5
]
per = np.bincount([p[0] for p in pairs], minlength=len(tr))
wt = np.array([(tr[k].m[j] - tr[k].m[i]) / per[k] for k, i, j in pairs], float)
wt /= wt.sum()
cache = {}


def sample():
    q = rng.choice(len(pairs), p=wt)
    k, i, j = pairs[q]
    a = tr[k]
    H, W = a.shape
    if q not in cache:
        if len(cache) > 400:
            cache.pop(next(iter(cache)))
        y = a.label(i, j)
        cache[q] = (y, np.argwhere(y))
    y, pp = cache[q]
    if len(pp) and rng.random() < 0.65:
        r, c = pp[rng.integers(len(pp))] + rng.integers(-P // 2, P // 2, 2) - P // 2
    else:
        r, c = rng.integers(0, H - P), rng.integers(0, W - P)
    r, c = int(np.clip(r, 0, H - P)), int(np.clip(c, 0, W - P))
    sl = (slice(r, r + P), slice(c, c + P))
    b, f = norm(a.X[i][(slice(None),) + sl]), norm(a.X[j][(slice(None),) + sl])
    l, v = y[sl].astype("f4"), (np.asarray(a.V[i][sl] & a.V[j][sl])).astype("f4")
    if rng.random() < 0.1:
        b, f, l = f, b, l * 0
    k_, fl = rng.integers(4), rng.random() < 0.5
    aug = lambda x: np.ascontiguousarray((lambda t: t[..., ::-1] if fl else t)(np.rot90(x, k_, (-2, -1))))
    jit = lambda x: (x * rng.normal(1, 0.05, (5, 1, 1)) + rng.normal(0, 0.05, (5, 1, 1))).astype("f4")
    return aug(jit(b)), aug(jit(f)), aug(l), aug(v)


net = SiameseUNet(width=20).to(memory_format=torch.channels_last)
opt = torch.optim.AdamW(net.parameters(), 1.5e-3, weight_decay=1e-3)
sch = torch.optim.lr_scheduler.OneCycleLR(opt, 1.5e-3, total_steps=STEPS, pct_start=0.15)


def predict(a, i, j):
    H, W = a.shape
    t = lambda x: F.pad(torch.from_numpy(norm(x))[None], (0, -W % 8, 0, -H % 8), mode="replicate")
    with torch.no_grad():
        return torch.sigmoid(net(t(a.X[i]), t(a.X[j])))[0, :H, :W].numpy()


log, best = [], -1
for st in range(1, STEPS + 1):
    b, f, l, v = (torch.from_numpy(np.stack(x)) for x in zip(*[sample() for _ in range(BATCH)]))
    o = net(b, f)
    bce = (F.binary_cross_entropy_with_logits(o, l, pos_weight=torch.tensor(3.0), reduction="none") * v).sum() / v.sum()
    p = torch.sigmoid(o) * v
    loss = bce + 1 - (2 * (p * l).sum() + 1) / (p.sum() + (l * v).sum() + 1)
    opt.zero_grad()
    loss.backward()
    torch.nn.utils.clip_grad_norm_(net.parameters(), 2.0)
    opt.step()
    sch.step()
    if st % 50 == 0:
        print(st, round(time.time() - t0), flush=True)
    if st % 500 == 0 or st == STEPS:
        net.eval()
        ys, ps = [], []
        for a in va:
            v = a.V[0] & a.V[-1]
            ys.append(a.label(0, -1)[v])
            ps.append(predict(a, 0, -1)[v])
        net.train()
        y, p = np.concatenate(ys), np.concatenate(ps)
        th = np.linspace(0.05, 0.95, 46)
        f1 = [2 * ((p >= t) & y).sum() / ((p >= t).sum() + y.sum()) for t in th]
        k = int(np.argmax(f1))
        log.append(
            dict(
                step=st,
                val_ap=float(average_precision_score(y, p)),
                val_f1=float(f1[k]),
                thr=float(th[k]),
                sec=round(time.time() - t0),
            )
        )
        print(log[-1], flush=True)
        if f1[k] > best:
            best = f1[k]
            torch.save(
                dict(
                    state=net.state_dict(),
                    mean=mean.tolist(),
                    std=std.tolist(),
                    width=20,
                    threshold=float(th[k]),
                    step=st,
                    fold=FOLD,
                ),
                f"{OUT}/fold{FOLD}.pt",
            )
json.dump(
    dict(log=log, train=[a.name for a in tr], held=[a.name for a in va], seconds=time.time() - t0),
    open(f"{OUT}/fold{FOLD}.json", "w"),
    indent=1,
)
