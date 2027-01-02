"""Figures of the research reports: maps on real satellite pictures and charts, all as SVG, so that they stay sharp in print and on screen.

Nothing is drawn that is not stored: a map shows the picture of one named date, outlines come from the detections, charts from counted rows."""
from __future__ import annotations

import base64
from datetime import date
import html
import math
from pathlib import Path
from typing import Any, Iterable

INK, MUTED, GRID = "#16212e", "#4c5867", "#dfe4ea"
COLOUR = {"building": "#d9480f", "vegetation": "#0b7a55", "water": "#2f6fed", "radar": "#9b2c86", "other": "#66717f"}
LEVEL = {"high": ("Strong evidence", "#0a4c5f"), "medium": ("Some evidence", "#3f8ba3"), "low": ("Weak evidence", "#a3cbd8"), "passing": ("Season, temporary or water's edge", "#d9dde2")}
FONT = 'font-family="Inter, DejaVu Sans, sans-serif"'
_NICE = (50, 100, 200, 250, 500, 1000, 2000, 2500, 5000, 10_000, 20_000)
e = html.escape


def _merc(lon: float, lat: float) -> tuple[float, float]:
    r = 6378137.0
    return math.radians(lon) * r, math.log(math.tan(math.pi / 4 + math.radians(lat) / 2)) * r


def _rings(g: dict) -> Iterable[list]:
    polys = [g["coordinates"]] if g["type"] == "Polygon" else g["coordinates"] if g["type"] == "MultiPolygon" else [p for x in g.get("geometries", []) for p in ([x["coordinates"]] if x["type"] == "Polygon" else x["coordinates"] if x["type"] == "MultiPolygon" else [])]
    for p in polys:
        yield from p


def _deg(v: float, pos: str, neg: str, digits: int) -> str:
    return f"{abs(v):.{digits}f}° {pos if v >= 0 else neg}"


def distance(m: float) -> str:
    return f"{m / 1000:g} km" if m >= 1000 else f"{m:g} m"


