"""Compact legends, index explanations and tooltip texts for the dashboard.

Every legend is built from the same palette / range / threshold objects that draw the map or chart, so a legend
can never disagree with what is shown. Texts are short; the scientific names (NDVI, NDWI, …) are kept and explained.
"""
from __future__ import annotations

from html import escape

import numpy as np

from .sensors import INDEX_DEFINITIONS

# Short, index-specific meanings (a higher value does not mean the same thing for every index).
INDEX_HELP: dict[str, dict[str, str]] = {
    "ndvi": {"name": "NDVI · vegetation index",
             "what": "Vegetation index: how much green, healthy vegetation the surface shows (−1 to 1).",
             "high": "more green vegetation", "low": "little or no vegetation (built-up, bare soil, water)",
             "increase": "vegetation signal became stronger (greening, crops, regrowth)",
             "decrease": "vegetation signal became weaker (clearing, construction, harvest, drought)"},
    "ndwi": {"name": "NDWI · water index",
             "what": "Water index: highlights open water and wet surfaces (−1 to 1).",
             "high": "open water or very wet surface", "low": "dry land or vegetation",
             "increase": "surface became wetter or water appeared",
             "decrease": "surface became drier or water receded"},
    "mndwi": {"name": "MNDWI · modified water index",
              "what": "Modified water index using shortwave infrared; separates water from built-up areas better than NDWI.",
              "high": "open water", "low": "land",
              "increase": "water appeared or expanded", "decrease": "water receded or dried"},
    "ndbi": {"name": "NDBI · built-up index",
             "what": "Built-up index: higher for roofs, roads and bare soil, lower for vegetation and water.",
             "high": "built-up or bare surface", "low": "vegetation or water",
             "increase": "surface became more built-up or bare", "decrease": "surface became less built-up (e.g. vegetation)"},
}

# Consistent series colours for index time-series charts (also used in their legends).
INDEX_COLORS = {"NDVI": "#2ca25f", "NDWI": "#3182bd", "MNDWI": "#17becf", "NDBI": "#e6550d"}

TIPS = {
    "total_area": "Size of the selected area on the map.",
    "period": "Length of the date range you chose in the sidebar.",
    "images": "Unique satellite images found for the area and dates after removing duplicates.",
    "changes_detected": "Change records stored in the local database (all areas and runs).",
    "changes_review": "Stored changes that are not yet marked resolved.",
    "cloud": "Share of the whole satellite image covered by cloud (provider metadata). Clouds over your area are also masked per pixel.",
    "resolution": "Ground size of one image pixel: smaller means more geographic detail.",
    "area_compared": "Part of the selected area that was cloud-free in both dates, so it could be compared.",
    "significant": "Pixels where the index changed by at least the significant change level between the two dates.",
    "moderate": "Pixels with a smaller change: at least the moderate level but below the significant level.",
    "stable": "Pixels where the change stayed below the levels above.",
    "unavailable": "Pixels hidden by cloud, shadow or missing data in either date. They are not counted as stable.",
    "threshold": "Minimum change in index value (e.g. NDVI 0.20) that counts as a significant change.",
    "moderate_threshold": "Smaller change level shown in yellow; must be below the significant level.",
    "net_change": "Increased area minus decreased area.",
    "coverage": "Share of the selected area inside the satellite image footprint.",
    "baseline": "ESA processing version of the image; versions 04.00+ need a reflectance offset, applied automatically.",
}


def index_help(index: str) -> str:
    h = INDEX_HELP.get(index)
    return h["what"] if h else INDEX_DEFINITIONS.get(index, {}).get("description", index)


def _swatch(color: str, border: str = "#888") -> str:
    return (f"<span style='display:inline-block;width:12px;height:12px;border-radius:2px;background:{color};"
            f"border:1px solid {border};vertical-align:middle'></span>")


def _table(rows: list[list[str]], header: list[str] | None = None, title: str | None = None) -> str:
    head = ""
    if header:
        head = "<tr>" + "".join(f"<th>{escape(h)}</th>" for h in header) + "</tr>"
    body = "".join("<tr>" + "".join(f"<td>{c}</td>" for c in r) + "</tr>" for r in rows)
    cap = f"<div class='tm-legend-title'>{escape(title)}</div>" if title else ""
    return f"<div class='tm-legend'>{cap}<table>{head}{body}</table></div>"


