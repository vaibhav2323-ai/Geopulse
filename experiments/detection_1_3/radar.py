"""Radar: how much stable ground is marked, and how much lost forest is found (see PROTOCOL.md).
usage: radar.py collect FOLDER | radar.py score FOLDER dev|test"""
from datetime import date
import json
import os
from pathlib import Path
import sys
import time

sys.path[:0] = [str(Path(__file__).resolve().parents[2]), str(Path(__file__).resolve().parent)]
import numpy as np

SITES = {
    "henan": (114.50, 34.40, "crop", "dev"), "iowa": (-93.60, 42.30, "crop", "test"), "argentina": (-61.50, -33.50, "crop", "dev"), "france": (2.60, 48.20, "crop", "test"),
    "punjab": (75.60, 30.60, "crop", "dev"), "konya": (32.90, 37.60, "crop", "test"),
    "congo": (24.60, 0.70, "forest", "dev"), "columbia": (-122.80, 53.60, "forest", "test"),
    "rondonia": (-63.20, -9.70, "loss", "dev"), "para": (-54.90, -7.40, "loss", "test"), "borneo": (113.30, -1.90, "loss", "dev"), "georgia": (-82.40, 32.10, "loss", "test"),
    "madrid": (-3.70, 40.43, "city", "dev"), "osaka": (135.51, 34.66, "city", "test"),
}
DATES = {"B0": date(2021, 1, 15), "A1": date(2021, 7, 15), "A2": date(2022, 7, 15), "B2": date(2023, 1, 15)}


def one(name, out):
    from collect_series import ref_tiles
    from terramind import sar_analysis as sa
    from terramind.geo import bbox_to_polygon
    from terramind.raster_analysis import make_grid, read_band
    from terramind.sar_service import composite
    from rasterio.enums import Resampling

    t = time.time()
    lon, lat, *_ = SITES[name]
    dy = 0.0135
    dx = dy / np.cos(np.radians(lat))
    geom = bbox_to_polygon([lon - dx, lat - dy, lon + dx, lat + dy])
    grid = make_grid(geom, 10)
    ser = sa.series(geom, list(DATES.values()))
    have = {g["date"]: g["scenes"] for g in ser["groups"]}
    data = {}
    for k, d in DATES.items():
        sc = have.get(d.isoformat())
        if sc:
            c = composite(sc, grid, workers=2)
            data |= {f"{k}_{p}": c[p].astype(np.float32) for p in c} | {f"{k}_days": np.array([s.date for s in sc])}
    for k, url in ref_tiles(lon, lat):
        if k in ("lossyear", "worldcover", "treecover2000"):
            data[k] = np.nan_to_num(read_band(url, grid, Resampling.nearest)).astype(np.uint8)
    np.savez_compressed(out / f"{name}.npz", **data)
    print(name, "track", ser["track"], "missing", ser["missing"], round(time.time() - t), "s", flush=True)


def rules(z):
    """rule -> (marked from A1 to A2, marked from A1 to B2)"""
    from terramind.sar_analysis import combined_change

    def d(a, b, size):
        return combined_change({p: z[f"{a}_{p}"] for p in ("vv", "vh")}, {p: z[f"{b}_{p}"] for p in ("vv", "vh")}, size)

    def patches(m):         # the application drops patches below 8 cells
        from scipy.ndimage import label
        n, k = label(m)
        return np.isin(n, np.flatnonzero(np.bincount(n.ravel()) >= 8)[1:]) if k else m

    out = {}
    for name, size in (("now", 3), ("wider", 5)):
        same, other, before = d("A1", "A2", size), d("A1", "B2", size), d("B0", "B2", size)
        m = [patches(s * np.nan_to_num(other) >= 3) for s in (1, -1)]
        out[name] = (patches(np.nan_to_num(same) >= 3) | patches(np.nan_to_num(same) <= -3), m[0] | m[1])
        keep = [patches((s * np.nan_to_num(other) >= 3) & (s * np.nan_to_num(before) >= 1.5)) for s in (1, -1)]
        out["season" if size == 3 else "wider and season"] = (out[name][0], keep[0] | keep[1])
    return out


def score(folder, half):
    rows = []
    for name, (_, _, kind, h) in SITES.items():
        f = folder / f"{name}.npz"
        if h != half or not f.exists():
            continue
        z = np.load(f)
        if any(f"{k}_vv" not in z for k in DATES):
            print(name, "lacks a date"); continue
        ly, wc, tc = (z[k] for k in ("lossyear", "worldcover", "treecover2000"))
        ground = {"fields": wc == 40, "forest": (wc == 10) & (tc > 50) & (ly == 0), "built-up": wc == 50, "lost forest": ((ly == 21) | (ly == 22)) & (tc > 30)}
        for rule, (same, other) in rules(z).items():
            for g, m in ground.items():
                if m.sum() >= 500:
                    rows.append({"place": name, "rule": rule, "ground": g, "cells": int(m.sum()), "same": float(same[m].mean()), "other": float(other[m].mean())})
    table = {}
    for r in rows:
        t = table.setdefault(r["rule"], {}).setdefault(r["ground"], [])
        t.append(r)
    res = {rule: {g: {"places": len(v), "same_season_pct": round(100 * np.mean([x["same"] for x in v]), 2), "other_season_pct": round(100 * np.mean([x["other"] for x in v]), 2)} for g, v in t.items()} for rule, t in table.items()}
    print(json.dumps(res, indent=1))
    Path(__file__).with_name(f"radar_{half}.json").write_text(json.dumps({"summary": res, "places": rows}, indent=1))


if __name__ == "__main__":
    folder = Path(sys.argv[2])
    folder.mkdir(parents=True, exist_ok=True)
    if sys.argv[1] == "collect":
        from concurrent.futures import ThreadPoolExecutor
        todo = [n for n in SITES if not (folder / f"{n}.npz").exists()]
        def safe(n):
            try:
                one(n, folder)
            except Exception as exc:
                print(n, "failed:", type(exc).__name__, str(exc)[:200], flush=True)
        with ThreadPoolExecutor(int(os.environ.get("N", "3"))) as pool:
            list(pool.map(safe, todo))
    else:
        score(folder, sys.argv[3])
