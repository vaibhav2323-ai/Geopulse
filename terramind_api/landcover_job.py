"""Land-cover transition investigation (v0.6.0): job body and stored outputs.

Kept separate from spectral investigations: it reads two annual third-party land-cover maps (Impact Observatory /
Esri, io-lulc-annual-v02) and writes a run folder with `kind: "landcover"`. It does not create Change Events, because a
difference between two independently classified maps is not a GeoPulse detection.
"""
from __future__ import annotations

from datetime import datetime, timezone
import html
from typing import Any, Callable

from terramind import __version__, event_store
from terramind.geo import area_km2, roi_bounds, roi_centroid
from terramind.landcover_service import CLASSES
from terramind.landcover_transition import (
    CLASS_COLOURS, GROUP_CODES, GROUPS, UNCHANGED_COLOUR, available_years, class_rgba, find_items, findings,
    group_raster, group_rgba, read_mosaic, transition_matrix,
)
from terramind.raster_analysis import make_grid, roi_mask
from terramind.visualization import geotiff_bytes

from . import storage
from .results import _csv, _write_layer

SOURCE = ("Impact Observatory, Microsoft and Esri — 10 m Annual Land Use Land Cover (io-lulc-annual-v02), "
          "Microsoft Planetary Computer, CC-BY-4.0")


class LandcoverUnavailable(RuntimeError):
    pass


def run_landcover(investigation_id: str, req: dict, *, progress: Callable[[str, float], None] | None = None,
                  catalog: Any = None, reader: Callable | None = None) -> dict:
    progress = progress or (lambda m, f: None)
    if catalog is None:
        from terramind.landcover_service import open_landcover_catalog
        catalog = open_landcover_catalog()
    geometry = req["geometry"]
    first, last = available_years(catalog)
    ya = min(max(int(req["start"][:4]), first), last)
    yb = min(max(int(req["end"][:4]), first), last)
    if ya >= yb:
        ya = max(first, yb - 1)
    if ya >= yb:
        raise LandcoverUnavailable(f"Land-cover maps exist only for {first}–{last}; two different years are needed.")
    progress(f"Searching land-cover maps for {ya} and {yb}", 0.1)
    items_a, items_b = find_items(catalog, geometry, ya), find_items(catalog, geometry, yb)
    if not items_a or not items_b:
        raise LandcoverUnavailable(f"No land-cover map covers this area for {ya if not items_a else yb}.")
    grid = make_grid(geometry, 10.0, int(req.get("max_grid_dimension") or 1000))
    roi = roi_mask(geometry, grid)
    kw = {"reader": reader} if reader else {}
    progress(f"Reading the {ya} land-cover map", 0.3)
    a = read_mosaic(items_a, grid, **kw)
    progress(f"Reading the {yb} land-cover map", 0.55)
    b = read_mosaic(items_b, grid, **kw)
    progress("Comparing classes", 0.75)
    result = transition_matrix(a, b, roi, grid.pixel_area_m2)
    groups = group_raster(a, b, roi)

    rd = storage.run_dir(investigation_id, create=True)
    for sub in ("layers", "exports"):
        (rd / sub).mkdir(exist_ok=True)
    layers = {
        "classes_before": _write_layer(rd, f"landcover_{ya}", class_rgba(a, roi), grid),
        "classes_after": _write_layer(rd, f"landcover_{yb}", class_rgba(b, roi), grid),
        "transitions": _write_layer(rd, "landcover_transitions", group_rgba(groups), grid),
    }
    ex = rd / "exports"
    (ex / f"landcover_{ya}.tif").write_bytes(geotiff_bytes(a * roi, grid, nodata=0))
    (ex / f"landcover_{yb}.tif").write_bytes(geotiff_bytes(b * roi, grid, nodata=0))
    (ex / "landcover_transition_groups.tif").write_bytes(geotiff_bytes(groups, grid, nodata=0))
    (ex / "landcover_transitions.csv").write_text(_csv(result["transitions"]), encoding="utf-8")

    roi_id = None
    try:
        existing = event_store.find_roi_by_geometry(geometry)
        roi_id = event_store.save_roi(req["roi_name"], geometry, roi_id=existing["roi_id"] if existing else None)
    except Exception:
        pass
    lon, lat = roi_centroid(geometry)
    manifest = {
        "kind": "landcover", "investigation_id": investigation_id, "roi_id": roi_id, "software": __version__,
        "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "data_origin": "live" if reader is None else "test",
        "params": {k: req.get(k) for k in ("roi_name", "start", "end", "analysis_type")},
        "roi": {"name": req["roi_name"], "geometry": geometry, "area_km2": round(area_km2(geometry), 4),
                "bbox": list(roi_bounds(geometry)), "centroid": [lon, lat]},
        "source": SOURCE, "collection": "io-lulc-annual-v02", "available_years": [first, last],
        "year_before": ya, "year_after": yb,
        "items_before": [i.id for i in items_a], "items_after": [i.id for i in items_b],
        "grid": {"crs": str(grid.crs), "width": grid.width, "height": grid.height, "cell_size_m": round(grid.resolution_m, 2)},
        "result": result, "findings": findings(result, ya, yb),
        "legend": {"classes": [{"value": v, "label": CLASSES[v], "colour": c} for v, c in CLASS_COLOURS.items()],
                   "groups": [{"code": 1, "key": "unchanged", "label": "Same class", "colour": UNCHANGED_COLOUR}] +
                             [{"code": GROUP_CODES[k], "key": k, "label": lbl, "colour": col} for k, lbl, col, _ in GROUPS]},
        "layers": layers,
        "limitations": [
            "Both maps are model outputs from a third party; a class difference can be a classification error in either year.",
            "Annual maps summarise a whole year; they do not date a change within the year.",
            "10 m pixels: features narrower than about 20–30 m are not reliably classified.",
            "'Clouds' and nodata pixels are excluded from the comparison (reported as not comparable), not counted as unchanged.",
            f"The product is available for {first}–{last}; the requested period was clamped to these years.",
        ],
    }
    report = landcover_report_html(manifest)
    (ex / "landcover_report.html").write_text(report, encoding="utf-8")
    manifest["exports"] = [{"key": p.name, "file": p.name, "bytes": p.stat().st_size} for p in sorted(ex.iterdir())]
    storage.write_json(rd / "manifest.json", manifest)
    progress("Land-cover comparison complete", 1.0)
    return {"roi_id": roi_id, "run_id": None, "manifest": manifest}


