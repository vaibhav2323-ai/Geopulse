"""Self-contained ROI investigation report (HTML with embedded images) and JSON bundles."""
from __future__ import annotations

import base64
from datetime import datetime, timezone
import html
import json
from typing import Any

from . import EVENT_SCHEMA_VERSION, __version__

STANDARD_LIMITATIONS = [
    "Index differences (NDVI/NDWI/MNDWI/NDBI) are spectral change signals, not semantic land-use classifications or causes.",
    "Signals can be produced by season/phenology, residual cloud or shadow, illumination, soil moisture or mis-registration.",
    "Evidence scores are an uncalibrated heuristic (magnitude, size, clear-sky coverage, persistence); they are not probabilities or accuracies.",
    "Satellite observations bound the onset of a change between two acquisitions; they do not date it exactly.",
    "Spatial detail is limited by the sensor's native resolution and the analysis grid; zooming does not add information.",
    "No accuracy assessment against labelled ground truth has been performed for this run.",
]


def _img(png: bytes | None, caption: str) -> str:
    if not png:
        return ""
    b64 = base64.b64encode(png).decode("ascii")
    return f'<figure><img src="data:image/png;base64,{b64}" alt="{html.escape(caption)}"/><figcaption>{html.escape(caption)}</figcaption></figure>'


def _table(rows: list[dict], columns: list[str] | None = None, max_rows: int = 200) -> str:
    if not rows:
        return "<p class='muted'>None.</p>"
    columns = columns or list(rows[0].keys())
    head = "".join(f"<th>{html.escape(str(c))}</th>" for c in columns)
    body = ""
    for r in rows[:max_rows]:
        body += "<tr>" + "".join(f"<td>{html.escape('' if r.get(c) is None else str(r.get(c)))}</td>" for c in columns) + "</tr>"
    more = f"<p class='muted'>{len(rows) - max_rows} more rows omitted.</p>" if len(rows) > max_rows else ""
    return f"<table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table>{more}"


def build_html_report(
    *,
    roi: dict,
    params: dict,
    search_summary: dict,
    observations: list[dict],
    time_series: list[dict],
    pairs: list[dict],
    events: list[dict],
    images: dict[str, bytes] | None = None,
    context: list[dict] | None = None,
    run_id: str | None = None,
) -> str:
    images = dict(images or {})
    ts_png = images.pop('_timeseries', None)
    now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    pair_rows = [{
        "before": p["before"]["date"], "after": p["after"]["date"], "index": p.get("index"),
        "changed %": p.get("changed_pct"), "loss ha": p.get("loss_area_ha"), "gain ha": p.get("gain_area_ha"),
        "season gap (d)": p.get("season_gap_days"), "detections": len(p.get("detections", [])), "error": p.get("error", ""),
    } for p in pairs]
    event_rows = [{
        "event_id": e["event_id"], "category": e.get("category_label"), "state": e["lifecycle_state"], "review": e["review_status"],
        "first observed": e.get("first_observed_at"), "last observed": e.get("last_observed_at"),
        "onset window": f"{(e.get('onset_window') or {}).get('after')} .. {(e.get('onset_window') or {}).get('before')}",
        "area ha": e.get("affected_area_ha"), "score*": (e.get("confidence") or {}).get("evidence_score"),
        "detections": len(e.get("detection_records", [])), "flags": ", ".join((e.get("uncertainty") or {}).get("flags", [])),
    } for e in events]
    obs_cols = ["date", "item_id", "platform", "cloud_cover_pct", "roi_coverage_pct", "native_resolution_m", "tile_id", "processing_status", "quality_flags"]
    ctx_html = ""
    for c in context or []:
        ctx_html += f"<h3>{html.escape(c.get('title', c.get('kind', 'Context')))}</h3><p class='muted'>{html.escape(c.get('source', ''))} — {html.escape(c.get('caveat', ''))}</p>"
        if c.get("composition"):
            ctx_html += _table(c["composition"])
        if c.get("series"):
            ctx_html += _table(c["series"])
    imgs = "".join(_img(v, k) for k, v in images.items())
    lim = "".join(f"<li>{html.escape(x)}</li>" for x in STANDARD_LIMITATIONS)
    params_html = _table([{"parameter": k, "value": json.dumps(v, default=str) if isinstance(v, (dict, list)) else v} for k, v in params.items()])
    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"/><title>TerraMind ROI investigation – {html.escape(roi.get('name', 'ROI'))}</title>
