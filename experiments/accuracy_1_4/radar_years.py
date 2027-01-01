"""Radar: does a patch go beyond what the same month showed in earlier years? See PROTOCOL.md, part 4.
usage: radar_years.py dev OLD_WINDOWS BUILDINGS OUT.json  |  radar_years.py test NEW_WINDOWS OUT.json
A patch gets a doubt mark when at least half of its cells stay within MARGIN dB of an earlier year. Marked patches are kept; they only rank lower."""
import json
from pathlib import Path
import sys

import numpy as np
from scipy.ndimage import binary_dilation, label

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parents[1]), str(HERE), str(HERE.parent / "detection_1_3")]
from terramind.sar_analysis import combined_change  # noqa: E402

LIMIT = 3.0
# before, after, earlier years of the month of `after`
PAIRS = {"same season": ("A1", "A2", ("S20", "S19")), "other season": ("A1", "B2", ("B0", "J20", "J19"))}
RULES = {"none": None, "1.3": ("1.3",)} | {f"years {n}, margin {m}": (n, m) for n in (1, 2, 3) for m in (0.0, 1.5, 3.0)}


def change(z, a, b):
    return combined_change(*({p: z[f"{k}_{p}"] for p in ("vv", "vh")} for k in (a, b)))


def patches(z, b, a, refs, other_season):
    """(labels, number, doubt per rule) for both directions."""
    d = np.nan_to_num(change(z, b, a))
    past = [change(z, r, a) for r in refs if f"{r}_vv" in z]
    for s in (1, -1):
        lab, n = label(s * d >= LIMIT)
        size = np.bincount(lab.ravel(), minlength=n + 1)
        keep = size >= 8
        keep[0] = False
        doubt = {"none": np.zeros(n + 1, bool)}
        for name, rule in RULES.items():
            if rule is None:
                continue
            if rule == ("1.3",):
                use, margin = past[:1] if other_season else [], LIMIT / 2
            else:
                use, margin = past[:rule[0]], rule[1]
            like = np.zeros(d.shape, bool)
            for e in use:           # the new value is not `margin` beyond this year
                like |= np.isfinite(e) & (s * np.nan_to_num(e) < margin)
            doubt[name] = np.bincount(lab.ravel(), like.ravel(), n + 1) >= 0.5 * np.maximum(size, 1)
        yield lab, keep, doubt


def windows(folder, names):
    rows = []
    for name in names:
        f = Path(folder) / f"{name}.npz"
        if not f.exists():
            continue
        z = dict(np.load(f))
        wc, tc, ly = z["worldcover"], z["treecover2000"], z["lossyear"]
        ground = {"fields": wc == 40, "forest": (wc == 10) & (tc > 50) & (ly == 0), "built-up": wc == 50, "lost forest": ((ly == 21) | (ly == 22)) & (tc > 30)}
        for pair, (b, a, refs) in PAIRS.items():
            if f"{b}_vv" not in z or f"{a}_vv" not in z:
                print(name, "lacks a date for", pair)
                continue
            got = {r: np.zeros(wc.shape, bool) for r in RULES}
            for lab, keep, doubt in patches(z, b, a, refs, pair == "other season"):
                for r in RULES:
                    got[r] |= (keep & ~doubt[r])[lab]
            for g, m in ground.items():
                if m.sum() >= 500:
                    rows += [{"place": name, "pair": pair, "ground": g, "rule": r, "cells": int(m.sum()), "pct": 100 * float(got[r][m].mean())} for r in RULES]
    return rows


def table(rows):
    out = {}
    for r in rows:
        out.setdefault(r["pair"], {}).setdefault(r["ground"], {}).setdefault(r["rule"], []).append(r["pct"])
    return {p: {g: {"places": len(v["none"])} | {k: round(float(np.mean(x)), 2) for k, x in v.items()} for g, v in t.items()} for p, t in out.items()}


def buildings(folder):
    """Share of the cells of really new buildings (labels by people) in a patch without a doubt mark, and the share of other ground."""
    tot = {r: [0, 0, 0, 0] for r in RULES}
    n = 0
    for f in sorted(Path(folder).glob("*.npz")):
        z = dict(np.load(f))
        if any(f"{k}_vv" not in z for k in ("A1", "B2", "B0", "C0")):
            continue
        n += 1
        near = binary_dilation(z["touched"], iterations=2)
        got = {r: np.zeros(z["new"].shape, bool) for r in RULES}
        for lab, keep, doubt in patches(z, "A1", "B2", ("B0", "C0"), True):
            for r in RULES:
                got[r] |= (keep & ~doubt[r])[lab]
        for r, m in got.items():
            for i, v in enumerate(((m & z["new"]).sum(), z["new"].sum(), (m & ~near).sum(), (~near).sum())):
                tot[r][i] += int(v)
    return {"places": n} | {r: {"new building cells pct": round(100 * t[0] / t[1], 2), "other ground pct": round(100 * t[2] / t[3], 2), "ratio": round(t[0] / t[1] / max(t[2] / t[3], 1e-9), 2)} for r, t in tot.items()}


if __name__ == "__main__":
    if sys.argv[1] == "dev":
        from radar import SITES

        res = {"windows": table(windows(sys.argv[2], SITES)), "buildings": buildings(sys.argv[3])}
    else:
        from places import RADAR

        rows = windows(sys.argv[2], RADAR)
        res = {"windows": table(rows), "places": rows}
    Path(sys.argv[-1]).write_text(json.dumps(res, indent=1))
    print(json.dumps({k: v for k, v in res.items() if k != "places"}, indent=1))
