"""Detailed comparison of two observations, and multi-date "when did it change" summaries.

Everything here is computed from the loaded, cloud-masked scenes of a real run (no invented
values). Results describe spectral-index differences: they say *where* and *by how much* an
index changed, not *why*. Pixels outside the ROI or masked (cloud, shadow, nodata) in either
date are reported as "not comparable" and never counted as unchanged.
"""
from __future__ import annotations

from typing import Any, Iterable

import numpy as np

from .raster_analysis import Grid, compare_scenes
from .sensors import INDEX_DEFINITIONS, SIGNAL_LABELS

SECTOR_NAMES = [["North-west", "North", "North-east"], ["West", "Centre", "East"], ["South-west", "South", "South-east"]]


def _ha(pixels: int | float, grid: Grid) -> float:
    return float(pixels) * grid.pixel_area_m2 / 10000.0


def _median(arr: np.ndarray, mask: np.ndarray) -> float | None:
    vals = arr[mask & np.isfinite(arr)]
    return float(np.median(vals)) if vals.size else None


def sector_masks(grid: Grid, inside: np.ndarray, rows: int = 3, cols: int = 3) -> list[dict]:
    """Split the ROI's bounding grid into rows x cols compass sectors (only cells inside the ROI count)."""
    out = []
    ys = np.linspace(0, grid.height, rows + 1).round().astype(int)
    xs = np.linspace(0, grid.width, cols + 1).round().astype(int)
    for r in range(rows):
        for c in range(cols):
            m = np.zeros((grid.height, grid.width), dtype=bool)
            m[ys[r]:ys[r + 1], xs[c]:xs[c + 1]] = True
            if (rows, cols) == (3, 3):
                name = SECTOR_NAMES[r][c]
            else:
                rw = ["north", "north-mid", "centre", "south-mid", "south"][r] if rows == 5 else f"row {r + 1}"
                cw = ["west", "west-mid", "centre", "east-mid", "east"][c] if cols == 5 else f"col {c + 1}"
                name = f"R{r + 1}C{c + 1} ({rw}, {cw})"
            out.append({"name": name, "row": r, "col": c, "mask": m & inside,
                        "window": (int(ys[r]), int(ys[r + 1]), int(xs[c]), int(xs[c + 1]))})
    return out


def sector_polygon(grid: Grid, window: tuple[int, int, int, int]) -> dict:
    """WGS84 GeoJSON polygon of a sector window (row0, row1, col0, col1) on the analysis grid."""
    from rasterio.warp import transform_geom

    r0, r1, c0, c1 = window
    t = grid.transform
    x0, x1 = t.c + c0 * t.a, t.c + c1 * t.a
    y0, y1 = t.f + r0 * t.e, t.f + r1 * t.e
    ring = [[x0, y0], [x1, y0], [x1, y1], [x0, y1], [x0, y0]]
    return transform_geom(grid.crs, "EPSG:4326", {"type": "Polygon", "coordinates": [ring]})