def map_figure(frame: dict[str, Any], picture: Path | None, *, area: dict | None = None, outlines: list[tuple[dict, str]] = (), pins: list[dict] = (), cells: list[dict] = (), box: list[float] | None = None, label: str = "", width: int = 1000,
               line: float = 2.4, fade: float = 0.0) -> str:
    """One map with coordinates on its edges, a scale bar and a north arrow. `pins`: {lon, lat, text, colour}. `cells`: {bbox, share, text}."""
    x0, y0, x1, y1 = frame["box"]
    S = float(width)
    k = S / (x1 - x0)
    px = lambda lon, lat: ((_merc(lon, lat)[0] - x0) * k, (y1 - _merc(lon, lat)[1]) * k)
    ml, mb, out = 74, 40, []
    out.append(f'<svg class="map" viewBox="{-ml} -4 {S + ml + 6:.0f} {S + mb + 4:.0f}" role="img" aria-label="{e(label)}" {FONT}>')
    if picture is not None:
        out.append(f'<image x="0" y="0" width="{S:.0f}" height="{S:.0f}" preserveAspectRatio="none" href="data:image/jpeg;base64,{base64.b64encode(Path(picture).read_bytes()).decode()}"/>')
    else:
        out.append(f'<rect width="{S:.0f}" height="{S:.0f}" fill="#eef1f4"/>')
    if fade:
        out.append(f'<rect width="{S:.0f}" height="{S:.0f}" fill="#ffffff" fill-opacity="{fade}"/>')
    for c in cells:
        w, s, ea, n = c["bbox"]
        (ax, ay), (bx, by) = px(w, n), px(ea, s)
        ax, ay, bx, by = max(0, ax), max(0, ay), min(S, bx), min(S, by)
        if bx <= ax or by <= ay:
            continue
        out.append(f'<rect x="{ax + 1:.1f}" y="{ay + 1:.1f}" width="{bx - ax - 2:.1f}" height="{by - ay - 2:.1f}" fill="{c["fill"]}" fill-opacity="0.82"/>')
        if c.get("text"):
            out.append(f'<text x="{(ax + bx) / 2:.1f}" y="{(ay + by) / 2 + 8:.1f}" text-anchor="middle" font-size="23" font-weight="600" fill="{c.get("ink", INK)}">{e(c["text"])}</text>')

    def path(g: dict) -> str:
        return "".join("M" + "L".join(f"{a:.1f} {b:.1f}" for a, b in (px(*p[:2]) for p in r)) + "Z" for r in _rings(g))
    if area:
        out.append(f'<path d="{path(area)}" fill="none" stroke="#ffffff" stroke-width="5"/><path d="{path(area)}" fill="none" stroke="{INK}" stroke-width="2" stroke-dasharray="10 6"/>')
    for g, colour in outlines:
        d = path(g)
        out.append(f'<path d="{d}" fill="none" stroke="#ffffff" stroke-width="{line * 2.1:.1f}" stroke-linejoin="round"/><path d="{d}" fill="none" stroke="{colour}" stroke-width="{line}" stroke-linejoin="round"/>')
    if box:
        (ax, ay), (bx, by) = px(box[0], box[3]), px(box[2], box[1])
        out.append(f'<rect x="{ax:.1f}" y="{ay:.1f}" width="{max(8, bx - ax):.1f}" height="{max(8, by - ay):.1f}" fill="none" stroke="#ffffff" stroke-width="7"/><rect x="{ax:.1f}" y="{ay:.1f}" width="{max(8, bx - ax):.1f}" height="{max(8, by - ay):.1f}" fill="none" stroke="#d9480f" stroke-width="3.5"/>')
    for p in pins:
        a, b = px(p["lon"], p["lat"])
        out.append(f'<circle cx="{a:.1f}" cy="{b:.1f}" r="19" fill="{p.get("colour", INK)}" stroke="#ffffff" stroke-width="3"/><text x="{a:.1f}" y="{b + 8:.1f}" text-anchor="middle" font-size="22" font-weight="700" fill="#ffffff">{e(str(p["text"]))}</text>')
    # coordinates on the edges
    w, s, ea, n = frame["bbox"]
    span = ea - w
    step = next(v for v in (0.0005, 0.001, 0.002, 0.005, 0.01, 0.02, 0.05, 0.1, 0.2, 0.5, 1) if span / v <= 5)
    digits = max(2, len(f"{step:g}".split(".")[-1]) if step < 1 else 0)
    i = math.ceil(w / step)
    while i * step < ea:
        a, _ = px(i * step, s)
        if 50 < a < S - 50:
            out.append(f'<path d="M{a:.1f} {S:.0f}v8" stroke="{MUTED}"/><text x="{a:.1f}" y="{S + 30:.0f}" text-anchor="middle" font-size="17" fill="{MUTED}">{_deg(i * step, "E", "W", digits)}</text>')
        i += 1
    i = math.ceil(s / step)
    while i * step < n:
        _, b = px(w, i * step)
        if 50 < b < S - 50:
            out.append(f'<path d="M0 {b:.1f}h-8" stroke="{MUTED}"/><text transform="translate(-20 {b:.1f}) rotate(-90)" text-anchor="middle" font-size="17" fill="{MUTED}">{_deg(i * step, "N", "S", digits)}</text>')
        i += 1
    out.append(f'<rect width="{S:.0f}" height="{S:.0f}" fill="none" stroke="{MUTED}"/>')
    # scale bar: map units are longer than ground units away from the equator
    per_m = k / math.cos(math.radians((s + n) / 2))
    length = max((v for v in _NICE if v * per_m <= S * 0.28), default=_NICE[0])
    L = length * per_m
    out.append(f'<g transform="translate(24 {S - 30:.0f})"><rect x="-12" y="-36" width="{L + 24:.1f}" height="52" rx="4" fill="#ffffff" fill-opacity="0.9"/><rect width="{L / 2:.1f}" height="7" fill="{INK}"/><rect x="{L / 2:.1f}" width="{L / 2:.1f}" height="7" fill="#ffffff" stroke="{INK}"/><text y="-9" font-size="20" font-weight="600" fill="{INK}">{distance(length)}</text></g>')
    out.append(f'<g transform="translate({S - 48:.0f} 58)"><circle r="36" fill="#ffffff" fill-opacity="0.9"/><path d="M0 -24L10 12L0 5L-10 12Z" fill="{INK}"/><text y="29" text-anchor="middle" font-size="17" font-weight="700" fill="{INK}">N</text></g>')
    return "".join(out) + "</svg>"


# ------------------------------------------------------------------------------------------------------------ charts

def _num(v: float) -> str:
    return f"{v:,.0f}" if v >= 10 or v == 0 else f"{v:.1f}"


def _top(v: float) -> float:
    if v <= 0:
        return 1.0
    m = 10 ** math.floor(math.log10(v))
    return next(x * m for x in (1, 2, 2.5, 5, 10) if x * m >= v)


