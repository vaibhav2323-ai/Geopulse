"""Report on one area: what changed, when, how sure it is, with real pictures, and what may come next.

Everything in it is read from stored records, so the report can be made again with the same numbers. No AI model writes any of it."""
from __future__ import annotations

import base64
import html
import json
from datetime import date, datetime, timezone
from typing import Any, Callable

from . import __version__, event_store, imagery, intelligence, overview, sites
from .geo import area_km2, roi_bounds

FAMILY = {"building": ("Buildings", "#d9480f"), "vegetation": ("Vegetation", "#0b7a55"), "water": ("Water", "#2f6fed"), "radar": ("Radar", "#9b2c86"), "other": ("Other", "#66717f")}
LIMITS = ["Satellite images show that something changed. They do not show why.",
          "One pixel is 10 m wide, so changes smaller than about 0.06 ha are not listed.",
          "Changes between two images are dated only by these two images. The real start lies somewhere in between.",
          "Priority is a ranking by size, duration, number of methods and strength of the signal. It is not a probability."]


def _d(iso: str | None) -> str:
    if not iso:
        return "not known"
    d = datetime.fromisoformat(iso[:10])
    return f"{d.day} {d:%b %Y}"        # "%-d" does not exist on Windows


def _n(v: float, digits: int = 0) -> str:
    return f"{v:,.{digits}f}"


def _ha(v: float) -> str:
    return f"{_n(v, 1 if v < 100 else 0)} ha"


def predictions_for(geometry: dict) -> list[dict[str, Any]]:
    """Finished predictions whose area contains the middle of this one or lies mostly inside it, newest first."""
    from shapely.geometry import shape

    g, out = shape(geometry), []
    for j in event_store.list_jobs("prediction", limit=200):
        if j["status"] == "succeeded" and j["params"].get("geometry"):
            p = shape(j["params"]["geometry"])
            if p.intersection(g).area >= 0.5 * min(p.area, g.area):
                out.append(j)
    return out


def collect(name: str, geometry: dict, start: str | None = None, end: str | None = None, families: list[str] | None = None, *, top: int = 6,
            prediction: Callable[[str], dict | None] = lambda i: None) -> dict[str, Any]:
    flt = {"families": families or None, "start": start, "end": end}
    found = intelligence.find(geometry=geometry, limit=top, **flt)
    d = {"name": name, "geometry": geometry, "area_km2": round(area_km2(geometry), 2), "start": start, "end": end, "families": families, "coverage": intelligence.coverage(geometry),
         "total": found["total"], "area_ha": found["area_ha"], "first": found["first"], "last": found["last"], "repeated": found["repeated"], "by_category": [r | {"name": intelligence.PLAIN.get(r["category"], r["label"])} for r in found["by_category"]],
         "years": intelligence.timeline(geometry=geometry, **flt), "events": [], "prediction": None}
    d["overview"] = overview.build(geometry, name, start, end, families) if found["total"] else None
    for e in found["events"]:
        x = intelligence.describe(e["event_id"]) or e
        d["events"].append({k: x.get(k) for k in ("event_id", "name", "label", "family", "lon", "lat", "first", "last", "area_ha", "dates", "detectors", "priority", "course", "review", "open_water")}
                           | {"related": len(x.get("related") or [])})
    for j in predictions_for(geometry):
        r = prediction(j["job_id"])
        if r and r.get("status") == "ok" and r.get("horizons"):
            d["prediction"] = {"job_id": j["job_id"], "name": j["params"].get("roi_name"), "history": r["history"], "horizons": [{k: h[k] for k in ("year", "built_ha", "low_ha", "high_ha", "change_ha", "tested_horizon")} for h in r["horizons"]], "limits": r.get("limits", [])[:3]}
            break
    d["summary"] = summary(d)
    return d


