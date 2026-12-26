"""Investigation report, v0.6.0 layout (sections A–K).

Built only from a finished run's stored manifest and its layer PNGs, so any stored investigation can be re-rendered
without re-reading imagery. Every sentence is a fixed template filled with computed values (no language model).
Raw tables sit in a collapsible "Detailed data" section at the end.

A Summary · B Key findings · C Real image comparison · D Change map · E Graphs · F Spatial statistics ·
G Largest change areas · H Sector analysis · I Change Events · J Data quality · K Method and provenance
"""
from __future__ import annotations

import base64
import html
from pathlib import Path
from typing import Any

from terramind.sensors import INDEX_DEFINITIONS, SIGNAL_LABELS

from .catalog import ANALYSIS_TYPES

esc = html.escape
INK, MUTED, GRID, ACCENT = "#16212e", "#66717f", "#e2e6eb", "#0e6178"
SERIES = ["#0e6178", "#c2552d", "#6b5bd2", "#2b8a3e"]  # one colour per index, fixed order


def _num(v: Any, d: int = 1, unit: str = "") -> str:
    if v is None:
        return "—"
    try:
        return f"{float(v):,.{d}f}{unit}"
    except (TypeError, ValueError):
        return esc(str(v))


def _signed(v: Any, d: int = 3) -> str:
    return "—" if v is None else f"{float(v):+.{d}f}"


def _img(rd: Path, layer: dict | None) -> str | None:
    if not layer:
        return None
    p = rd / "layers" / layer["file"]
    if not p.exists():
        return None
    return "data:image/png;base64," + base64.b64encode(p.read_bytes()).decode()


def _analysis(m: dict) -> dict:
    key = (m.get("params") or {}).get("analysis_type")
    hit = next((a for a in ANALYSIS_TYPES if a["key"] == key), None)
    if hit:
        return hit
    return next((a for a in ANALYSIS_TYPES if a.get("index") == m["index"] and a.get("kind", "spectral") == "spectral"), ANALYSIS_TYPES[-1])


# ------------------------------------------------------------------ SVG charts (one y-axis per chart; no dual axes)

def _line_svg(points: list[tuple[str, float | None]], label: str, colour: str, w: int = 420, h: int = 170) -> str:
    pts = [(d, v) for d, v in points if v is not None]
    if len(pts) < 2:
        return f"<p class=muted>Not enough values to draw {esc(label)}.</p>"
    left, right, top, bottom = 46, 12, 14, 28
    xs = [_days(d) for d, _ in pts]
    vs = [v for _, v in pts]
    x0, x1 = min(xs), max(xs) or 1
    lo, hi = min(vs), max(vs)
    pad = max((hi - lo) * 0.15, 0.02)
    lo, hi = lo - pad, hi + pad
    X = lambda x: left + (x - x0) / max(x1 - x0, 1) * (w - left - right)  # noqa: E731
    Y = lambda v: top + (hi - v) / (hi - lo) * (h - top - bottom)  # noqa: E731
    ticks = [lo + (hi - lo) * i / 4 for i in range(5)]
    g = "".join(f"<line x1={left} x2={w - right} y1={Y(t):.1f} y2={Y(t):.1f} stroke='{GRID}'/>"
                f"<text x={left - 6} y={Y(t) + 3:.1f} text-anchor=end class=ax>{t:.2f}</text>" for t in ticks)
    path = " ".join(f"{'M' if i == 0 else 'L'}{X(x):.1f},{Y(v):.1f}" for i, (x, v) in enumerate(zip(xs, vs)))
    dots = "".join(f"<circle cx={X(x):.1f} cy={Y(v):.1f} r=4 fill='{colour}' stroke='white' stroke-width=2><title>{esc(d)}: {v:.3f}</title></circle>"
                   for (d, v), x in zip(pts, xs))
    xl = f"<text x={left} y={h - 8} class=ax>{esc(pts[0][0])}</text><text x={w - right} y={h - 8} text-anchor=end class=ax>{esc(pts[-1][0])}</text>"
    return (f"<svg viewBox='0 0 {w} {h}' width='100%' role=img aria-label='{esc(label)} over time'>{g}"
            f"<path d='{path}' fill=none stroke='{colour}' stroke-width=2 />{dots}{xl}"
            f"<text x={w - right} y={top - 2} text-anchor=end class=lab>{esc(label)}</text></svg>")