def small_multiples(names: list[str], rows: list[tuple[str, str, list[float]]], unit: str, label: str) -> str:
    """One row of columns for each series, each with its own scale from zero, so that a small series stays readable. The scale is written beside it."""
    W, left, h, gap = 720, 168, 62, 34
    step = (W - left - 8) / max(1, len(names))
    H = len(rows) * (h + gap) + 30
    out = [f'<svg viewBox="0 0 {W} {H}" role="img" aria-label="{e(label)}" {FONT} font-size="12.5" fill="{INK}">']
    for r, (title, colour, values) in enumerate(rows):
        top, y = _top(max(values, default=0)), r * (h + gap) + 20
        out.append(f'<text x="0" y="{y + 14}" font-weight="600">{e(title)}</text><text x="0" y="{y + 31}" fill="{MUTED}" font-size="11.5">0 to {_num(top)} {e(unit)}</text>')
        out.append(f'<path d="M{left} {y}H{W}M{left} {y + h}H{W}" stroke="{GRID}" fill="none"/>')
        for i, v in enumerate(values):
            bw, cx = min(24, step * 0.6), left + step * (i + 0.5)
            bh = v / top * h
            if v > 0:
                q = min(4, bh)
                out.append(f'<path d="M{cx - bw / 2:.1f} {y + h:.1f}v{-(bh - q):.1f}q0 {-q:.1f} {q:.1f} {-q:.1f}h{bw - 2 * q:.1f}q{q:.1f} 0 {q:.1f} {q:.1f}v{bh - q:.1f}z" fill="{colour}"><title>{e(names[i])}: {_num(v)} {e(unit)}</title></path>')
            out.append(f'<text x="{cx:.1f}" y="{y + h - bh - 5:.1f}" text-anchor="middle" font-size="12">{_num(v)}</text>')
    y = len(rows) * (h + gap) + 8
    for i, n in enumerate(names):
        out.append(f'<text x="{left + step * (i + 0.5):.1f}" y="{y}" text-anchor="middle" fill="{MUTED}">{e(n)}</text>')
    return "".join(out) + "</svg>"


def gain_loss(names: list[str], gain: list[float], loss: list[float], unit: str, label: str, words: tuple[str, str] = ("Gain", "Loss"), colours: tuple[str, str] = ("#0b7a55", "#d9480f")) -> str:
    """Gain above and loss below one zero line, on one scale. The side says which is which, so colour is not needed to read it."""
    W, left, half = 720, 60, 96
    top, step = _top(max([*gain, *loss, 0])), (W - 68) / max(1, len(names))
    mid = half + 22
    out = [f'<svg viewBox="0 0 {W} {2 * half + 74}" role="img" aria-label="{e(label)}" {FONT} font-size="12.5" fill="{INK}">']
    for f in (-1, -0.5, 0.5, 1):
        out.append(f'<path d="M{left} {mid - f * half:.1f}H{W}" stroke="{GRID}"/><text x="{left - 8}" y="{mid - f * half + 4:.1f}" text-anchor="end" fill="{MUTED}" font-size="11.5">{_num(abs(f) * top)}</text>')
    for i, n in enumerate(names):
        cx, bw = left + step * (i + 0.5), min(24, step * 0.5)
        for v, up, c, w in ((gain[i], True, colours[0], words[0]), (loss[i], False, colours[1], words[1])):
            bh = v / top * half
            if v > 0:
                out.append(f'<rect x="{cx - bw / 2:.1f}" y="{mid - bh if up else mid + 1:.1f}" width="{bw:.1f}" height="{max(1, bh - 1):.1f}" rx="2" fill="{c}"><title>{w}, {e(n)}: {_num(v)} {e(unit)}</title></rect>')
            out.append(f'<text x="{cx:.1f}" y="{mid - bh - 6 if up else mid + bh + 16:.1f}" text-anchor="middle">{_num(v)}</text>')
        out.append(f'<text x="{cx:.1f}" y="{2 * half + 62}" text-anchor="middle" fill="{MUTED}">{e(n)}</text>')
    out.append(f'<path d="M{left} {mid}H{W}" stroke="{INK}"/><text x="{W}" y="12" text-anchor="end" font-weight="600">{words[0]} above, {words[1].lower()} below the line, {e(unit)}</text>')
    return "".join(out) + "</svg>"