def summary(d: dict[str, Any]) -> list[str]:
    c, out = d["coverage"], []
    if not c["runs"]:
        return ["This area has not been analysed yet, so nothing can be said about change here."]
    if c["share"] < 0.98:
        out.append(f"{c['share'] * 100:.0f} % of the area has been analysed. The rest is unknown, not unchanged.")
    if not d["total"]:
        return out + ["No change was found in the analysed images for the chosen kinds and period."]
    out.append(f"{_n(d['total'])} change{'s' if d['total'] != 1 else ''} were found between {_d(d['first'])} and {_d(d['last'])}, {_ha(d['area_ha'])} in total. Areas of different kinds can overlap.")
    k = max(d["by_category"], key=lambda r: r["area_ha"])
    out.append(f"The largest share by area is “{k['name']}” with {_ha(k['area_ha'])} in {_n(k['events'])} place{'s' if k['events'] != 1 else ''}.")
    if len(d["years"]) > 1:
        y = max(d["years"], key=lambda y: y["events"])
        out.append(f"Most changes were seen in {y['year']} ({_n(y['events'])}).")
    if d["repeated"]:
        out.append(f"{_n(d['repeated'])} place{'s' if d['repeated'] != 1 else ''} changed again after a quiet period.")
    if d["prediction"]:
        h, last = d["prediction"]["horizons"][-1], d["prediction"]["history"][-1]
        out.append(f"Prediction, not an observation: built-up land may go from {_ha(last['built_ha'])} in {last['year']} to {_ha(h['built_ha'])} by {h['year']} (80 % range {_ha(h['low_ha'])} to {_ha(h['high_ha'])}).")
    return out


# ------------------------------------------------------------------------------------------------------------ page

def _img(path) -> str:
    return "data:image/jpeg;base64," + base64.b64encode(path.read_bytes()).decode()


def _pair(frame: dict, images: list[tuple[str, list[str]]], sensor: str) -> str:
    out = []
    for day, items in images:
        try:
            out.append(f'<figure><img src="{_img(imagery.draw(items, frame, sensor))}" alt="Satellite picture of {_d(day)}"><figcaption>{_d(day)}</figcaption></figure>')
        except (imagery.NoPicture, OSError, RuntimeError):
            out.append(f'<figure><div class="none">The picture of {_d(day)} could not be read.</div></figure>')
    return f'<div class="pair">{"".join(out)}</div>'


def _before_after(event_id: str) -> str:
    try:
        im = imagery.for_event(event_id, "optical")
        if len(im["images"]) > 1:
            return _pair(im["frame"], [(o["date"], o["items"]) for o in (im["images"][0], im["images"][-1])], "optical") + (f"<p class='sub'>{html.escape(im['note'])}</p>" if im["note"] else "")
    except (imagery.NoPicture, OSError, RuntimeError, KeyError):
        pass
    return ""


def _bars(years: list[dict]) -> str:
    fam = lambda y: {f: sum(v["area_ha"] for k, v in y["by_category"].items() if intelligence.FAMILY.get(k, "other") == f) for f in FAMILY}
    data = [(y["year"], fam(y)) for y in years]
    top = max((sum(v.values()) for _, v in data), default=0) or 1
    w, h, step = 660, 150, 660 / max(1, len(data))
    out = [f'<svg viewBox="0 0 {w} {h + 34}" role="img" aria-label="Changed area per year">']
    for i, (year, v) in enumerate(data):
        x, bw, y0 = i * step + step * 0.18, min(step * 0.64, 70), h + 12
        for f, ha in v.items():
            if ha > 0:
                bh = ha / top * (h - 6)
                y0 -= bh
                out.append(f'<rect x="{x:.1f}" y="{y0:.1f}" width="{bw:.1f}" height="{max(0.5, bh - 1.5):.1f}" fill="{FAMILY[f][1]}"/>')
        out.append(f'<text x="{x + bw / 2:.1f}" y="{y0 - 4:.1f}" text-anchor="middle">{_n(sum(v.values()))}</text><text x="{x + bw / 2:.1f}" y="{h + 28}" text-anchor="middle">{year}</text>')
    used = [f for f in FAMILY if any(v[f] > 0 for _, v in data)]
    return "".join(out) + "</svg><p class='key'>" + "".join(f'<span><i style="background:{FAMILY[f][1]}"></i>{FAMILY[f][0]}</span>' for f in used) + "</p>"


