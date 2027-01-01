"""The change network with one to three images per side. Starts from a network of 1.1 (same training places), so that the 10 and 15 places stay unseen.
usage: train_many.py START.pt OUT_FOLDER SEED STEPS THREADS LEARNING_RATE"""
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "platform"))
import paths  # noqa: F401, E402
import numpy as np  # noqa: E402
import torch  # noqa: E402
import torch.nn.functional as F  # noqa: E402
from cnn_data import load  # noqa: E402
from terramind.learned_model import SiameseUNet  # noqa: E402

P, K = 128, 3


class Many(SiameseUNet):
    """Every image goes through the same encoder. The mean of the features of a side takes the place of the features of one image."""

    def forward(self, before, after, wb, wa):       # N K C H W, weights N K
        n, k = before.shape[:2]
        x = torch.cat([before, after]).flatten(0, 1)
        w = torch.cat([wb, wa])
        w = w / w.sum(1, keepdim=True)
        feats = [(f.view(2 * n, k, *f.shape[1:]) * w[:, :, None, None, None]).sum(1) for f in self.encode(x)]
        diff = [f[n:] - f[:n] for f in feats]
        x = self.drop(diff[-1])
        for up, dec, skip in zip(self.up, self.dec, reversed(diff[:-1])):
            x = dec(torch.cat([up(x), skip], 1))
        return self.head(x)[:, 0]


def sides(a, i, j, rng=None):
    """Image numbers of both sides: up to K images at or before i, and at or after j, but never one in which the building month lies on the wrong side."""
    b, f = list(range(max(0, i - K + 1), i + 1)), list(range(j, min(len(a.m), j + K)))
    return b, f


def predict(net, a, b, f, mean, std):
    H, W = a.shape
    nrm = lambda q: F.pad(torch.from_numpy((a.X[q].astype("f4") / 1e4 - mean[:, None, None]) / std[:, None, None]), (0, -W % 8, 0, -H % 8), mode="replicate")
    with torch.no_grad():
        enc = lambda ix: [sum(x) / len(ix) for x in zip(*[net.encode(nrm(q)[None]) for q in ix])]
        B, A = enc(b), enc(f)
        diff = [y - x for x, y in zip(B, A)]
        x = diff[-1]
        for up, dec, skip in zip(net.up, net.dec, reversed(diff[:-1])):
            x = dec(torch.cat([up(x), skip], 1))
        return torch.sigmoid(net.head(x))[0, 0, :H, :W].numpy()


def f1_table(net, areas, mean, std, k=K):
    """Best F1 over the areas with k images per side: buildings that appear between image k-1 and image -k."""
    net.eval()
    ys, ps = [], []
    for a in areas:
        kk = min(k, len(a.m) // 2)
        p = predict(net, a, list(range(kk)), list(range(len(a.m) - kk, len(a.m))), mean, std)
        v = a.V[0] & a.V[-1]
        ys.append(a.label(0, -1)[v]), ps.append(p[v])
    net.train()
    y, p = np.concatenate(ys), np.concatenate(ps)
    th = np.arange(0.05, 0.95, 0.02)
    f = [2 * ((p >= t) & y).sum() / ((p >= t).sum() + y.sum()) for t in th]
    return float(max(f)), float(th[int(np.argmax(f))])


if __name__ == "__main__":
    start, out, seed, steps = sys.argv[1], Path(sys.argv[2]), int(sys.argv[3]), int(sys.argv[4])
    torch.set_num_threads(int(sys.argv[5]))
    lr = float(sys.argv[6])
    rng = np.random.default_rng(seed)
    torch.manual_seed(seed)
    ck = torch.load(start, weights_only=True)
    mean, std = np.array(ck["mean"], "f4"), np.array(ck["std"], "f4")
    net = Many(width=ck["width"])
    net.load_state_dict(ck["state"])
    tr, va = load("train"), load("val")
    pairs = [(k, i, j) for k, a in enumerate(tr) for i in range(len(a.m)) for j in range(i + 1, len(a.m)) if a.m[j] - a.m[i] >= 5]
    wt = np.array([(tr[k].m[j] - tr[k].m[i]) / sum(1 for p in pairs if p[0] == k) for k, i, j in pairs])
    wt /= wt.sum()
    cache = {}

    def sample():
        q = rng.choice(len(pairs), p=wt)
        k, i, j = pairs[q]
        a = tr[k]
        H, W = a.shape
        if q not in cache:
            if len(cache) > 100:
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
        rot, flip = rng.integers(4), rng.random() < 0.5
        turn = lambda x: np.ascontiguousarray((lambda t: t[..., ::-1] if flip else t)(np.rot90(x, rot, (-2, -1)))).astype("f4")

        def stack(ix):
            x, w = np.zeros((K, 5, P, P), "f4"), np.zeros(K, "f4")
            for s, m in enumerate(ix):
                z = (a.X[m][(slice(None),) + sl].astype("f4") / 1e4 - mean[:, None, None]) / std[:, None, None]
                x[s] = turn(z * rng.normal(1, 0.05, (5, 1, 1)).astype("f4") + rng.normal(0, 0.05, (5, 1, 1)).astype("f4"))
                w[s] = 1
            return x, w
        b, f = sides(a, i, j)
        b, f = b[-rng.integers(1, K + 1):], f[:rng.integers(1, K + 1)]
        lab = y[sl].astype("f4")
        if rng.random() < 0.1:
            b, f, lab = f, b, lab * 0
        return (*stack(b), *stack(f), turn(lab), turn((a.V[i][sl] & a.V[j][sl]).astype("f4")))

    opt = torch.optim.AdamW(net.parameters(), lr, weight_decay=1e-3)
    sch = torch.optim.lr_scheduler.OneCycleLR(opt, lr, total_steps=steps, pct_start=0.1)
    log, best, t0 = [{"step": 0, "one": f1_table(net, va, mean, std, 1), "three": f1_table(net, va, mean, std, 3)}], -1, time.time()
    print(log[-1], flush=True)
    for st in range(1, steps + 1):
        b, wb, f, wa, lab, v = (torch.from_numpy(np.stack(x)) for x in zip(*[sample() for _ in range(8)]))
        o = net(b, f, wb, wa)
        bce = (F.binary_cross_entropy_with_logits(o, lab, pos_weight=torch.tensor(3.0), reduction="none") * v).sum() / v.sum()
        p = torch.sigmoid(o) * v
        loss = bce + 1 - (2 * (p * lab).sum() + 1) / (p.sum() + (lab * v).sum() + 1)
        opt.zero_grad(), loss.backward()
        torch.nn.utils.clip_grad_norm_(net.parameters(), 2.0)
        opt.step(), sch.step()
        if st % 200 == 0:
            log.append({"step": st, "sec": round(time.time() - t0), "one": f1_table(net, va, mean, std, 1), "three": f1_table(net, va, mean, std, 3)})
            print(log[-1], flush=True)
            if log[-1]["three"][0] > best:
                best = log[-1]["three"][0]
                torch.save({"state": net.state_dict(), "mean": mean.tolist(), "std": std.tolist(), "width": ck["width"], "threshold": log[-1]["three"][1], "step": st}, out / f"many_seed{seed}.pt")
    (out / f"many_seed{seed}_log.json").write_text(json.dumps(log))