def _days(d: str) -> int:
    from datetime import date
    return date.fromisoformat(str(d)[:10]).toordinal()


def _period_bars(periods: list[dict], dec_col: str, inc_col: str, w: int = 860) -> str:
    rows = [p for p in periods if "error" not in p]
    if not rows:
        return "<p class=muted>No consecutive-image comparisons.</p>"
    mx = max(max(p["decrease_ha"], p["increase_ha"]) for p in rows) or 1
    bh, gap, lab_w = 16, 8, 190
    half = (w - lab_w - 20) / 2
    cx = lab_w + half
    h = len(rows) * (bh + gap) + 30
    out = [f"<svg viewBox='0 0 {w} {h}' width='100%' role=img aria-label='Area changed between consecutive images'>",
           f"<line x1={cx} x2={cx} y1=0 y2={h - 22} stroke='{MUTED}'/>",
           f"<text x={cx - 6} y={h - 6} text-anchor=end class=ax>◀ decrease (ha)</text><text x={cx + 6} y={h - 6} class=ax>increase (ha) ▶</text>"]
    for i, p in enumerate(rows):
        y = i * (bh + gap) + 4
        dw, iw = half * p["decrease_ha"] / mx, half * p["increase_ha"] / mx
        out.append(f"<text x={lab_w - 8} y={y + 12} text-anchor=end class=ax>{esc(p['from'])} → {esc(p['to'])}</text>")
        if dw:
            out.append(f"<rect x={cx - dw:.1f} y={y} width={dw:.1f} height={bh} rx=3 fill='{dec_col}'><title>{p['decrease_ha']:.1f} ha decrease</title></rect>")
        if iw:
            out.append(f"<rect x={cx:.1f} y={y} width={iw:.1f} height={bh} rx=3 fill='{inc_col}'><title>{p['increase_ha']:.1f} ha increase</title></rect>")
        if dw:  # value label outside the bar, or inside (white) when the bar is long
            inside = dw > half * 0.75
            out.append(f"<text x={(cx - dw + 4) if inside else (cx - dw - 4):.1f} y={y + 12} text-anchor={'start' if inside else 'end'} "
                       f"class=val{' fill=white' if inside else ''}>{p['decrease_ha']:.1f}</text>")
        if iw:
            inside = iw > half * 0.75
            out.append(f"<text x={(cx + iw - 4) if inside else (cx + iw + 4):.1f} y={y + 12} text-anchor={'end' if inside else 'start'} "
                       f"class=val{' fill=white' if inside else ''}>{p['increase_ha']:.1f}</text>")
    out.append("</svg>")
    return "".join(out)


def _histogram_svg(hist: list[dict], threshold: float, dec_col: str, inc_col: str, w: int = 860, h: int = 160) -> str:
    if not hist:
        return ""
    mx = max(b["area_ha"] for b in hist) or 1
    left, bottom = 10, 26
    bw = (w - 2 * left) / len(hist)
    bars = []
    for i, b in enumerate(hist):
        mid = (b["delta_from"] + b["delta_to"]) / 2
        col = dec_col if mid <= -threshold else inc_col if mid >= threshold else "#b9c0c8"
        bh = (h - bottom - 10) * (b["area_ha"] / mx) ** 0.5  # square-root scale so small bins stay visible (stated below)
        bars.append(f"<rect x={left + i * bw + 1:.1f} y={h - bottom - bh:.1f} width={bw - 2:.1f} height={bh:.1f} rx=2 fill='{col}'>"
                    f"<title>Δ {b['delta_from']:+.2f} to {b['delta_to']:+.2f}: {b['area_ha']:.1f} ha</title></rect>")
    ax = "".join(f"<text x={left + (v + 1) / 2 * (w - 2 * left):.1f} y={h - 8} text-anchor=middle class=ax>{v:+.1f}</text>" for v in (-1, -0.5, 0, 0.5, 1))
    return f"<svg viewBox='0 0 {w} {h}' width='100%' role=img aria-label='Distribution of index change'>{''.join(bars)}{ax}</svg>"