CSS = """@page{size:A4;margin:18mm 16mm 18mm;@bottom-left{content:"GeoPulse area report";font:8pt sans-serif;color:#66717f}@bottom-right{content:counter(page) " of " counter(pages);font:8pt sans-serif;color:#66717f}}
*{box-sizing:border-box}body{font:14px/1.5 Inter,"Segoe UI","DejaVu Sans",sans-serif;color:#16212e;max-width:760px;margin:0 auto;padding:28px 20px;background:#fff}
h1{font-size:25px;line-height:1.2;margin:0 0 4px}h2{font-size:16px;margin:28px 0 8px;padding-top:12px;border-top:1px solid #c9d0d8;break-after:avoid}h3{font-size:14px;margin:0 0 2px;break-after:avoid}
p{margin:0 0 8px}.sub,.key,figcaption,small{color:#4c5867;font-size:12px}ul{margin:0;padding-left:18px}li{margin-bottom:4px}
table{border-collapse:collapse;width:100%;font-size:12.5px}th,td{text-align:left;padding:5px 8px 5px 0;border-bottom:1px solid #e2e6eb;vertical-align:top}th{font-weight:600}.r{text-align:right}
.pair{display:flex;gap:8px;margin:6px 0 4px}.pair figure{margin:0;width:50%}.pair img{width:100%;display:block;border-radius:3px}.none{background:#eef0f2;padding:40px 12px;text-align:center;font-size:12px}
.ev{break-inside:avoid;margin:0 0 18px}.pred{border-left:3px solid #0e6178;padding-left:12px}svg{width:100%;height:auto;font:11px Inter,"DejaVu Sans",sans-serif;fill:#16212e}
.key span{margin-right:14px}.key i{display:inline-block;width:10px;height:10px;border-radius:2px;margin-right:5px}
@media print{body{padding:0;font-size:10pt;max-width:none}}"""