def compare_two(
    before: dict,
    after: dict,
    grid: Grid,
    *,
    index: str = "ndvi",
    threshold: float = 0.2,
    before_label: str = "before",
    after_label: str = "after",
    extra_indices: Iterable[str] = (),
    sector_grid: tuple[int, int] = (3, 3),
    moderate_threshold: float | None = None,
) -> dict[str, Any]:
    """Full comparison of two loaded scenes on the same grid.

    Returns class areas (decrease / increase / unchanged / not comparable), percentages, index
    medians and their change, a delta histogram, per-sector statistics, a per-index summary for
    every index available in both scenes, and plain-language findings built only from these numbers.

    With `moderate_threshold` (0 < m < threshold) a "moderate" class (m <= |Δ| < threshold, either direction)
    is split out of "no significant change". Decrease / increase are unaffected by it.
    """
    if moderate_threshold is not None and not (0 < moderate_threshold < threshold):
        raise ValueError("moderate_threshold must be greater than 0 and smaller than threshold.")
    comp = compare_scenes(before, after, grid, threshold=threshold, index=index)
    inside = before.get("inside")
    if inside is None:
        inside = np.ones((grid.height, grid.width), dtype=bool)
    valid = comp["valid"]
    loss, gain = comp["loss_mask"], comp["gain_mask"]
    signed = comp["signed_delta"]
    absd = np.abs(np.nan_to_num(signed))
    if moderate_threshold is not None:
        moderate = comp["meaningful"] & ~comp["changed_mask"] & (absd >= moderate_threshold)
    else:
        moderate = np.zeros_like(valid)
    unchanged = valid & ~comp["changed_mask"] & ~moderate
    not_comparable = inside & ~valid
    n_inside = int(inside.sum())
    n_valid = int(valid.sum())
    defn = INDEX_DEFINITIONS[index]

    def pct(n: int, d: int) -> float:
        return round(100.0 * n / d, 3) if d else 0.0

    class_defs = [
        ("decrease", f"Decrease ({SIGNAL_LABELS.get(defn['decrease'], defn['decrease'])})", loss),
        ("increase", f"Increase ({SIGNAL_LABELS.get(defn['increase'], defn['increase'])})", gain),
    ]
    if moderate_threshold is not None:
        class_defs.append(("moderate", f"Moderate change ({moderate_threshold:g} ≤ |Δ| < {threshold:g})", moderate))
    class_defs += [
        ("unchanged", f"No significant change (|Δ| < {moderate_threshold if moderate_threshold is not None else threshold:g}{', or no plants on both dates' if index == 'ndvi' else ''})", unchanged),
        ("not_comparable", "Not comparable (cloud/shadow/nodata in either date)", not_comparable),
    ]
    classes = []
    for key, label, mask in class_defs:
        n = int(mask.sum())
        classes.append({"class": key, "label": label, "pixels": n, "area_ha": round(_ha(n, grid), 3),
                        "pct_of_comparable": pct(n, n_valid) if key != "not_comparable" else None,
                        "pct_of_roi": pct(n, n_inside)})

    b_arr = before["indices"][index]
    a_arr = after["indices"][index]
    med_b, med_a = _median(b_arr, valid), _median(a_arr, valid)
    dvals = signed[valid & np.isfinite(signed)]
    edges = np.round(np.arange(-1.0, 1.0001, 0.05), 3)
    counts, _ = np.histogram(np.clip(dvals, -1, 1), bins=edges) if dvals.size else (np.zeros(len(edges) - 1, int), None)
    histogram = [{"delta_from": float(edges[i]), "delta_to": float(edges[i + 1]), "pixels": int(counts[i]),
                  "area_ha": round(_ha(int(counts[i]), grid), 3)} for i in range(len(counts))]

    sectors = []
    for sec in sector_masks(grid, inside, *sector_grid):
        m = sec["mask"]
        nv = int((m & valid).sum())
        nl, ng, nm = int((m & loss).sum()), int((m & gain).sum()), int((m & moderate).sum())
        sectors.append({
            "sector": sec["name"], "window": sec["window"], "row": sec["row"], "col": sec["col"],
            "roi_area_ha": round(_ha(int(m.sum()), grid), 3),
            "comparable_pct": pct(nv, int(m.sum())),
            "decrease_ha": round(_ha(nl, grid), 3), "increase_ha": round(_ha(ng, grid), 3),
            "decrease_pct": pct(nl, nv), "increase_pct": pct(ng, nv), "changed_pct": pct(nl + ng, nv),
            "moderate_ha": round(_ha(nm, grid), 3), "moderate_pct": pct(nm, nv),
            "unchanged_pct": pct(int((m & unchanged).sum()), nv),
            f"{index}_median_before": _round(_median(b_arr, m & valid)),
            f"{index}_median_after": _round(_median(a_arr, m & valid)),
        })

    per_index = []
    for name in dict.fromkeys([index, *extra_indices]):
        if name not in before.get("indices", {}) or name not in after.get("indices", {}):
            continue
        bi, ai = before["indices"][name], after["indices"][name]
        ok = before["valid"] & after["valid"] & np.isfinite(bi) & np.isfinite(ai)
        mb, ma = _median(bi, ok), _median(ai, ok)
        d = (ai - bi)[ok]
        per_index.append({
            "index": INDEX_DEFINITIONS[name]["label"], "key": name,
            "median_before": _round(mb), "median_after": _round(ma),
            "median_change": _round(ma - mb) if mb is not None and ma is not None else None,
            "pct_change_of_median": _round(100.0 * (ma - mb) / abs(mb), 2) if mb not in (None, 0) and ma is not None else None,
            "pct_pixels_decrease": pct(int((d <= -threshold).sum()), int(d.size)),
            "pct_pixels_increase": pct(int((d >= threshold).sum()), int(d.size)),
        })

    summary = {
        "index": index, "index_label": defn["label"], "threshold": threshold,
        "before": before_label, "after": after_label,
        "roi_area_ha": round(_ha(n_inside, grid), 3), "comparable_area_ha": round(_ha(n_valid, grid), 3),
        "comparable_pct_of_roi": pct(n_valid, n_inside),
        "decrease_ha": round(_ha(int(loss.sum()), grid), 3), "increase_ha": round(_ha(int(gain.sum()), grid), 3),
        "unchanged_ha": round(_ha(int(unchanged.sum()), grid), 3),
        "moderate_threshold": moderate_threshold,
        "moderate_ha": round(_ha(int(moderate.sum()), grid), 3),
        "moderate_decrease_ha": round(_ha(int((moderate & (np.nan_to_num(signed) < 0)).sum()), grid), 3),
        "moderate_increase_ha": round(_ha(int((moderate & (np.nan_to_num(signed) > 0)).sum()), grid), 3),
        "not_comparable_ha": round(_ha(int(not_comparable.sum()), grid), 3),
        "not_comparable_pct_of_roi": pct(int(not_comparable.sum()), n_inside),
        "affected_pct_of_roi": pct(int(loss.sum() + gain.sum()), n_inside),
        "changed_pct": pct(int(loss.sum() + gain.sum()), n_valid),
        "net_change_ha": round(_ha(int(gain.sum()) - int(loss.sum()), grid), 3),
        "median_before": _round(med_b), "median_after": _round(med_a),
        "median_change": _round(med_a - med_b) if med_b is not None and med_a is not None else None,
        "pct_change_of_median": _round(100.0 * (med_a - med_b) / abs(med_b), 2) if med_b not in (None, 0) and med_a is not None else None,
        "mean_signed_change": _round(comp["mean_signed_change"]),
        "cell_m": round(grid.resolution_m, 2),
    }
    return {
        "summary": summary, "classes": classes, "histogram": histogram, "sectors": sectors, "per_index": per_index,
        "findings": findings(summary, sectors, per_index, classes),
        "masks": {"decrease": loss, "increase": gain, "moderate": moderate, "unchanged": unchanged,
                  "not_comparable": not_comparable, "valid": valid, "inside": inside},
        "signed_delta": signed, "diverging": comp["diverging"],
    }


