"""usage: make_folds.py DATA OUT.json"""

import sys, json, collections
from areas import folds

f = folds(sys.argv[1])
json.dump(f, open(sys.argv[2], "w"), indent=1)
c = collections.Counter(f["fold"].values())
print(
    len(f["fold"]),
    "areas",
    len(set(f["group"].values())),
    "groups",
    {k: (c[k], int(sum(v for a, v in f["positives"].items() if f["fold"][a] == k))) for k in sorted(c)},
)