def evidence_bars(rows: list[tuple[str, dict[str, int]]], label: str, unit: str = "places") -> str:
    """How strong the evidence of each kind is: one bar per kind, parts from strong to weak, and the total at its end."""
    rows = [r for r in rows if sum(r[1].values())]
    W, left, bar = 720, 190, 20
    top = max((sum(r[1].values()) for r in rows), default=1)
    wide = W - left - 52
    out = [f'<svg viewBox="0 0 {W} {len(rows) * 36 + 34}" role="img" aria-label="{e(label)}" {FONT} font-size="12.5" fill="{INK}">']
    for r, (name, v) in enumerate(rows):
        x, y = float(left), r * 36 + 6
        out.append(f'<text x="0" y="{y + 15}">{e(name)}</text>')
        for k, (word, colour) in LEVEL.items():
            n = v.get(k, 0)
            w = n / top * wide
            if n:
                out.append(f'<rect x="{x:.1f}" y="{y}" width="{max(1, w - 2):.1f}" height="{bar}" rx="2" fill="{colour}"><title>{e(name)}, {word.lower()}: {n:,} {unit}</title></rect>')
                if w > 34:
                    out.append(f'<text x="{x + w / 2 - 1:.1f}" y="{y + 15}" text-anchor="middle" fill="{"#ffffff" if k in ("high", "medium") else INK}">{n:,}</text>')
                x += w
        out.append(f'<text x="{x + 6:.1f}" y="{y + 15}" font-weight="600">{sum(v.values()):,}</text>')
    x, y = 0.0, len(rows) * 36 + 24
    for k, (word, colour) in LEVEL.items():
        out.append(f'<rect x="{x:.0f}" y="{y - 10}" width="12" height="12" rx="2" fill="{colour}"/><text x="{x + 18:.0f}" y="{y}" fill="{MUTED}">{word}</text>')
        x += 42 + 6.6 * len(word)
    return "".join(out) + "</svg>"


def line_chart(series: list[tuple[str, str, list[tuple[str, float]]]], label: str, *, marks: list[tuple[str, str]] = (), y_name: str = "", y_range: tuple[float, float] | None = None, digits: int = 2) -> str:
    """Values at their real dates. A dot is an observation; the line between two dots only connects them and is no measurement."""
    W, H, l, r, t, b = 720, 250, 52, 118, 26, 34
    pts = [(date.fromisoformat(d[:10]).toordinal(), v) for _, _, s in series for d, v in s]
    if not pts:
        return ""
    a, z = min(p[0] for p in pts), max(p[0] for p in pts)
    lo, hi = y_range or (min(p[1] for p in pts), max(p[1] for p in pts))
    if y_range is None:
        room = (hi - lo) * 0.12 or 0.05
        lo, hi = lo - room, hi + room
    X = lambda d: l + (d - a) / max(1, z - a) * (W - l - r)
    Y = lambda v: t + (hi - v) / (hi - lo) * (H - t - b)
    out = [f'<svg viewBox="0 0 {W} {H}" role="img" aria-label="{e(label)}" {FONT} font-size="12" fill="{INK}">', f'<text x="0" y="12" fill="{MUTED}">{e(y_name)}</text>']
    for i in range(5):
        v = lo + (hi - lo) * i / 4
        out.append(f'<path d="M{l} {Y(v):.1f}H{W - r}" stroke="{GRID}"/><text x="{l - 7}" y="{Y(v) + 4:.1f}" text-anchor="end" fill="{MUTED}">{v:.{digits}f}</text>')
    for y in range(date.fromordinal(a).year, date.fromordinal(z).year + 2):
        d = date(y, 1, 1).toordinal()
        if a <= d <= z:
            out.append(f'<path d="M{X(d):.1f} {H - b}v5" stroke="{MUTED}"/><text x="{X(d):.1f}" y="{H - b + 19}" text-anchor="middle" fill="{MUTED}">{y}</text>')
    for d, word in marks:
        x = X(date.fromisoformat(d[:10]).toordinal())
        out.append(f'<path d="M{x:.1f} {t}V{H - b}" stroke="{MUTED}" stroke-width="1.5" stroke-dasharray="6 4"/><text x="{x + 4:.1f}" y="{t + 9}" fill="{MUTED}" font-size="11">{e(word)}</text>')
    ends: list[float] = []
    for name, colour, s in series:
        p = [(X(date.fromisoformat(d[:10]).toordinal()), Y(v), d, v) for d, v in sorted(s)]
        out.append('<path d="M' + "L".join(f"{x:.1f} {y:.1f}" for x, y, *_ in p) + f'" fill="none" stroke="{colour}" stroke-width="2" stroke-linejoin="round"/>')
        out += [f'<circle cx="{x:.1f}" cy="{y:.1f}" r="4.5" fill="{colour}" stroke="#ffffff" stroke-width="2"><title>{e(name)}, {d[:10]}: {v:.{digits}f}</title></circle>' for x, y, d, v in p]
        y = p[-1][1]
        while any(abs(y - q) < 15 for q in ends):
            y += 15
        ends.append(y)
        out.append(f'<rect x="{p[-1][0] + 9:.1f}" y="{y - 5:.1f}" width="9" height="9" rx="2" fill="{colour}"/><text x="{p[-1][0] + 22:.1f}" y="{y + 4:.1f}">{e(name)}</text>')
    return "".join(out) + "</svg>"