def _round(v: float | None, nd: int = 4) -> float | None:
    return None if v is None else round(float(v), nd)


def findings(summary: dict, sectors: list[dict], per_index: list[dict], classes: list[dict]) -> list[str]:
    """Plain-language statements generated only from the computed numbers."""
    s = summary
    idx = s["index_label"]
    out = [f"Between {s['before']} and {s['after']}, {s['comparable_pct_of_roi']:.1f}% of the ROI "
           f"({s['comparable_area_ha']:.1f} ha) was cloud-free in both images and could be compared."]
    if s["comparable_area_ha"] <= 0:
        return out + ["No pixels could be compared, so no change can be reported."]
    out.append(f"{idx} decreased by at least {s['threshold']:g} on {s['decrease_ha']:.1f} ha and increased by at least "
               f"{s['threshold']:g} on {s['increase_ha']:.1f} ha; {100 - s['changed_pct']:.1f}% of the comparable area showed no "
               f"significant change.")
    if s.get("moderate_threshold") is not None:
        out.append(f"A further {s['moderate_ha']:.1f} ha changed moderately ({s['moderate_threshold']:g} ≤ |Δ| < {s['threshold']:g}): "
                   f"{s['moderate_decrease_ha']:.1f} ha downward and {s['moderate_increase_ha']:.1f} ha upward.")
    if s["median_before"] is not None and s["median_after"] is not None:
        direction = "fell" if s["median_change"] < 0 else "rose" if s["median_change"] > 0 else "stayed"
        pct_txt = f" ({s['pct_change_of_median']:+.1f}%)" if s["pct_change_of_median"] is not None else ""
        if direction == "stayed":
            out.append(f"The median {idx} over comparable pixels was {s['median_before']:.3f} on both dates.")
        else:
            out.append(f"The median {idx} over comparable pixels {direction} from {s['median_before']:.3f} to {s['median_after']:.3f}{pct_txt}.")
    ranked = sorted([x for x in sectors if x["comparable_pct"] > 0], key=lambda x: x["changed_pct"], reverse=True)
    if ranked and ranked[0]["changed_pct"] > 0:
        top = ranked[0]
        main = "decrease" if top["decrease_ha"] >= top["increase_ha"] else "increase"
        out.append(f"The most changed part of the ROI is the {top['sector']} sector: {top['changed_pct']:.1f}% of its comparable area "
                   f"changed, mostly {main} ({top['decrease_ha']:.1f} ha decrease, {top['increase_ha']:.1f} ha increase).")
        quiet = [x["sector"] for x in ranked if x["changed_pct"] < 0.5]
        if quiet:
            out.append("Sectors with almost no change (<0.5%): " + ", ".join(quiet) + ".")
        elif len(ranked) > 1:
            low = ranked[-1]
            out.append(f"The most stable sector is {low['sector']} ({low['changed_pct']:.1f}% of its comparable area changed).")
    for row in per_index:
        if row["key"] == s["index"] or row["median_change"] is None:
            continue
        out.append(f"{row['index']} median changed by {row['median_change']:+.3f} ({row['median_before']:.3f} → {row['median_after']:.3f}).")
    nc = next((c for c in classes if c["class"] == "not_comparable"), None)
    if nc and nc["pct_of_roi"] > 20:
        out.append(f"Caution: {nc['pct_of_roi']:.1f}% of the ROI was masked in at least one image, so results cover only part of the area.")
    return out


