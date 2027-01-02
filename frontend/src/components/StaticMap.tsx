"use client";
// A map that only shows: picture tiles and an SVG over them, without the map engine (270 KB less to load). Used wherever nobody needs to move the map.
import Link from "@/components/Link";
import { useEffect, useMemo, useRef, useState } from "react";
import { familyColor } from "@/lib/explore";
import { useSpeed } from "@/lib/prefs";
import type { Bbox, Geometry } from "@/lib/types";

const TILE = 256;
const SOURCES = {
  map: { url: (z: number, x: number, y: number) => `https://tile.openstreetmap.org/${z}/${x}/${y}.png`, by: "© OpenStreetMap contributors", href: "https://www.openstreetmap.org/copyright", max: 18 },
  satellite: { url: (z: number, x: number, y: number) => `https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/${z}/${y}/${x}`, by: "© Esri, Maxar, Earthstar Geographics. Date unknown", href: "https://www.esri.com", max: 18 },
};
const X = (lon: number) => (lon + 180) / 360;
const Y = (lat: number) => { const s = Math.sin((Math.max(-85, Math.min(85, lat)) * Math.PI) / 180); return 0.5 - Math.log((1 + s) / (1 - s)) / (4 * Math.PI); };
export type Dot = { lon: number; lat: number; family: string; n?: number; rank?: number; href?: string; label?: string; weak?: boolean; pick?: () => void; on?: boolean };
/** A picture laid over the map. Corners: upper left, upper right, lower right, lower left. */
export type Overlay = { url: string; coordinates: [number, number][] | number[][]; opacity?: number };
export type Shape = { geometry: Geometry; color?: string; fill?: boolean; dashed?: boolean; /** what is selected */ on?: boolean };

const rings = (g: Geometry) => ((g.type === "Polygon" ? [g.coordinates] : g.coordinates) as number[][][][]).flat();

