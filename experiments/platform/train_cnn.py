import sys, json, time, numpy as np, torch
from cnn_data import *
from terramind.learned_model import SiameseUNet
import torch.nn.functional as F
from sklearn.metrics import average_precision_score

seed = int(sys.argv[1])
STEPS = int(sys.argv[2])
torch.set_num_threads(int(sys.argv[3]))
OUT = sys.argv[4]
rng = np.random.default_rng(seed)
torch.manual_seed(seed)
tr, va = load("train"), load("val")
t0 = time.time()
s = np.concatenate([a.X[:, :, ::7, ::7].transpose(1, 0, 2, 3).reshape(5, -1) for a in tr], 1).astype("f4") / 1e4
mean, std = s.mean(1), s.std(1)
nrm = lambda x: (x.astype("f4") / 1e4 - mean[:, None, None]) / std[:, None, None]
P = 128
# pool of labelled pairs at least 5 months apart; the label map is cached at low cost
pairs = [
    (k, i, j) for k, a in enumerate(tr) for i in range(len(a.m)) for j in range(i + 1, len(a.m)) if a.m[j] - a.m[i] >= 5
]
wt = np.zeros(len(pairs))
pos = {}
for q, (k, i, j) in enumerate(pairs):
    wt[q] = (tr[k].m[j] - tr[k].m[i]) / sum(1 for p in pairs if p[0] == k)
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
    b, f, l, v = (
        nrm(a.X[i][(slice(None),) + sl]),
        nrm(a.X[j][(slice(None),) + sl]),
        y[sl].astype("f4"),
        (a.V[i][sl] & a.V[j][sl]).astype("f4"),
    )
    if rng.random() < 0.1:
        b, f, l = f, b, l * 0  # reversed time: demolition direction is not construction
    k_ = rng.integers(4)
    fl = rng.random() < 0.5
    aug = lambda x: np.ascontiguousarray((lambda t: t[..., ::-1] if fl else t)(np.rot90(x, k_, (-2, -1))))
    b = b * rng.normal(1, 0.05, (5, 1, 1)).astype("f4") + rng.normal(0, 0.05, (5, 1, 1)).astype("f4")
    f = f * rng.normal(1, 0.05, (5, 1, 1)).astype("f4") + rng.normal(0, 0.05, (5, 1, 1)).astype("f4")
    return aug(b).astype("f4"), aug(f).astype("f4"), aug(l), aug(v)


net = SiameseUNet(width=20).to(memory_format=torch.channels_last)
opt = torch.optim.AdamW(net.parameters(), 1.5e-3, weight_decay=1e-3)
sch = torch.optim.lr_scheduler.OneCycleLR(opt, 1.5e-3, total_steps=STEPS, pct_start=0.15)


def full(net, a, i, j):
    H, W = a.shape
    h, w = -H % 8, -W % 8
    t = lambda x: F.pad(torch.from_numpy(nrm(x))[None], (0, w, 0, h), mode="replicate")
    with torch.no_grad():
        return torch.sigmoid(net(t(a.X[i]), t(a.X[j])))[0, :H, :W].numpy()


def evalu(net, S):
    net.eval()
    ys, ps = [], []
    for a in S:
        p = full(net, a, 0, -1)
        v = a.V[0] & a.V[-1]
        ys.append(a.label(0, -1)[v])
        ps.append(p[v])
    net.train()
    return np.concatenate(ys), np.concatenate(ps)


log = []
best = -1
for st in range(1, STEPS + 1):
    b, f, l, v = (torch.from_numpy(np.stack(x)) for x in zip(*[sample() for _ in range(12)]))
    o = net(b, f)
    bce = (F.binary_cross_entropy_with_logits(o, l, pos_weight=torch.tensor(3.0), reduction="none") * v).sum() / v.sum()
    p = torch.sigmoid(o) * v
    dice = 1 - (2 * (p * l).sum() + 1) / (p.sum() + (l * v).sum() + 1)
    loss = bce + dice
    opt.zero_grad()
    loss.backward()
    torch.nn.utils.clip_grad_norm_(net.parameters(), 2.0)
    opt.step()
    sch.step()
    if st % 50 == 0:
        log.append(dict(step=st, loss=float(loss), sec=round(time.time() - t0)))
    if st % 250 == 0 or st == STEPS:
        y, p = evalu(net, va)
        ap = average_precision_score(y, p)
        th = np.linspace(0.05, 0.95, 46)
        f1 = [2 * ((p >= t) & y).sum() / ((p >= t).sum() + y.sum()) for t in th]
        k = int(np.argmax(f1))
        log[-1].update(val_ap=float(ap), val_f1=float(f1[k]), thr=float(th[k]))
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
                    seed=seed,
                    val_f1=float(best),
                    val_ap=float(ap),
                ),
                f"{OUT}/cnn_seed{seed}.pt",
            )
json.dump(
    dict(log=log, params=sum(p.numel() for p in net.parameters()), train_pairs=len(pairs), seconds=time.time() - t0),
    open(f"{OUT}/cnn_seed{seed}_log.json", "w"),
)