def change_timeline(
    scenes_in_order: list[tuple[str, dict]],
    grid: Grid,
    *,
    index: str = "ndvi",
    threshold: float = 0.2,
    sector_grid: tuple[int, int] | None = None,
) -> dict[str, Any]:
    """Per-pixel history across consecutive observations.

    Returns rasters: `last_change` (0 = never changed, k = changed in period k, i.e. between date k-1 and k;
    the most recent period wins), `first_change`, `change_count` (number of periods with |Δ| >= threshold),
    `direction_last` (-1 decrease, +1 increase, 0 none), `ever_valid`, plus a per-period area table.
    With `sector_grid=(rows, cols)` it also returns `sector_periods`: decrease / increase area per sector and period.
    """
    if len(scenes_in_order) < 2:
        raise ValueError("At least two observations are needed for a change timeline.")
    shape = (grid.height, grid.width)
    last = np.zeros(shape, dtype=np.int16)
    first = np.zeros(shape, dtype=np.int16)
    count = np.zeros(shape, dtype=np.int16)
    direction = np.zeros(shape, dtype=np.int8)
    ever_valid = np.zeros(shape, dtype=bool)
    periods = []
    sector_periods: list[dict] = []
    inside0 = scenes_in_order[0][1].get("inside")
    secs = sector_masks(grid, inside0 if inside0 is not None else np.ones(shape, dtype=bool), *sector_grid) if sector_grid else []
    for k in range(1, len(scenes_in_order)):
        (lb, sb), (la, sa) = scenes_in_order[k - 1], scenes_in_order[k]
        try:
            comp = compare_scenes(sb, sa, grid, threshold=threshold, index=index)
        except RuntimeError as exc:
            periods.append({"period": k, "from": lb, "to": la, "error": str(exc)})
            continue
        ch = comp["changed_mask"]
        ever_valid |= comp["valid"]
        last[ch] = k
        first[(first == 0) & ch] = k
        count[ch] += 1
        direction[comp["loss_mask"]] = -1
        direction[comp["gain_mask"]] = 1
        periods.append({"period": k, "from": lb, "to": la,
                        "decrease_ha": round(_ha(int(comp["loss_mask"].sum()), grid), 3),
                        "increase_ha": round(_ha(int(comp["gain_mask"].sum()), grid), 3),
                        "changed_pct": round(comp["changed_pct"], 3),
                        "comparable_ha": round(_ha(comp["valid_pixels"], grid), 3)})
        for sec in secs:
            m = sec["mask"]
            nv = int((m & comp["valid"]).sum())
            nl, ng = int((m & comp["loss_mask"]).sum()), int((m & comp["gain_mask"]).sum())
            sector_periods.append({"sector": sec["name"], "period": k, "from": lb, "to": la,
                                   "decrease_ha": round(_ha(nl, grid), 3), "increase_ha": round(_ha(ng, grid), 3),
                                   "changed_pct": round(100.0 * (nl + ng) / nv, 3) if nv else None,
                                   "comparable_pct": round(100.0 * nv / int(m.sum()), 1) if m.any() else 0.0})
    inside = scenes_in_order[0][1].get("inside")
    if inside is None:
        inside = np.ones(shape, dtype=bool)
    n_periods = len(scenes_in_order) - 1
    repeat = inside & (count >= 2)
    return {
        "last_change": last, "first_change": first, "change_count": count, "direction_last": direction,
        "ever_valid": ever_valid & inside, "inside": inside, "periods": periods, "n_periods": n_periods,
        "labels": [lbl for lbl, _ in scenes_in_order], "sector_periods": sector_periods,
        "summary": {
            "ever_changed_ha": round(_ha(int((inside & (count > 0)).sum()), grid), 3),
            "changed_repeatedly_ha": round(_ha(int(repeat.sum()), grid), 3),
            "never_changed_ha": round(_ha(int((inside & ever_valid & (count == 0)).sum()), grid), 3),
            "never_comparable_ha": round(_ha(int((inside & ~ever_valid).sum()), grid), 3),
        },
    }


def period_palette(n: int) -> list[tuple[int, int, int]]:
    """Distinct colours for change periods 1..n (viridis-like, colour-blind friendly ordering)."""
    anchors = np.array([[68, 1, 84], [59, 82, 139], [33, 145, 140], [94, 201, 98], [253, 231, 37]], dtype=float)
    if n <= 1:
        return [tuple(int(v) for v in anchors[2])]
    out = []
    for i in range(n):
        t = i / (n - 1) * (len(anchors) - 1)
        lo = int(np.floor(t))
        hi = min(lo + 1, len(anchors) - 1)
        c = anchors[lo] + (anchors[hi] - anchors[lo]) * (t - lo)
        out.append(tuple(int(round(v)) for v in c))
    return out


def timeline_rgba(code: np.ndarray, n: int, alpha: int = 200) -> np.ndarray:
    """RGBA image colouring pixels by period code 1..n (0 transparent)."""
    rgba = np.zeros((*code.shape, 4), dtype=np.uint8)
    for k, colour in enumerate(period_palette(n), start=1):
        m = code == k
        rgba[m, :3] = colour
        rgba[m, 3] = alpha
    return rgba


def count_rgba(count: np.ndarray, alpha: int = 200) -> np.ndarray:
    """Yellow (changed once) to dark red (changed in many periods); 0 transparent."""
    rgba = np.zeros((*count.shape, 4), dtype=np.uint8)
    cmax = max(int(count.max()), 1)
    lo, hi = np.array([255, 237, 160]), np.array([177, 0, 38])
    for k in range(1, cmax + 1):
        t = (k - 1) / max(cmax - 1, 1)
        rgba[count == k, :3] = (lo + (hi - lo) * t).astype(np.uint8)
        rgba[count == k, 3] = alpha
    return rgba