def render(d: dict[str, Any], say: Callable[[str, float], None] = lambda m, f: None, pictures: bool = True) -> str:
    e, c, H = html.escape, d["coverage"], []
    period = f"{_d(d['start'])} to {_d(d['end'])}" if d["start"] or d["end"] else "all stored dates"
    H.append(f"<h1>{e(d['name'])}</h1><p class='sub'>Report on land change, {_n(d['area_km2'], 1 if d['area_km2'] < 100 else 0)} km², period: {period}. Made on {_d(datetime.now(timezone.utc).isoformat())} with GeoPulse {__version__}.</p>")
    o = d.get("overview")
    if o:
        H.append(f"<h2>In short</h2><p><strong>{e(o['headline'])}</strong></p>" + "".join(f"<p>{e(s)}</p>" for s in o["said"]) + f"<p>{e(o['checked']['text'])}</p>")
    else:
        H.append("<h2>In short</h2><ul>" + "".join(f"<li>{e(s)}</li>" for s in d["summary"]) + "</ul>")
    if o and o["look_first"]:
        H.append(f"<h2>{'Look here first' if o['important'] else 'Places you could check'}</h2>")
        for p in o["look_first"]:
            say(f"Reading pictures of place {p['rank']} of {len(o['look_first'])}", 0.05 + 0.08 * p["rank"])
            H.append(f"<div class='ev'><h3>{p['rank']}. {e(p['where'] or 'In this area')}</h3><p>{e(p['what'])}</p>{_before_after(p['event_id']) if pictures else ''}<p><strong>Why it matters:</strong> {e(p['why'])}</p>"
                     f"<p><strong>{e(p['sure'])}.</strong> {e('. '.join([*p['confidence']['for'], *p['confidence']['against']]))}.</p><p><strong>Next:</strong> {e(p['next'])}</p></div>")
        if o["together"]:
            H.append("<h2>What belongs together</h2><ul>" + "".join(f"<li>{e(t['text'])} {e(t['why'])}</li>" for t in o["together"]) + "</ul>")
    if pictures and c["runs"]:
        try:
            say("Reading pictures of the whole area", 0.15)
            f = imagery.frame(roi_bounds(d["geometry"]))
            a, b = d["start"] or d["first"] or c["first"], d["end"] or c["last"] or date.today().isoformat()
            two = [imagery.near(f, min(x, date.today().isoformat())) for x in (max(a, "2017-02-01"), b)]
            H.append("<h2>The area from above</h2>" + _pair(f, [(x["date"], x["items"]) for x in two], "optical") + f"<p class='sub'>Sentinel-2 true colour, {f['side_km']} km wide.</p>")
        except (imagery.NoPicture, OSError, RuntimeError) as exc:
            H.append(f"<h2>The area from above</h2><p class='sub'>No picture: {e(str(exc))}</p>")
    if d["years"]:
        H.append("<h2>Changed area per year, in hectares</h2>" + _bars(d["years"]) + f"<p class='sub'>Images were compared for {', '.join(map(str, c['years']))}. A year without images is not a year without change.</p>")
        H.append("<h2>Kinds of change</h2><table><tr><th>Kind</th><th>How it was found</th><th class='r'>Places</th><th class='r'>Area</th></tr>" + "".join(f"<tr><td>{e(r['name'])}</td><td>{e(r['label'])}</td><td class='r'>{_n(r['events'])}</td><td class='r'>{_ha(r['area_ha'])}</td></tr>" for r in d["by_category"]) + "</table>")
    if d["events"] and not (o and o["look_first"]):
        H.append("<h2>The most important changes</h2>")
        for i, x in enumerate(d["events"], 1):
            say(f"Reading pictures of change {i} of {len(d['events'])}", 0.25 + 0.6 * i / len(d["events"]))
            pic = _before_after(x["event_id"]) if pictures else ""
            H.append(f"<div class='ev'><h3>{i}. {e(x['name'])}, {_ha(x['area_ha'])}</h3><p>{e(x['course'])} First seen {_d(x['first'])}, last seen {_d(x['last'])}. Found by {x['detectors']} method{'s' if x['detectors'] != 1 else ''} on {x['dates']} date{'s' if x['dates'] != 1 else ''}."
                     + (f" {x['related']} other change{'s' if x['related'] != 1 else ''} within 500 m." if x["related"] else "") + (f" {sites.WATERY}." if x["open_water"] else "")
                     + f"</p>{pic}<p class='sub'>{x['event_id']}, {x['lat']}, {x['lon']}. Priority {x['priority']:.0f} of 100. Review: {e((x['review'] or 'pending').replace('_', ' '))}.</p></div>")
    if d["prediction"]:
        p = d["prediction"]
        H.append(f"<h2>What may come next</h2><div class='pred'><p><strong>Prediction, not an observation.</strong> Built-up land in {e(p['name'] or '')}, from yearly land-cover maps {p['history'][0]['year']} to {p['history'][-1]['year']}.</p><table><tr><th>Year</th><th class='r'>Built-up land</th><th class='r'>80 % range</th><th>Checked on past years</th></tr>"
                 + f"<tr><td>{p['history'][-1]['year']} (observed)</td><td class='r'>{_ha(p['history'][-1]['built_ha'])}</td><td></td><td></td></tr>"
                 + "".join(f"<tr><td>{h['year']}</td><td class='r'>{_ha(h['built_ha'])}</td><td class='r'>{_ha(h['low_ha'])} to {_ha(h['high_ha'])}</td><td>{'yes' if h['tested_horizon'] else 'no, untested this far ahead'}</td></tr>" for h in p["horizons"]) + "</table></div>")
    if o and o["look_first"]:
        H.append("<h2>Codes and positions</h2><table><tr><th>Place</th><th>Code</th><th>Position</th></tr>" + "".join(f"<tr><td>{p['rank']}</td><td>{p['event_id']}</td><td>{p['lat']}, {p['lon']}</td></tr>" for p in o["look_first"]) + "</table>")
    if c["runs"]:
        H.append("<h2>What this is based on</h2><table><tr><th>Analysis</th><th>Images</th><th>Methods</th></tr>" + "".join(
            f"<tr><td>{e(str(r['name']))}<br><small>{r['run_id']}</small></td><td>{len(r['dates'])} dates, {_d(r['dates'][0]) if r['dates'] else ''} to {_d(r['dates'][-1]) if r['dates'] else ''}</td><td>{', '.join({'index': str(r['index']).upper() + ' index', 'cnn': 'neural network', 'sar': 'radar'}[k] for k in r['detectors'])}</td></tr>" for r in c["runs"][:12]) + "</table>")
    H.append("<h2>Limits</h2><ul>" + "".join(f"<li>{e(x)}</li>" for x in LIMITS) + "</ul><p class='sub'>Images: Copernicus Sentinel data, processed by ESA. Land cover: Impact Observatory and Esri.</p>")
    return f"<!doctype html><html lang='en'><head><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'><title>{e(d['name'])}, area report</title><style>{CSS}</style></head><body>{''.join(H)}</body></html>"


def pdf(page: str) -> bytes | None:
    """The same page as PDF, or None when the PDF library is not installed."""
    try:
        import weasyprint      # needs the Pango library of the system
    except (ImportError, OSError):
        return None

    only_inside = weasyprint.URLFetcher(allowed_protocols=["data"])       # the report holds all its pictures itself; nothing else may be opened
    return weasyprint.HTML(string=page, url_fetcher=only_inside).write_pdf()


def to_json(d: dict[str, Any]) -> str:
    return json.dumps(d, default=str, indent=1)