def landcover_report_html(m: dict) -> str:
    r = m["result"]
    esc = html.escape
    rows = "".join(
        f"<tr><td>{esc(t['from'])}</td><td>{esc(t['to'])}</td><td class=n>{t['area_ha']:,.2f}</td>"
        f"<td class=n>{(t['pct_of_comparable'] or 0):.2f}</td></tr>"
        for t in r["transitions"] if t["changed"])
    groups = "".join(f"<tr><td><span class=sw style='background:{g['colour']}'></span>{esc(g['label'])}</td><td class=n>{g['area_ha']:,.2f}</td>"
                     f"<td class=n>{(g['pct_of_comparable'] or 0):.2f}</td></tr>" for g in r["groups"])
    classes = sorted(set(r["class_area_before_ha"]) | set(r["class_area_after_ha"]))
    ctab = "".join(f"<tr><td>{esc(c)}</td><td class=n>{r['class_area_before_ha'].get(c, 0):,.2f}</td><td class=n>{r['class_area_after_ha'].get(c, 0):,.2f}</td></tr>" for c in classes)
    find = "".join(f"<li>{esc(f)}</li>" for f in m["findings"])
    lim = "".join(f"<li>{esc(x)}</li>" for x in m["limitations"])
    return f"""<!DOCTYPE html><html><head><meta charset=utf-8><title>GeoPulse land-cover transition — {esc(m['roi']['name'])}</title>
<style>body{{font-family:Arial,sans-serif;max-width:900px;margin:24px auto;color:#16212e;font-size:14px}}h1{{font-size:22px}}h2{{font-size:16px;border-bottom:1px solid #ccc;padding-bottom:3px;margin-top:22px}}
table{{border-collapse:collapse;width:100%;font-size:13px}}td,th{{border-bottom:1px solid #e2e6eb;padding:4px 6px;text-align:left}}.n{{text-align:right}}.sw{{display:inline-block;width:12px;height:12px;margin-right:6px;vertical-align:-1px}}
.note{{background:#fafbfc;border-left:3px solid #0e6178;padding:8px}}</style></head><body>
<p style="color:#66717f;font-size:12px">TERRAMIND · LAND-COVER TRANSITION · {esc(m['investigation_id'])} · software {esc(m['software'])}</p>
<h1>{esc(m['roi']['name'])}: mapped land cover {m['year_before']} → {m['year_after']}</h1>
<p class=note>Source: {esc(m['source'])}. Third-party classification used as context; not a GeoPulse model and not ground truth.</p>
<h2>Findings</h2><ul>{find}</ul>
<h2>Summary</h2><table><tr><td>Area</td><td class=n>{r['roi_area_ha']:,.1f} ha ({m['roi']['area_km2']:.2f} km²)</td></tr>
<tr><td>Comparable (classified in both years)</td><td class=n>{r['comparable_area_ha']:,.1f} ha ({r['comparable_pct_of_roi']:.1f}%)</td></tr>
<tr><td>Not comparable (nodata or 'clouds')</td><td class=n>{r['not_comparable_area_ha']:,.1f} ha</td></tr>
<tr><td>Mapped with a different class</td><td class=n>{r['changed_area_ha']:,.1f} ha ({(r['changed_pct_of_comparable'] or 0):.2f}% of comparable)</td></tr></table>
<h2>Transition groups</h2><table><tr><th>Group</th><th class=n>ha</th><th class=n>% of comparable</th></tr>{groups}</table>
<h2>Class area by year</h2><table><tr><th>Class</th><th class=n>{m['year_before']} (ha)</th><th class=n>{m['year_after']} (ha)</th></tr>{ctab}</table>
<h2>All class-to-class transitions</h2><table><tr><th>From</th><th>To</th><th class=n>ha</th><th class=n>% of comparable</th></tr>{rows}</table>
<h2>Limitations</h2><ul>{lim}</ul>
<h2>Provenance</h2><p>Collection {esc(m['collection'])}; items {esc(', '.join(m['items_before']))} ({m['year_before']}) and {esc(', '.join(m['items_after']))} ({m['year_after']});
grid {m['grid']['width']} × {m['grid']['height']} cells of {m['grid']['cell_size_m']} m in {esc(m['grid']['crs'])}; nearest-neighbour resampling.</p>
</body></html>"""