# Configurable change colour schemes. Keys: decrease, increase, moderate, unchanged, not_comparable.
CHANGE_PALETTES: dict[str, dict[str, tuple[int, int, int]]] = {
    "Standard (red / green / yellow / grey)": {
        "decrease": (215, 25, 28), "increase": (26, 150, 65), "moderate": (250, 200, 30),
        "unchanged": (205, 205, 205), "not_comparable": (70, 70, 70)},
    "Colour-blind safe (orange / blue / yellow / grey)": {
        "decrease": (230, 97, 1), "increase": (33, 102, 172), "moderate": (240, 228, 66),
        "unchanged": (205, 205, 205), "not_comparable": (70, 70, 70)},
    "High contrast (magenta / cyan / yellow / grey)": {
        "decrease": (200, 0, 140), "increase": (0, 170, 200), "moderate": (255, 215, 0),
        "unchanged": (215, 215, 215), "not_comparable": (40, 40, 40)},
}
DEFAULT_PALETTE = "Standard (red / green / yellow / grey)"
_LEGACY = {"decrease": (215, 25, 28), "increase": (26, 150, 65), "moderate": (250, 200, 30), "not_comparable": (120, 120, 120)}


def palette_hex(palette: str | dict | None = None) -> dict[str, str]:
    pal = CHANGE_PALETTES.get(palette, CHANGE_PALETTES[DEFAULT_PALETTE]) if not isinstance(palette, dict) else palette
    return {k: "#%02x%02x%02x" % v for k, v in pal.items()}


def class_rgba(masks: dict[str, np.ndarray], alpha: int = 190, palette: str | dict | None = None,
               show_unchanged: bool = False) -> np.ndarray:
    """Colour change classes. Default: decrease red, increase green, moderate yellow, not comparable grey,
    unchanged transparent (light grey with `show_unchanged`). Unavailable (not comparable) is always drawn
    darker than unchanged so the two are never confused."""
    shape = next(iter(masks.values())).shape
    rgba = np.zeros((*shape, 4), dtype=np.uint8)
    if palette is None:
        pal = dict(_LEGACY, unchanged=(205, 205, 205))
    else:
        pal = palette if isinstance(palette, dict) else CHANGE_PALETTES.get(palette, CHANGE_PALETTES[DEFAULT_PALETTE])
    order = ["not_comparable"] + (["unchanged"] if show_unchanged else []) + ["moderate", "decrease", "increase"]
    for key in order:
        m = masks.get(key)
        if m is None:
            continue
        rgba[m, :3] = pal[key]
        rgba[m, 3] = {"not_comparable": 120, "unchanged": 90}.get(key, alpha)
    return rgba


def _ramp(t: np.ndarray, stops: list[tuple[int, int, int]]) -> np.ndarray:
    """Piecewise-linear colour ramp; t in [0, 1]."""
    stops_a = np.array(stops, dtype=float)
    pos = np.clip(t, 0, 1) * (len(stops) - 1)
    lo = np.floor(pos).astype(int)
    hi = np.minimum(lo + 1, len(stops) - 1)
    f = (pos - lo)[..., None]
    return (stops_a[lo] + (stops_a[hi] - stops_a[lo]) * f).astype(np.uint8)


INTENSITY_STOPS = [(255, 255, 204), (254, 217, 118), (253, 141, 60), (227, 26, 28), (128, 0, 38)]
DIFFERENCE_STOPS = [(165, 0, 38), (244, 109, 67), (254, 224, 139), (247, 247, 247), (217, 239, 139), (102, 189, 99), (0, 104, 55)]


def intensity_rgba(signed_delta: np.ndarray, valid: np.ndarray, vmax: float = 0.5, alpha: int = 210,
                   min_abs: float = 0.0) -> np.ndarray:
    """Heatmap of change magnitude |Δ| (pale yellow = small, dark red = >= vmax). Pixels with |Δ| < min_abs
    are transparent; unavailable pixels are dark grey (never shown as "no change")."""
    absd = np.abs(np.nan_to_num(signed_delta))
    ok = valid & np.isfinite(signed_delta)
    rgba = np.zeros((*absd.shape, 4), dtype=np.uint8)
    rgba[..., :3] = _ramp(absd / max(vmax, 1e-6), INTENSITY_STOPS)
    rgba[..., 3] = np.where(ok & (absd >= min_abs), alpha, 0)
    rgba[~ok, :3] = (70, 70, 70)
    rgba[~ok, 3] = 110
    return rgba


def difference_rgba(signed_delta: np.ndarray, valid: np.ndarray, vmax: float = 0.5, alpha: int = 220,
                    inside: np.ndarray | None = None) -> np.ndarray:
    """Signed difference map (after − before): red = decrease, white = ~0, green = increase; unavailable dark grey."""
    ok = valid & np.isfinite(signed_delta)
    t = (np.clip(np.nan_to_num(signed_delta) / max(vmax, 1e-6), -1, 1) + 1) / 2
    rgba = np.zeros((*t.shape, 4), dtype=np.uint8)
    rgba[..., :3] = _ramp(t, DIFFERENCE_STOPS)
    rgba[..., 3] = np.where(ok, alpha, 0)
    na = ~ok if inside is None else (~ok & inside)
    rgba[na, :3] = (70, 70, 70)
    rgba[na, 3] = 110
    return rgba


def ramp_legend_html(stops: list[tuple[int, int, int]], left: str, right: str, title: str) -> str:
    css = ", ".join("rgb({},{},{})".format(*c) for c in stops)
    return (f"<div style='font-size:0.8rem'>{title}: {left} <span style='display:inline-block;width:200px;height:10px;"
            f"background:linear-gradient(90deg,{css});vertical-align:middle;margin:0 6px'></span>{right} "
            f"&nbsp; <span style='color:#464646'>■</span> unavailable (cloud / nodata)</div>")