<style>
body{{font-family:Segoe UI,Roboto,Arial,sans-serif;margin:32px auto;max-width:1100px;color:#1d2733;line-height:1.45}}
h1{{color:#0b3d62;margin-bottom:4px}} h2{{color:#0b3d62;border-bottom:2px solid #d6e2ee;padding-bottom:4px;margin-top:32px}}
.muted{{color:#5d6b7a;font-size:.9em}} table{{border-collapse:collapse;width:100%;font-size:.82em;margin:8px 0}}
th,td{{border:1px solid #d6e2ee;padding:4px 6px;text-align:left;vertical-align:top}} th{{background:#eef4fa}}
figure{{display:inline-block;margin:6px;max-width:32%;vertical-align:top}} figure img{{width:100%;border:1px solid #ccd}}
figcaption{{font-size:.8em;color:#445}} .warn{{background:#fff6e5;border-left:4px solid #f0a020;padding:8px 12px}}
.kpi{{display:inline-block;background:#eef4fa;border-radius:8px;padding:8px 14px;margin:4px;min-width:140px}}
.kpi b{{display:block;font-size:1.3em;color:#0b3d62}}
</style></head><body>
<h1>TerraMind ROI investigation report</h1>
<p class="muted">Generated {now} · TerraMind {__version__} · event schema {EVENT_SCHEMA_VERSION} · run {html.escape(run_id or '-')}</p>
<div class="warn">Research prototype output. Candidate change signals require analyst review; this report does not establish causes or verified land-use transitions.</div>
<h2>1. ROI and parameters</h2>
<p><b>{html.escape(roi.get('name', ''))}</b> · area ≈ {roi.get('area_km2', 0):.2f} km² · period {html.escape(str(roi.get('start')))} to {html.escape(str(roi.get('end')))}</p>
{params_html}
<h2>2. Observation coverage</h2>
<div><span class="kpi">Catalogue items<b>{search_summary.get('catalogue_count', '-')}</b></span>
<span class="kpi">Unique observations<b>{search_summary.get('unique', '-')}</b></span>
<span class="kpi">Processed<b>{search_summary.get('processed', '-')}</b></span>
<span class="kpi">Periods without data<b>{len(search_summary.get('gaps', []))}</b></span></div>
<p class="muted">Periods without a usable catalogue observation: {html.escape(', '.join(search_summary.get('gaps', [])) or 'none')}</p>
{_table(observations, [c for c in obs_cols if observations and c in observations[0]])}
<h2>3. Index time series</h2>
{_img(ts_png, 'Index medians over clear ROI pixels')}
{_table(time_series)}
<h2>4. Pairwise change analysis</h2>
{_table(pair_rows)}
<div>{imgs}</div>
<h2>5. Change Events</h2>
<p class="muted">*score = uncalibrated heuristic evidence score (0-1), not a probability.</p>
{_table(event_rows)}
<h2>6. Contextual evidence</h2>
{ctx_html or "<p class='muted'>No contextual evidence was retrieved for this run.</p>"}
<h2>7. Limitations</h2><ul>{lim}</ul>
<h2>8. Provenance</h2>
<p class="muted">Imagery: provider catalogues as listed in section 2 (item IDs are the authoritative references). Land cover: Impact Observatory/Esri annual LULC (CC-BY-4.0) when shown. OSM data © OpenStreetMap contributors (ODbL) when shown.</p>
</body></html>"""


def run_bundle(**kwargs: Any) -> str:
    """JSON bundle of a run (no raster arrays)."""
    def clean(obj):
        if isinstance(obj, dict):
            return {k: clean(v) for k, v in obj.items() if k != "arrays" and not hasattr(v, "shape")}
        if isinstance(obj, list):
            return [clean(v) for v in obj]
        return obj
    return json.dumps({"terramind_version": __version__, "schema_version": EVENT_SCHEMA_VERSION, **clean(kwargs)}, indent=2, default=str)
