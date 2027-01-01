"""Paired bootstrap over areas for two result files of compare.py.   python intervals.py OLD.json NEW.json"""
import json
import sys

import numpy as np

old, new = (next(iter(json.load(open(p))["methods"].values()))["per_area"] for p in sys.argv[1:3])
areas = sorted(set(old) & set(new))
assert set(old) == set(new), "the files hold different areas"
get = lambda d, k: np.array([d[a].get(k, 0) for a in areas], float)


def measures(d, i):
    has = get(d, "n")[i] > 0
    acc = (get(d, "ass")[i][has] / get(d, "n")[i][has]).mean()
    return np.array([acc, get(d, "split")[i].sum() / get(d, "objects")[i].sum(), get(d, "mixed")[i].sum() / get(d, "events")[i].sum()])


rng, everything = np.random.default_rng(13), np.arange(len(areas))
draws = np.array([measures(new, i) - measures(old, i) for i in (rng.choice(everything, len(areas)) for _ in range(2000))])
a, b = measures(old, everything), measures(new, everything)
for k, name in enumerate(("accuracy", "fragmented", "mixed")):
    lo, hi = np.percentile(draws[:, k], [2.5, 97.5])
    print(f"{name:<11} {a[k]:.3f} -> {b[k]:.3f}   difference {b[k] - a[k]:+.3f}   95 % interval {lo:+.3f} to {hi:+.3f}   areas better/same/worse "
          f"{'/'.join(str(x) for x in (lambda v: (int((v > 1e-9).sum()), int((abs(v) <= 1e-9).sum()), int((v < -1e-9).sum())))(np.array([(measures(new, np.array([i])) - measures(old, np.array([i])))[k] * (1 if k == 0 else -1) for i in everything if get(old, 'n')[i] and get(old, 'objects')[i] and get(old, 'events')[i] and get(new, 'events')[i]])))}")