def change_boundaries(masks: dict[str, np.ndarray], grid: Grid, *, signed_delta: np.ndarray | None = None,
                      min_pixels: int = 4, classes: Iterable[str] = ("decrease", "increase", "moderate"),
                      max_polygons: int = 400, sectors: list[dict] | None = None) -> list[dict]:
    """Vectorise change-class masks into outline polygons (WGS84 GeoJSON) with per-polygon statistics.

    Each record: class, area_ha, n_pixels, mean / min / max Δ inside the polygon (exact, from a rasterised
    label image), centroid lat/lon, sector name (if `sectors` given) and geometry. Patches smaller than
    `min_pixels` are removed with a sieve filter first (they stay in the raster statistics).
    """
    from rasterio.features import rasterize, shapes, sieve
    from shapely.geometry import mapping, shape as shp_shape

    from .geo import make_valid_geom, to_wgs84_geojson

    records: list[dict] = []
    polys = []
    for cls in classes:
        m = masks.get(cls)
        if m is None or not m.any():
            continue
        u8 = m.astype(np.uint8)
        cleaned = sieve(u8, size=max(1, min_pixels), connectivity=8) if min_pixels > 1 else u8
        for geom, val in shapes(cleaned, mask=cleaned.astype(bool), transform=grid.transform, connectivity=8):
            if val != 1:
                continue
            poly = make_valid_geom(shp_shape(geom))
            if poly.is_empty:
                continue
            n_px = int(round(poly.area / grid.pixel_area_m2))
            if n_px < min_pixels:
                continue
            polys.append((cls, poly, n_px))
    polys.sort(key=lambda t: t[2], reverse=True)
    polys = polys[:max_polygons]
    stats: dict[int, dict] = {}
    if polys and signed_delta is not None:
        labels = rasterize([(mapping(p), i + 1) for i, (_, p, _) in enumerate(polys)], out_shape=(grid.height, grid.width),
                           transform=grid.transform, fill=0, dtype="int32", all_touched=False)
        d = np.nan_to_num(signed_delta)
        ok = (labels > 0) & np.isfinite(signed_delta)
        lab = labels[ok]
        vals = d[ok]
        n = np.bincount(lab, minlength=len(polys) + 1)
        ssum = np.bincount(lab, weights=vals, minlength=len(polys) + 1)
        order = np.argsort(lab, kind="stable")
        lab_s, val_s = lab[order], vals[order]
        bounds = np.searchsorted(lab_s, np.arange(1, len(polys) + 2))
        for i in range(1, len(polys) + 1):
            if n[i]:
                seg = val_s[bounds[i - 1]:bounds[i]]
                stats[i] = {"mean_delta": round(float(ssum[i] / n[i]), 4), "min_delta": round(float(seg.min()), 4),
                            "max_delta": round(float(seg.max()), 4)}
    from rasterio.warp import transform as warp_transform

    for i, (cls, poly, n_px) in enumerate(polys, start=1):
        c = poly.representative_point()
        lon, lat = warp_transform(grid.crs, "EPSG:4326", [c.x], [c.y])
        sector = None
        if sectors:
            t = grid.transform
            col, row = int((c.x - t.c) / t.a), int((c.y - t.f) / t.e)
            for sec in sectors:
                r0, r1, c0, c1 = sec["window"]
                if r0 <= row < r1 and c0 <= col < c1:
                    sector = sec.get("sector") or sec.get("name")
                    break
        rec = {"id": f"{cls[:3].upper()}-{i:03d}", "class": cls, "n_pixels": n_px, "area_ha": round(_ha(n_px, grid), 3),
               "lat": round(lat[0], 6), "lon": round(lon[0], 6), "sector": sector,
               "geometry": to_wgs84_geojson(poly, grid.crs.to_epsg() or grid.crs.to_wkt())}
        rec.update(stats.get(i, {}))
        records.append(rec)
    return records


def pixel_at(grid: Grid, lat: float, lon: float) -> tuple[int, int] | None:
    """Row/col of the analysis-grid cell containing a WGS84 point (None if outside the grid)."""
    from rasterio.warp import transform as warp_transform

    xs, ys = warp_transform("EPSG:4326", grid.crs, [lon], [lat])
    t = grid.transform
    col = int(np.floor((xs[0] - t.c) / t.a))
    row = int(np.floor((ys[0] - t.f) / t.e))
    if 0 <= row < grid.height and 0 <= col < grid.width:
        return row, col
    return None


def classify_delta(delta: float | None, threshold: float, moderate_threshold: float | None = None) -> str:
    if delta is None or not np.isfinite(delta):
        return "not_comparable"
    if delta <= -threshold:
        return "decrease"
    if delta >= threshold:
        return "increase"
    if moderate_threshold is not None and abs(delta) >= moderate_threshold:
        return "moderate"
    return "unchanged"