def change_legend_html(pal_hex: dict[str, str], *, index: str, threshold: float, moderate_threshold: float | None,
                       show_unchanged: bool, summary: dict | None = None, period: str | None = None) -> str:
    """Legend table for the classified change map: colour · meaning · explanation · area (if known)."""
    label = INDEX_DEFINITIONS.get(index, {}).get("label", index.upper())
    h = INDEX_HELP.get(index, {})
    s = summary or {}
    rows = [
        ("decrease", "Decreased", f"{label} fell by ≥ {threshold:g}: {h.get('decrease', 'lower index value')}", s.get("decrease_ha")),
        ("increase", "Increased", f"{label} rose by ≥ {threshold:g}: {h.get('increase', 'higher index value')}", s.get("increase_ha")),
    ]
    if moderate_threshold is not None:
        rows.append(("moderate", "Moderate change", f"{label} changed by {moderate_threshold:g}–{threshold:g} (either direction)", s.get("moderate_ha")))
    stable_txt = f"change below {moderate_threshold if moderate_threshold is not None else threshold:g}"
    rows.append(("unchanged", "Stable" + ("" if show_unchanged else " (not coloured)"), stable_txt, s.get("unchanged_ha")))
    rows.append(("not_comparable", "No data", "cloud, shadow or missing data in either date", s.get("not_comparable_ha")))
    out = []
    for key, meaning, expl, ha in rows:
        sw = _swatch(pal_hex[key]) if (key != "unchanged" or show_unchanged) else _swatch("transparent")
        out.append([sw, f"<b>{meaning}</b>", escape(expl), f"{ha:,.1f} ha" if ha is not None else "—"])
    return _table(out, ["", "Colour means", "Explanation", "Area"], f"Change map · {period}" if period else "Change map")


def ramp_legend_html(stops: list[tuple[int, int, int]], left: str, right: str, title: str, meaning: str) -> str:
    css = ", ".join("rgb({},{},{})".format(*c) for c in stops)
    bar = (f"<span style='display:inline-block;width:160px;height:10px;background:linear-gradient(90deg,{css});"
           f"vertical-align:middle;border:1px solid #888'></span>")
    return _table([[escape(left), bar, escape(right)], [_swatch("#464646"), "No data (cloud / missing)", ""]],
                  None, f"{title} · {meaning}")


def index_scale_legend_html(index: str, vmin: float, vmax: float, cmap_name: str) -> str:
    """Legend for an index colour map: colour bar with the fixed range and what low / high values mean."""
    from matplotlib import colormaps

    cmap = colormaps[cmap_name]
    stops = ", ".join("rgb({},{},{})".format(*(int(c * 255) for c in cmap(t)[:3])) for t in np.linspace(0, 1, 7))
    h = INDEX_HELP.get(index, {})
    label = INDEX_DEFINITIONS.get(index, {}).get("label", index.upper())
    bar = (f"<span style='display:inline-block;width:160px;height:10px;background:linear-gradient(90deg,{stops});"
           f"vertical-align:middle;border:1px solid #888'></span>")
    return _table([[f"{vmin:g}", bar, f"{vmax:g}"],
                   ["low", escape(h.get("low", "")), ""], ["high", escape(h.get("high", "")), ""]],
                  None, f"{label} colours (same scale on every date)")


def series_legend_html(rows: list[dict], title: str) -> str:
    """rows: {colour, name, meaning, period, unit}. Period / Unit columns are shown only when they differ between rows;
    a value shared by every row goes into the title instead, and empty columns are dropped."""
    extra_cols, notes = [], []
    for key, head in (("period", "Period"), ("unit", "Unit")):
        vals = [str(r.get(key) or "") for r in rows]
        if not any(vals):
            continue
        if len(set(vals)) == 1:
            notes.append(vals[0])
        else:
            extra_cols.append((key, head))
    if notes:
        title = f"{title} · {' · '.join(notes)}"
    body = [[_swatch(r["colour"]), f"<b>{escape(r['name'])}</b>", escape(r.get("meaning", ""))]
            + [escape(str(r.get(k) or "")) for k, _ in extra_cols] for r in rows]
    return _table(body, ["", "Series", "Meaning"] + [h for _, h in extra_cols], title)


LEGEND_CSS = """
.tm-legend {font-size:0.76rem; margin:2px 0 6px 0;}
.tm-legend table {border-collapse:collapse; width:auto;}
.tm-legend th {font-weight:600; text-align:left; padding:1px 8px 1px 2px; opacity:0.75; border-bottom:1px solid rgba(128,128,128,0.35);}
.tm-legend td {padding:1px 8px 1px 2px; vertical-align:middle;}
.tm-legend-title {font-weight:600; font-size:0.78rem; margin-bottom:1px;}
"""

__all__ = ["INDEX_HELP", "INDEX_COLORS", "TIPS", "index_help", "change_legend_html", "ramp_legend_html",
           "index_scale_legend_html", "series_legend_html", "LEGEND_CSS"]