# ------------------------------------------------------------------ report

def build_report(rd: Path, m: dict) -> str:
    o, s = m["overview"], m["overall"]["summary"]
    idx = m["index"]
    idx_label = m["index_labels"].get(idx, idx.upper())
    defn = INDEX_DEFINITIONS.get(idx, {})
    dec_lbl = SIGNAL_LABELS.get(defn.get("decrease", ""), "decrease")
    inc_lbl = SIGNAL_LABELS.get(defn.get("increase", ""), "increase")
    at = _analysis(m)
    pal = m.get("palette_hex") or {}
    dec_col, inc_col = pal.get("decrease", "#d7191c"), pal.get("increase", "#1a9641")
    q = o["data_quality"]
    origin = m.get("data_origin")
    origin_txt = {"live": "Real satellite data read live from the provider for this investigation.",
                  "test": "TEST DATA: synthetic rasters used by automated tests. Not real imagery."}.get(
        origin, "Recorded before provenance labels were added (v0.5.0 or earlier); see section K for the item IDs.")
    first, last = m["layers"]["scenes"][0], m["layers"]["scenes"][-1]
    scenes = m["scenes"]
    sensor = m["sensor"]
    parts: list[str] = []
    add = parts.append

    # A — summary
    add(f"""<header><p class=kicker>TERRAMIND INVESTIGATION REPORT · {esc(m['investigation_id'])} · {esc(m['software'])}</p>
<h1>{esc(m['roi']['name'])}</h1>
<p class=sub>{esc(at['label'])} · {esc(idx_label)} · {esc(o['first_date'])} to {esc(o['last_date'])} · {esc(sensor['display_name'])}</p>
<div class="prov {'warn' if origin == 'test' else ''}">{esc(origin_txt)}</div></header>
<section><h2>A · Summary</h2><table class=kv>
<tr><td>Area</td><td>{_num(o['analysed_area_ha'])} ha ({_num(m['roi']['area_km2'], 2)} km²), centre {m['roi']['centroid'][1]:.4f}, {m['roi']['centroid'][0]:.4f}</td></tr>
<tr><td>Requested period</td><td>{esc(m['params']['start'])} to {esc(m['params']['end'])}</td></tr>
<tr><td>Images</td><td>{o['catalogue_items']} catalogue items → {o['unique_observations']} unique acquisitions → {o['selected_observations']} selected → <b>{o['processed_observations']} processed</b></td></tr>
<tr><td>Processed dates</td><td>{esc(', '.join(sc['date'] for sc in scenes))}</td></tr>
<tr><td>Headline comparison</td><td>first processed image ({esc(s['before'])}) vs last ({esc(s['after'])}), threshold |Δ{esc(idx_label)}| ≥ {s['threshold']}</td></tr>
<tr><td>Data quality</td><td><span class="q {esc(q['level'])}">{esc(q['level'])}</span> {esc(' '.join(q['notes']))}</td></tr>
<tr><td>What this analysis measures</td><td>{esc(at['measures'])}</td></tr></table></section>""")

    # B — findings
    find = "".join(f"<li>{esc(t)}</li>" for t in m.get("insights", []))
    add(f"""<section><h2>B · Key findings</h2><ul class=findings>{find}</ul>
<p class=note>These statements describe where and how much the {esc(idx_label)} signal changed, not why. {esc(at['not'])}</p></section>""")

    # C — real image comparison
    nat_a, nat_b = _img(rd, first.get("natural")), _img(rd, last.get("natural"))
    fc_a, fc_b = _img(rd, first.get("false_colour")), _img(rd, last.get("false_colour"))
    if nat_a and nat_b:
        add(f"""<section><h2>C · Real image comparison</h2>
<p>Natural-colour images of the area from the first and last processed acquisition, as read from {esc(sensor['display_name'])}. Each is contrast-stretched for its own date, so overall brightness is not comparable between the two.</p>
<div class=pair><figure><img src="{nat_a}" alt="Natural colour {esc(first['date'])}"><figcaption>{esc(first['date'])} · {esc(scenes[0]['item_id'])}</figcaption></figure>
<figure><img src="{nat_b}" alt="Natural colour {esc(last['date'])}"><figcaption>{esc(last['date'])} · {esc(scenes[-1]['item_id'])}</figcaption></figure></div>
{f'''<details><summary>False-colour versions (near-infrared shown as red; vegetation appears bright red)</summary><div class=pair><figure><img src="{fc_a}" alt="False colour {esc(first['date'])}"><figcaption>{esc(first['date'])}</figcaption></figure><figure><img src="{fc_b}" alt="False colour {esc(last['date'])}"><figcaption>{esc(last['date'])}</figcaption></figure></div></details>''' if fc_a and fc_b else ''}
</section>""")

    # D — change map
    cls_img = _img(rd, m["layers"]["overall"].get("classes"))
    diff_img = _img(rd, m["layers"]["overall"].get("difference"))
    legend = "".join(f"<li><span class=sw style='background:{pal.get(c['class'], '#888')}'></span>{esc(c['label'])}: <b>{_num(c['area_ha'])} ha</b>"
                     f"{f' ({_num(c.get(chr(112) + 'ct_of_comparable'), 1)} % of compared area)' if c['class'] not in ('not_comparable',) and c.get('pct_of_comparable') is not None else ''}</li>"
                     for c in m["overall"]["classes"] if c["class"] != "unchanged")
    if cls_img:
        add(f"""<section><h2>D · Change map</h2>
<p>Pixels whose {esc(idx_label)} changed by at least {s['threshold']} between {esc(s['before'])} and {esc(s['after'])}, drawn over the later natural-colour image. Transparent = no significant change.</p>
<div class=pair><figure class=stack>{f'<img src="{nat_b}" alt="">' if nat_b else ''}<img class=over src="{cls_img}" alt="Change classes"><figcaption>Change classes</figcaption></figure>
{f'<figure><img src="{diff_img}" alt="Index difference"><figcaption>Continuous difference Δ{esc(idx_label)} = later − earlier (orange/red lower, blue/green higher; grey = not comparable)</figcaption></figure>' if diff_img else ''}</div>
<ul class=legend>{legend}</ul>
<p class=muted>“Not comparable” pixels were cloud, shadow or missing on either date. They are reported, never counted as unchanged.</p></section>""")

    # E — graphs
    ts = m.get("time_series") or []
    charts = "".join(f"<div>{_line_svg([(str(t['date']), t.get(f'{k}_median')) for t in ts], m['index_labels'].get(k, k.upper()) + ' median', SERIES[i % len(SERIES)])}</div>"
                     for i, k in enumerate(m["indices"]))
    hist = m.get("history") or {}
    add(f"""<section><h2>E · Graphs</h2>
<h3>Median index value over time</h3><p class=muted>Median over the clear pixels of the area for each processed image; one chart per index, each with its own scale. Medians hide local change: use the map for where it happened.</p>
<div class=grid2>{charts}</div>
<h3>Area changed between consecutive images</h3>{_period_bars(hist.get('periods') or [], dec_col, inc_col)}
<h3>Distribution of the change (first vs last)</h3>{_histogram_svg(m['overall'].get('histogram') or [], s['threshold'], dec_col, inc_col)}
<p class=muted>Bar height uses a square-root scale so small amounts stay visible; hover a bar for its exact area. Coloured bars lie beyond the ±{s['threshold']} threshold.</p></section>""")

    # F — statistics
    comp_ha = s.get("comparable_area_ha")
    stats = [
        ("Analysed area", _num(s.get("roi_area_ha")), "ha", "Area inside the outline on the analysis grid.", "—",
         "Size of the study area.", "Grid cells crossing the outline are counted by their centre."),
        ("Compared area", f"{_num(comp_ha)} ({_num(s.get('comparable_pct_of_roi'))} %)", "ha (% of area)",
         "Pixels clear and valid on both the first and last image.", "analysed area",
         "Higher is better; below 80 % lowers data quality.", "Cloud masks can miss thin cloud or haze."),
        ("Not comparable", f"{_num(s.get('not_comparable_ha'))} ({_num(s.get('not_comparable_pct_of_roi'))} %)", "ha (% of area)",
         "Cloud, shadow, nodata on either date.", "analysed area", "Excluded from all change numbers.", "Never treated as unchanged."),
        (dec_lbl, f"{_num(s.get('decrease_ha'))} ({_num(next((c['pct_of_comparable'] for c in m['overall']['classes'] if c['class'] == 'decrease'), None))} %)",
         "ha (% of compared)", f"Pixels where {idx_label} fell by at least {s['threshold']}.", "compared area",
         "Where the signal weakened.", "A signal, not a cause; season and moisture also change it."),
        (inc_lbl, f"{_num(s.get('increase_ha'))} ({_num(next((c['pct_of_comparable'] for c in m['overall']['classes'] if c['class'] == 'increase'), None))} %)",
         "ha (% of compared)", f"Pixels where {idx_label} rose by at least {s['threshold']}.", "compared area",
         "Where the signal strengthened.", "Same caveats as the decrease."),
        ("Net change", _signed(s.get("net_change_ha"), 1), "ha", "Increase area minus decrease area.", "—",
         "Positive: more area gained than lost.", "Hides opposite changes in different places."),
        ("Changed share", _num(s.get("changed_pct"), 2), "% of compared", "Decrease + increase area as a share.", "compared area",
         "How much of the area changed significantly.", "Depends on the threshold chosen."),
        (f"Median {idx_label}", f"{_num(s.get('median_before'), 3)} → {_num(s.get('median_after'), 3)}", "index (−1…1)",
         "Middle value over compared pixels on each date.", "compared pixels", "Typical condition of the area.", "Insensitive to small local change."),
        ("Change of the median", f"{_signed(s.get('median_change'))}" + (f" ({_signed(s.get('pct_change_of_median'), 1)} %)" if s.get("pct_change_of_median") is not None else ""),
         "index (%)", "Later median minus earlier median.", "earlier median (for %)", "Overall shift.", "% is unstable when the median is near 0."),
    ]
    if s.get("moderate_threshold"):
        stats.append(("Moderate change", _num(s.get("moderate_ha")), "ha", f"{s['moderate_threshold']} ≤ |Δ| < {s['threshold']}.",
                      "—", "Weaker change worth a look.", "More sensitive to noise."))
    stats.append(("Candidate detections", str(o["detections"]), "count", "Changed patches ≥ minimum size, all consecutive pairs.", "—",
                  "Inputs to Change Events.", "One real change can appear in several pairs."))
    rows = "".join(f"<tr><td><b>{esc(a)}</b></td><td class=n>{b}</td><td>{esc(c)}</td><td>{esc(d)}</td><td>{esc(e)}</td><td>{esc(f)}</td><td>{esc(g)}</td></tr>"
                   for a, b, c, d, e, f, g in stats)
    add(f"""<section><h2>F · Spatial statistics</h2><table class=stats><tr><th>Statistic</th><th class=n>Value</th><th>Unit</th><th>Meaning</th><th>Denominator</th><th>Interpretation</th><th>Limitation</th></tr>{rows}</table></section>""")

    # G — largest change areas
    b = sorted(m["overall"].get("boundaries") or [], key=lambda x: x["area_ha"], reverse=True)[:10]
    if b:
        rows = "".join(f"<tr><td>{esc(x['id'])}</td><td><span class=sw style='background:{pal.get(x['class'], '#888')}'></span>{esc(x['class'])}</td>"
                       f"<td class=n>{x['area_ha']:.2f}</td><td class=n>{_signed(x.get('mean_delta'))}</td><td>{esc(x.get('sector') or '—')}</td>"
                       f"<td class=n>{x['lat']:.5f}, {x['lon']:.5f}</td></tr>" for x in b)
        add(f"""<section><h2>G · Largest change areas</h2><p>The ten largest connected patches in the first-vs-last comparison. Open the coordinates in the app's map to inspect them.</p>
<table><tr><th>Patch</th><th>Class</th><th class=n>Area (ha)</th><th class=n>Mean Δ{esc(idx_label)}</th><th>Sector</th><th class=n>Lat, lon</th></tr>{rows}</table></section>""")

    # H — sectors
    secs = m["overall"].get("sectors") or []
    if secs:
        mx = max((x["changed_pct"] or 0) for x in secs) or 1
        cells = ""
        for r in range(3):
            cells += "<tr>"
            for c in range(3):
                x = next((v for v in secs if v["row"] == r and v["col"] == c), None)
                if not x or not x["roi_area_ha"]:
                    cells += "<td class=sec>—</td>"
                    continue
                a = 0.12 + 0.6 * (x["changed_pct"] or 0) / mx
                cells += (f"<td class=sec style='background:rgba(14,97,120,{a:.2f})'><b>{esc(x['sector'])}</b><br>{_num(x['changed_pct'])} % changed<br>"
                          f"<small>−{_num(x['decrease_ha'])} / +{_num(x['increase_ha'])} ha · {_num(x['comparable_pct'], 0)} % compared</small></td>")
            cells += "</tr>"
        add(f"""<section><h2>H · Sector analysis</h2><p>The area's bounding box split into a 3 × 3 compass grid. Darker = larger share of the sector's compared area changed. Shares are within each sector, so small edge sectors can look large.</p>
<table class=sectors>{cells}</table></section>""")

    # I — events
    evs = m.get("events") or []
    if evs:
        rows = "".join(f"<tr><td>{esc(e['event_id'])}</td><td>{esc(e.get('category_label') or '')}</td><td class=n>{_num(e.get('affected_area_ha'), 2)}</td>"
                       f"<td>{esc((e.get('onset_window') or {}).get('after') or '')} – {esc((e.get('onset_window') or {}).get('before') or '')}</td>"
                       f"<td class=n>{e.get('supporting_detections') or '—'}</td><td class=n>{_num(e.get('evidence_score'), 2)}</td>"
                       f"<td>{esc(e.get('lifecycle_state') or '')} / {esc(e.get('review_status') or '')}</td>"
                       f"<td>{esc(', '.join(sorted(set(f.rsplit('_', 1)[0] if f.startswith('season_mismatch') else f for f in e.get('uncertainty_flags') or []))) or '—')}</td></tr>" for e in evs[:25])
        add(f"""<section><h2>I · Change Events</h2>
<p>A Change Event groups detections of the same signal at the same place across images, so one physical change is tracked once instead of once per image pair. {o['events_created']} event(s) were created and {o['events_updated']} updated by this run.</p>
<table><tr><th>Event</th><th>Signal</th><th class=n>Area (ha)</th><th>Change happened between</th><th class=n>Detections</th><th class=n>Evidence score</th><th>State / review</th><th>Uncertainty</th></tr>{rows}</table>
<p class=muted>The evidence score is a heuristic (0–1) built from the number of supporting detections, patch size and consistency. It is not a calibrated probability. Every event starts as a candidate awaiting an analyst's review. “season_mismatch” means the compared images are from different seasons.</p></section>""")

    # J — data quality
    log = {r.get("item_id"): r for r in m.get("processing_log") or []}
    rows = "".join(f"<tr><td>{esc(sc['date'])}</td><td>{esc(sc.get('platform') or '')}</td><td class=mono>{esc(sc['item_id'])}</td>"
                   f"<td class=n>{_num(sc.get('cloud_cover_pct'))}</td><td class=n>{_num(sc.get('roi_clear_pct'))}</td></tr>" for sc in scenes)
    skipped = [r for r in m.get("processing_log") or [] if r.get("status") != "loaded"]
    sk = "".join(f"<li>{esc(r.get('date') or '')} {esc(r.get('item_id') or '')}: {esc(r.get('status') or '')} {esc(str(r.get('reason') or ''))}</li>" for r in skipped)
    add(f"""<section><h2>J · Data quality</h2><p>Status <span class="q {esc(q['level'])}">{esc(q['level'])}</span>. Rule: {esc(q.get('rule', ''))}</p>
<table><tr><th>Acquisition date</th><th>Satellite</th><th>Item ID</th><th class=n>Scene cloud %</th><th class=n>Area clear %</th></tr>{rows}</table>
<ul>{f'<li>Quarters without any image in the catalogue: {esc(", ".join(o["gaps_quarter"]))}.</li>' if o.get('gaps_quarter') else '<li>Every quarter of the period had at least one catalogue image.</li>'}
<li>{o.get('duplicates_removed', 0)} catalogue entries were duplicates or same-day tiles merged into one acquisition.</li>
{'<li>The catalogue list hit the search limit; later or earlier scenes may exist.</li>' if o.get('truncated') else ''}{sk}</ul>
<p class=muted>Scene cloud % is the provider's figure for the whole scene; area clear % is measured by GeoPulse inside your area after masking.</p></section>""")

    # K — method & provenance
    g = m["grid"]
    add(f"""<section><h2>K · Method and provenance</h2><table class=kv>
<tr><td>Data source</td><td>{esc(sensor['display_name'])} via {esc(sensor['provider'])}; native {sensor['native_resolution_m']} m</td></tr>
<tr><td>Index</td><td>{esc(idx_label)}: {esc(defn.get('description', ''))}</td></tr>
<tr><td>Bands</td><td>{esc(at.get('bands', ''))}</td></tr>
<tr><td>Cloud handling</td><td>Provider cloud / shadow mask applied per pixel; images below {m['params'].get('min_clear_fraction')} clear fraction skipped</td></tr>
<tr><td>Analysis grid</td><td>{g.get('width')} × {g.get('height')} cells of {g.get('cell_size_m')} m, {esc(str(g.get('crs')))}</td></tr>
<tr><td>Change rule</td><td>Δ = later − earlier per pixel; |Δ| ≥ {s['threshold']} is significant{f"; {s['moderate_threshold']} ≤ |Δ| < {s['threshold']} is moderate" if s.get('moderate_threshold') else ''}; patches below {m['params'].get('min_pixels')} pixels ignored</td></tr>
<tr><td>Comparisons</td><td>{esc(m['params'].get('pair_mode', ''))} pairs between processed images, plus first vs last for the headline</td></tr>
<tr><td>Machine learning</td><td>None. No CNN or other trained model is used in this pipeline; every value is computed from band arithmetic and thresholds.</td></tr>
<tr><td>Software / run</td><td>{esc(m['software'])}, run {esc(m['run_id'])}, investigation {esc(m['investigation_id'])}</td></tr>
<tr><td>Data origin</td><td>{esc(origin or 'not labelled')}</td></tr></table>
<p class=muted>Limitations of this analysis type: {esc(at['not'])} Results are signals for an analyst to review, not confirmed land-use change.</p></section>""")

    # Detailed data
    ts_rows = "".join("<tr>" + f"<td>{esc(str(t['date']))}</td>" + "".join(f"<td class=n>{_num(t.get(f'{k}_median'), 3)}</td>" for k in m["indices"]) + "</tr>" for t in ts)
    pairs = "".join(f"<tr><td>{esc(p['before'])}</td><td>{esc(p['after'])}</td><td class=n>{p['detections']}</td></tr>" for p in m.get("detections_count_by_pair") or [])
    ex = "".join(f"<li>{esc(e['file'])} ({e['bytes'] / 1024:,.0f} KB)</li>" for e in m.get("exports") or [] if e["file"] != "report.html")
    add(f"""<section><h2>Detailed data</h2>
<details><summary>Median index values per image</summary><table><tr><th>Date</th>{''.join(f'<th class=n>{esc(m["index_labels"].get(k, k))}</th>' for k in m['indices'])}</tr>{ts_rows}</table></details>
<details><summary>Detections per image pair</summary><table><tr><th>Earlier</th><th>Later</th><th class=n>Detections</th></tr>{pairs}</table></details>
<details><summary>Downloadable files of this investigation</summary><ul>{ex}</ul></details></section>""")

    css = f"""body{{font-family:Arial,Helvetica,sans-serif;color:{INK};max-width:960px;margin:24px auto;padding:0 16px;font-size:14px;line-height:1.45}}
h1{{font-size:24px;margin:2px 0}}h2{{font-size:17px;border-bottom:1px solid #c9d0d8;padding-bottom:3px;margin-top:28px}}h3{{font-size:14px;margin:16px 0 4px}}
.kicker{{color:{MUTED};font-size:11.5px;letter-spacing:.04em;margin:0}}.sub{{color:{MUTED};margin:2px 0 8px}}
.prov{{background:#eef6f8;border-left:3px solid {ACCENT};padding:6px 10px;font-size:13px}}.prov.warn{{background:#fff4e0;border-color:#d08700;font-weight:bold}}
table{{border-collapse:collapse;width:100%;font-size:12.5px;margin:6px 0}}td,th{{border-bottom:1px solid {GRID};padding:4px 6px;text-align:left;vertical-align:top}}
th{{color:{MUTED};font-weight:600}}.n{{text-align:right;white-space:nowrap}}.mono{{font-family:monospace;font-size:11px;word-break:break-all}}
.kv td:first-child{{color:{MUTED};width:190px}}.findings li{{margin:3px 0}}.note{{background:#fafbfc;border-left:3px solid {ACCENT};padding:6px 10px}}
.muted{{color:{MUTED};font-size:12.5px}}.pair{{display:grid;grid-template-columns:1fr 1fr;gap:12px}}figure{{margin:0}}figure img{{width:100%;border:1px solid {GRID};display:block;background:#f4f6f8}}
figcaption{{font-size:12px;color:{MUTED};margin-top:3px}}.stack{{position:relative}}.stack img.over{{position:absolute;top:0;left:0;opacity:.85;border-color:transparent;background:transparent}}
.stack img:not(.over)+img.over+figcaption{{margin-top:3px}}.legend{{list-style:none;padding:0;columns:2}}.sw{{display:inline-block;width:12px;height:12px;border-radius:2px;margin-right:6px;vertical-align:-1px}}
.grid2{{display:grid;grid-template-columns:1fr 1fr;gap:10px}}svg .ax{{font-size:10.5px;fill:{MUTED}}}svg .lab{{font-size:11.5px;fill:{INK};font-weight:bold}}svg .val{{font-size:10.5px}}
.q{{display:inline-block;padding:0 7px;border-radius:9px;font-size:12px;font-weight:bold;color:white;background:{MUTED}}}.q.good{{background:#2b8a3e}}.q.limited{{background:#b7791f}}.q.poor{{background:#c0392b}}
.sectors td.sec{{width:33%;height:74px;text-align:center;border:2px solid white;font-size:12px}}details{{margin:6px 0}}summary{{cursor:pointer;color:{ACCENT};font-weight:600}}
.stats td:nth-child(n+3){{font-size:12px}}@media print{{details{{display:block}}details>*{{display:block}}body{{max-width:none}}}}"""
    return (f"<!DOCTYPE html><html lang=en><head><meta charset=utf-8><title>GeoPulse report — {esc(m['roi']['name'])} — {esc(m['investigation_id'])}</title>"
            f"<style>{css}</style></head><body>{''.join(parts)}<footer class=muted><p>Generated by {esc(m['software'])} from the stored results of "
            f"{esc(m['investigation_id'])}. Imagery: {esc(sensor['display_name'])}. Map data © OpenStreetMap contributors where shown.</p></footer></body></html>")