def inspect_point(lat: float, lon: float, scenes_in_order: list[tuple[str, dict]], grid: Grid, *, index: str,
                  threshold: float, moderate_threshold: float | None = None, before_label: str | None = None,
                  after_label: str | None = None, sectors: list[dict] | None = None,
                  min_abs_for_pct: float = 0.05) -> dict[str, Any]:
    """Values of every index at one clicked location for every processed date, and the before → after change.

    Pixel values are read from the run's own loaded rasters (no resampling beyond the analysis grid).
    A date where the pixel was cloud/shadow/nodata is reported as unavailable, not as zero. Percent change is
    only reported when |before| >= `min_abs_for_pct` (near-zero index values make percentages meaningless).
    """
    rc = pixel_at(grid, lat, lon)
    out: dict[str, Any] = {"lat": round(lat, 6), "lon": round(lon, 6), "index": index, "threshold": threshold,
                           "moderate_threshold": moderate_threshold, "cell_m": round(grid.resolution_m, 2)}
    if rc is None:
        out.update(status="outside_grid", message="This location is outside the analysis area.")
        return out
    row, col = rc
    t = grid.transform
    out.update(row=row, col=col, x=round(t.c + (col + 0.5) * t.a, 2), y=round(t.f + (row + 0.5) * t.e, 2), crs=str(grid.crs))
    inside = scenes_in_order[0][1].get("inside")
    if inside is not None and not bool(inside[row, col]):
        out.update(status="outside_roi", message="This location is outside the ROI polygon.")
        return out
    series = []
    names: list[str] = []
    for lbl, sc in scenes_in_order:
        ok = bool(sc["valid"][row, col])
        rec: dict[str, Any] = {"date": lbl, "available": ok}
        for name, arr in sc.get("indices", {}).items():
            v = float(arr[row, col])
            rec[name] = round(v, 4) if ok and np.isfinite(v) else None
            if name not in names:
                names.append(name)
        series.append(rec)
    out["series"] = series
    out["indices"] = names
    labels = [lbl for lbl, _ in scenes_in_order]
    b_lbl = before_label if before_label in labels else labels[0]
    a_lbl = after_label if after_label in labels else labels[-1]
    b = next(r for r in series if r["date"] == b_lbl)
    a = next(r for r in series if r["date"] == a_lbl)
    changes = []
    for name in names:
        vb, va = b.get(name), a.get(name)
        d = None if vb is None or va is None else round(va - vb, 4)
        pct = round(100.0 * d / abs(vb), 2) if d is not None and abs(vb) >= min_abs_for_pct else None
        changes.append({"index": name, "label": INDEX_DEFINITIONS.get(name, {}).get("label", name.upper()),
                        "before": vb, "after": va, "abs_change": d, "pct_change": pct,
                        "class": classify_delta(d, threshold, moderate_threshold) if name == index else None})
    main = next((c for c in changes if c["index"] == index), None)
    out.update(status="ok", before=b_lbl, after=a_lbl, changes=changes,
               classification=main["class"] if main else "not_comparable",
               reason=(None if main and main["class"] != "not_comparable" else
                       "masked (cloud, shadow or nodata) on " + " and ".join(x for x, r in ((b_lbl, b), (a_lbl, a)) if not r["available"])
                       if not (b["available"] and a["available"]) else None))
    if sectors:
        for sec in sectors:
            r0, r1, c0, c1 = sec["window"]
            if r0 <= row < r1 and c0 <= col < c1:
                out["sector"] = sec.get("sector") or sec.get("name")
                break
    hist = [r.get(index) for r in series]
    deltas = [(labels[i - 1], labels[i], round(hist[i] - hist[i - 1], 4)) for i in range(1, len(hist))
              if hist[i] is not None and hist[i - 1] is not None]
    out["period_changes"] = [{"from": f, "to": t_, "delta": d, "class": classify_delta(d, threshold, moderate_threshold)} for f, t_, d in deltas]
    out["available_dates"] = sum(1 for r in series if r["available"])
    return out


def animation_gif(frames: list[tuple[str, np.ndarray]], *, inside: np.ndarray | None = None, duration_ms: int = 900,
                  max_side: int = 640, overlays: list[np.ndarray | None] | None = None) -> bytes:
    """Animated GIF of the run's real RGB frames (date stamped). Optional RGBA overlays are alpha-blended
    per frame (e.g. change since the previous date). Pixels outside the ROI are dimmed."""
    from io import BytesIO

    from PIL import Image, ImageDraw

    if not frames:
        raise ValueError("No frames to animate.")
    imgs = []
    for i, (label, rgb) in enumerate(frames):
        base = np.asarray(rgb[..., :3], dtype=np.uint8).copy()
        if inside is not None:
            base[~inside] = (base[~inside] * 0.35).astype(np.uint8)
        if overlays and i < len(overlays) and overlays[i] is not None:
            ov = overlays[i].astype(float)
            a = ov[..., 3:4] / 255.0
            base = (base * (1 - a) + ov[..., :3] * a).astype(np.uint8)
        im = Image.fromarray(base)
        scale = max_side / max(im.size)
        if scale < 1:
            im = im.resize((max(1, int(im.width * scale)), max(1, int(im.height * scale))), Image.NEAREST)
        draw = ImageDraw.Draw(im)
        draw.rectangle([0, 0, 8 + 7 * len(label), 16], fill=(0, 0, 0))
        draw.text((4, 3), label, fill=(255, 255, 255))
        imgs.append(im.convert("P", palette=Image.ADAPTIVE))
    buf = BytesIO()
    imgs[0].save(buf, format="GIF", save_all=True, append_images=imgs[1:], duration=duration_ms, loop=0)
    return buf.getvalue()