export default function StaticMap({ bbox, dots = [], shapes = [], images = [], base = "map", label, className = "", pad = 28, maxZoom = 16, frame }: { bbox: Bbox; dots?: Dot[]; shapes?: Shape[]; images?: Overlay[]; base?: keyof typeof SOURCES; label: string; className?: string; pad?: number; maxZoom?: number; /** With coordinates at the edges, a scale bar and the position of the pointer. */ frame?: boolean }) {
  const box = useRef<HTMLDivElement>(null);
  const [size, setSize] = useState<[number, number] | null>(null);
  const [lost, setLost] = useState(0);
  const [at, setAt] = useState<[number, number] | null>(null);
  const speed = useSpeed();
  useEffect(() => {
    if (!box.current) return;
    const o = new ResizeObserver(([e]) => setSize([Math.round(e.contentRect.width), Math.round(e.contentRect.height)]));
    o.observe(box.current);
    return () => o.disconnect();
  }, []);
  const src = SOURCES[base];
  const view = useMemo(() => {
    if (!size || !size[0] || !size[1]) return null;
    const [w, h] = size, x0 = X(bbox[0]), x1 = X(bbox[2]), y0 = Y(bbox[3]), y1 = Y(bbox[1]);
    const zoom = Math.min(maxZoom, Math.max(0.6, Math.log2(Math.min(Math.max(1, w - 2 * pad) / (TILE * Math.max(x1 - x0, 1e-7)), Math.max(1, h - 2 * pad) / (TILE * Math.max(y1 - y0, 1e-7))))));
    const scale = TILE * 2 ** zoom, left = ((x0 + x1) / 2) * scale - w / 2, top = ((y0 + y1) / 2) * scale - h / 2;
    const z = Math.min(src.max, Math.max(0, Math.round(zoom - (speed === "light" ? 0.5 : 0)))), t = scale / 2 ** z, n = 2 ** z;
    const tiles = [];
    for (let i = Math.floor(left / t); i * t < left + w; i++) for (let j = Math.max(0, Math.floor(top / t)); j < n && j * t < top + h; j++) tiles.push({ key: `${z}/${i}/${j}`, url: src.url(z, ((i % n) + n) % n, j), x: i * t - left, y: j * t - top, s: t });
    const lonAt = (px: number) => ((px + left) / scale) * 360 - 180, latAt = (py: number) => (Math.atan(Math.sinh(Math.PI * (1 - (2 * (py + top)) / scale))) * 180) / Math.PI;
    return { w, h, tiles, lonAt, latAt, metres: (40075016.7 * Math.cos((latAt(h / 2) * Math.PI) / 180)) / scale, px: (lon: number, lat: number): [number, number] => [X(lon) * scale - left, Y(lat) * scale - top] };
  }, [size, bbox, pad, maxZoom, src, speed]);
  // Counts that would lie on top of each other become one, so that every number can be read.
  const shown = useMemo(() => {
    if (!view || !dots.some((d) => d.n)) return dots;
    const out: (Dot & { n: number; of: Record<string, number> })[] = [];
    for (const d of [...dots].sort((a, b) => (b.n || 1) - (a.n || 1))) {
      const [x, y] = view.px(d.lon, d.lat), n = d.n || 1, near = out.find((o) => { const [u, v] = view.px(o.lon, o.lat); return Math.hypot(u - x, v - y) < 30; });
      if (!near) { out.push({ ...d, n, of: { [d.family]: n } }); continue; }
      near.lon = (near.lon * near.n + d.lon * n) / (near.n + n); near.lat = (near.lat * near.n + d.lat * n) / (near.n + n); near.n += n; near.of[d.family] = (near.of[d.family] || 0) + n;
      near.family = Object.entries(near.of).sort((a, b) => b[1] - a[1])[0][0]; near.label = `${near.n.toLocaleString("en-GB")} changes, mostly ${near.family}`;
    }
    return out;
  }, [dots, view]);
  const most = Math.max(...shown.map((d) => d.n || 1), 1);
  return (
    <div ref={box} role="group" aria-label={label} className={`relative overflow-hidden bg-line/60 ${className}`} onMouseMove={frame ? (e) => { const r = e.currentTarget.getBoundingClientRect(); setAt([e.clientX - r.left, e.clientY - r.top]); } : undefined} onMouseLeave={frame ? () => setAt(null) : undefined}>
      {view && <>
        <div aria-hidden className={base === "map" ? "static-base absolute inset-0" : "absolute inset-0"}>{/* eslint-disable-next-line @next/next/no-img-element */}
          {view.tiles.map((t) => <img key={t.key} src={t.url} alt="" draggable={false} loading="lazy" decoding="async" onError={(e) => { e.currentTarget.style.visibility = "hidden"; setLost((n) => n + 1); }} className="absolute max-w-none select-none" style={{ left: Math.round(t.x), top: Math.round(t.y), width: Math.ceil(t.s), height: Math.ceil(t.s) }} />)}</div>
        {images.map((o) => { const [x0, y0] = view.px(o.coordinates[0][0], o.coordinates[0][1]), [x1, y1] = view.px(o.coordinates[2][0], o.coordinates[2][1]); /* eslint-disable-next-line @next/next/no-img-element */
          return <img key={o.url} src={o.url} alt="" draggable={false} decoding="async" className="absolute max-w-none select-none" style={{ left: x0, top: y0, width: x1 - x0, height: y1 - y0, opacity: o.opacity ?? 1, imageRendering: "pixelated" }} />; })}
        <svg aria-hidden width={view.w} height={view.h} className="absolute inset-0" strokeLinejoin="round">
          {shapes.map((s, i) => { const d = rings(s.geometry).map((r) => `M${r.map(([x, y]) => view.px(x, y).map((v) => v.toFixed(1)).join(" ")).join("L")}Z`).join(""), c = s.on ? "#ffd23f" : s.color || "var(--color-accent)"; return <g key={i}><path d={d} fill="none" stroke={base === "satellite" ? "#0d1010" : "#fff"} strokeWidth={s.on ? 6 : 4} opacity={base === "satellite" ? 0.55 : 0.75} /><path d={d} fill={s.fill ? c : "none"} fillOpacity={s.on ? ".14" : ".32"} stroke={c} strokeWidth={s.on ? 3 : 1.8} strokeDasharray={s.dashed ? "5 4" : undefined} /></g>; })}
        </svg>
        {shown.map((d, i) => {
          const [x, y] = view.px(d.lon, d.lat), c = familyColor(d.family), r = d.rank ? (d.on ? 16 : 14) : d.n && d.n > 1 ? 9 + 13 * Math.sqrt(d.n / most) : 6;
          if (x < -r || y < -r || x > view.w + r || y > view.h + r) return null;
          const look = { left: x - r, top: y - r, width: 2 * r, height: 2 * r, background: d.weak ? "#fff" : c, color: d.weak ? "#13202b" : "#fff", boxShadow: d.on ? "0 0 0 3px #ffd23f, 0 0 0 4px rgb(13 16 16/.7)" : d.weak ? `inset 0 0 0 2.5px ${c}, 0 0 0 1px rgb(255 255 255/.8)` : "0 0 0 1.5px rgb(255 255 255/.9)", opacity: d.rank ? 1 : 0.86 };
          const cls = "num absolute flex items-center justify-center rounded-full text-mini font-semibold no-underline hover:z-10 hover:text-white", text = d.rank || (d.n && d.n > 9 ? d.n.toLocaleString("en-GB") : "");
          return d.pick ? <button key={i} type="button" onClick={d.pick} aria-pressed={!!d.on} aria-label={d.label} title={d.label} className={cls} style={look}>{text}</button> : d.href ? <Link key={i} href={d.href} prefetch={false} aria-label={d.label} title={d.label} className={cls} style={look}>{text}</Link> : <span key={i} title={d.label} className={cls} style={look}>{text}</span>;
        })}
        {frame && <Graticule v={view} at={at} />}
        {lost > view.tiles.length / 2 && <span role="status" className="absolute bottom-5 left-2 rounded-md bg-paper/95 px-2 py-0.5 text-note text-ink-2">The background map cannot be reached</span>}
        <a href={src.href} target="_blank" rel="noreferrer" className="absolute bottom-0 right-0 bg-paper/80 px-1.5 text-[12px] text-ink-2 no-underline">{src.by}</a>
      </>}
    </div>
  );
}
type Seen = { w: number; h: number; lonAt: (x: number) => number; latAt: (y: number) => number; metres: number; px: (lon: number, lat: number) => [number, number] };
const round = (v: number, steps: number[]) => { const p = 10 ** Math.floor(Math.log10(v)); return (steps.find((s) => s * p >= v) || 10) * p; };
const LABEL = "num pointer-events-none absolute bg-[#0e1111cc] px-1.5 text-mini leading-5 text-[#f2f4f2]";
/** Coordinates at the edges, a scale bar and the position of the pointer (WGS 84). */
function Graticule({ v, at }: { v: Seen; at: [number, number] | null }) {
  const [w, e, n, s] = [v.lonAt(0), v.lonAt(v.w), v.latAt(0), v.latAt(v.h)], step = round(((e - w) / v.w) * 130, [1, 2, 5]), digits = Math.max(0, Math.ceil(-Math.log10(step)));
  const marks = (a: number, b: number) => Array.from({ length: Math.max(0, Math.floor(b / step) - Math.ceil(a / step) + 1) }, (_, i) => (Math.ceil(a / step) + i) * step);
  const long = [1, 2, 5, 10, 20, 50, 100, 200, 500].map((k) => k * 100).filter((m) => m / v.metres <= 130).pop() || 100;
  return <div aria-hidden className="pointer-events-none absolute inset-0">
    {marks(w, e).map((x) => { const p = v.px(x, n)[0]; return <div key={x}><span className="absolute inset-y-0 w-px bg-white/20" style={{ left: p }} />{p > 60 && p < v.w - 40 && <span className={`${LABEL} top-0 -translate-x-1/2`} style={{ left: p }}>{Math.abs(x).toFixed(digits)}°{x >= 0 ? "E" : "W"}</span>}</div>; })}
    {marks(s, n).map((y) => { const p = v.px(w, y)[1]; return <div key={y}><span className="absolute inset-x-0 h-px bg-white/20" style={{ top: p }} />{p > 24 && p < v.h - 44 && <span className={`${LABEL} left-0 -translate-y-1/2`} style={{ top: p }}>{Math.abs(y).toFixed(digits)}°{y >= 0 ? "N" : "S"}</span>}</div>; })}
    <div className="absolute bottom-2 left-2 bg-[#0e1111cc] px-2 pb-1 pt-0.5 text-mini text-[#f2f4f2]"><span className="num">{long >= 1000 ? `${long / 1000} km` : `${long} m`}</span><span className="block h-[5px] border border-t-0 border-[#f2f4f2]" style={{ width: long / v.metres }} /></div>
    {at && <span className={`${LABEL} right-0 top-0`}>{v.latAt(at[1]).toFixed(5)}, {v.lonAt(at[0]).toFixed(5)}</span>}
  </div>;
}
/** The box around one outline. */
export const bounds = (g: Geometry): Bbox => { const p = rings(g).flat(); return [Math.min(...p.map((x) => x[0])), Math.min(...p.map((x) => x[1])), Math.max(...p.map((x) => x[0])), Math.max(...p.map((x) => x[1]))]; };
export const boxOf = (b: Bbox[]): Bbox => [Math.min(...b.map((x) => x[0])), Math.min(...b.map((x) => x[1])), Math.max(...b.map((x) => x[2])), Math.max(...b.map((x) => x[3]))];