def observation_timeline(found: dict, chosen: list, usable: list, log: list[dict] | None = None) -> list[dict]:
    """One row per catalogued observation with its status in this run: processed, excluded (with reason) or
    not selected; plus quarters with no observation at all (`gap`). Used for the chronological timeline."""
    used = {o.item_id for o in usable}
    picked = {o.item_id for o in chosen}
    reasons = {}
    for r in log or []:
        iid = r.get("item_id") or r.get("id")
        if iid:
            note = r.get("status") or ""
            if r.get("clear_fraction") is not None:
                note += f" (ROI clear {100 * r['clear_fraction']:.0f}%)"
            if r.get("error"):
                note += f": {r['error'][:120]}"
            reasons[iid] = note
    rows = []
    for o in found.get("observations", []):
        status = "processed" if o.item_id in used else "excluded" if o.item_id in picked else "not selected"
        rows.append({"date": o.date, "item_id": o.item_id, "status": status, "cloud_cover_pct": o.cloud_cover_pct,
                     "platform": o.platform, "note": reasons.get(o.item_id) if status == "excluded" else None})
    for g in found.get("gaps_quarter", []) or []:
        try:
            y, q = g.split("-Q")
            m = (int(q) - 1) * 3 + 2
            rows.append({"date": f"{int(y)}-{m:02d}-15", "item_id": None, "status": "no observation in quarter", "note": g})
        except ValueError:
            continue
    rows.sort(key=lambda r: r["date"])
    return rows


def key_insights(cmp: dict, boundaries: list[dict] | None = None, timeline: dict | None = None, max_items: int = 6) -> list[str]:
    """Short plain-language statements built only from computed results (no fixed text with invented numbers).

    Answers: did the index rise or fall, what share changed significantly, which region changed most / least,
    which patches to inspect first, and whether missing data limits the result."""
    s = cmp["summary"]
    idx = s["index_label"]
    out: list[str] = []
    if s["comparable_area_ha"] <= 0:
        return ["No part of the area was cloud-free on both dates, so nothing could be compared."]
    if s["median_change"] is not None:
        word = "fell" if s["median_change"] < 0 else "rose" if s["median_change"] > 0 else "did not change"
        pct = f" ({s['pct_change_of_median']:+.1f}%)" if s["pct_change_of_median"] is not None else ""
        out.append(f"Typical {idx} {word}: {s['median_before']:.3f} → {s['median_after']:.3f}{pct}.")
    out.append(f"{s['changed_pct']:.1f}% of the compared area changed significantly: {s['decrease_ha']:,.1f} ha decreased, "
               f"{s['increase_ha']:,.1f} ha increased.")
    secs = [x for x in cmp["sectors"] if x["comparable_pct"] > 0]
    if len(secs) > 1:
        hi = max(secs, key=lambda x: x["changed_pct"])
        lo = min(secs, key=lambda x: x["changed_pct"])
        main = "mostly decrease" if hi["decrease_ha"] >= hi["increase_ha"] else "mostly increase"
        out.append(f"Most change: {hi['sector']} ({hi['changed_pct']:.1f}%, {main}). Most stable: {lo['sector']} ({lo['changed_pct']:.1f}%).")
    if timeline:
        ok = [p for p in timeline.get("periods", []) if "error" not in p]
        if len(ok) > 1:
            top = max(ok, key=lambda p: p["decrease_ha"] + p["increase_ha"])
            out.append(f"Biggest change between consecutive images: {top['from']} → {top['to']} "
                       f"({top['decrease_ha'] + top['increase_ha']:,.1f} ha).")
    if boundaries:
        strong = [b for b in boundaries if b["class"] in ("decrease", "increase")]
        if strong:
            top = sorted(strong, key=lambda b: b["area_ha"], reverse=True)[:3]
            out.append("Inspect first: " + "; ".join(
                f"{b['id']} ({b['class']}, {b['area_ha']:.1f} ha, {b['lat']:.4f}, {b['lon']:.4f}"
                + (f", {b['sector']}" if b.get("sector") else "") + ")" for b in top) + ".")
    if s.get("not_comparable_pct_of_roi", 0) > 20:
        out.append(f"Caution: {s['not_comparable_pct_of_roi']:.0f}% of the area had no usable data on one of the dates.")
    return out[:max_items]


__all__ = ["key_insights", "compare_two", "change_timeline", "sector_masks", "sector_polygon", "findings", "period_palette",
           "timeline_rgba", "count_rgba", "class_rgba", "CHANGE_PALETTES", "DEFAULT_PALETTE", "palette_hex",
           "intensity_rgba", "difference_rgba", "ramp_legend_html", "change_boundaries", "pixel_at", "classify_delta",
           "inspect_point", "animation_gif", "observation_timeline", "INTENSITY_STOPS", "DIFFERENCE_STOPS"]
