"use client";
import { useEffect, useMemo, useRef, useState } from "react";
import { fmt, fmtDate } from "@/lib/format";

type P = { x: string; value: number };
type F = P & { low: number; high: number };

/** One measured series (solid) followed by the model's forecast (dashed line, shaded 80 % range). `x` is an ISO date or a year. */
export default function ForecastChart({ history, forecast, unit, name, digits = 2, height = 230 }: { history: P[]; forecast: F[]; unit: string; name: string; digits?: number; height?: number }) {
  const [hover, setHover] = useState<number | null>(null);
  const [table, setTable] = useState(false);
  const [W, setW] = useState(760), box = useRef<HTMLDivElement>(null);
  useEffect(() => {      // the letters keep their size on a phone
    if (!box.current) return;
    const o = new ResizeObserver(([e]) => setW(Math.max(300, Math.min(1000, Math.round(e.contentRect.width)))));
    o.observe(box.current);
    return () => o.disconnect();
  }, []);
  const m = { l: 58, r: 20, t: 14, b: 28 };
  const rows = useMemo(() => [...history.map((h) => ({ ...h, low: null as number | null, high: null as number | null, f: false })), ...forecast.map((h) => ({ ...h, f: true }))], [history, forecast]);
  if (history.length < 2) return <p className="caption">Not enough values to draw a chart.</p>;
  const time = (x: string) => (x.length === 4 ? Date.UTC(+x, 0, 1) : Date.parse(x));
  const label = (x: string) => (x.length === 4 ? x : fmtDate(x));
  const last = history[history.length - 1];
  const all = rows.flatMap((r) => [r.value, ...(r.low !== null ? [r.low, r.high as number] : [])]);
  const lo = Math.min(...all), hi = Math.max(...all), pad = (hi - lo) * 0.08 || Math.abs(hi) * 0.05 || 0.05;
  const t0 = time(rows[0].x), t1 = time(rows[rows.length - 1].x);
  const X = (x: string) => m.l + ((time(x) - t0) / (t1 - t0 || 1)) * (W - m.l - m.r);
  const Y = (v: number) => height - m.b - ((v - lo + pad) / (hi - lo + 2 * pad)) * (height - m.t - m.b);
  const rough = (hi - lo || 1) / 4, p10 = 10 ** Math.floor(Math.log10(rough)), step = [1, 2, 5, 10].map((k) => k * p10).find((v) => v >= rough)!;
  const ticks = Array.from({ length: 12 }, (_, i) => (Math.ceil(lo / step) + i) * step).filter((v) => v <= hi + pad / 2);
  const band = [{ x: last.x, low: last.value, high: last.value }, ...forecast];
  // one mark per year, or per second, third … year where they would touch
  const y0 = +rows[0].x.slice(0, 4), y1 = +rows[rows.length - 1].x.slice(0, 4), whole = rows[0].x.length === 4, every = Math.max(1, Math.ceil(((y1 - y0 + 1) * 52) / (W - m.l - m.r)));
  const marks = Array.from({ length: y1 - y0 + 1 }, (_, i) => y0 + i).filter((y) => (y - y0) % every === 0).map((y) => ({ y, x: X(whole ? String(y) : `${y}-01-01`) })).filter((t) => t.x >= m.l - 1 && t.x <= W - m.r + 1);
  const h = hover !== null ? rows[hover] : null;
  return (
    <div ref={box}>
      <div className="mb-1 flex flex-wrap items-center justify-between gap-2 text-note">
        <div className="flex flex-wrap gap-4 text-ink-2">
          <span className="inline-flex items-center gap-1.5"><svg width="20" height="8" aria-hidden><line x1="0" x2="20" y1="4" y2="4" stroke="var(--color-accent)" strokeWidth="2" /></svg>Observed</span>
          <span className="inline-flex items-center gap-1.5"><svg width="20" height="8" aria-hidden><rect width="20" height="8" fill="var(--color-accent)" opacity="0.16" /><line x1="0" x2="20" y1="4" y2="4" stroke="var(--color-accent)" strokeWidth="2" strokeDasharray="4 3" /></svg>Model forecast with 80 % range</span>
        </div>
        <button className="text-accent" onClick={() => setTable(!table)}>{table ? "Show chart" : "Show as table"}</button>
      </div>
      {table ? (
        <table className="data"><thead><tr><th>Date</th><th>Type</th><th className="text-right">{name} ({unit})</th><th className="text-right">80 % range</th></tr></thead>
          <tbody>{rows.map((r) => <tr key={r.x + r.f}><td>{label(r.x)}</td><td>{r.f ? "Forecast" : "Observed"}</td><td className="num text-right">{fmt(r.value, digits)}</td><td className="num text-right">{r.low !== null ? `${fmt(r.low, digits)} to ${fmt(r.high, digits)}` : "—"}</td></tr>)}</tbody></table>
      ) : (
        <div className="relative">
          <svg viewBox={`0 0 ${W} ${height}`} className="w-full" role="img" aria-label={`${name}: observed values and forecast`} onMouseLeave={() => setHover(null)}
            onMouseMove={(e) => {
              const r = e.currentTarget.getBoundingClientRect();
              const px = ((e.clientX - r.left) / r.width) * W;
              setHover(rows.reduce((b, q, i) => (Math.abs(X(q.x) - px) < Math.abs(X(rows[b].x) - px) ? i : b), 0));
            }}>
            {ticks.map((v, i) => <g key={i}><line x1={m.l} x2={W - m.r} y1={Y(v)} y2={Y(v)} stroke="var(--color-line)" /><text x={m.l - 6} y={Y(v) + 4} textAnchor="end" fontSize="13" fill="var(--color-muted)">{fmt(v, step >= 1 ? 0 : digits)}</text></g>)}
            {marks.map((t) => <g key={t.y}><line x1={t.x} x2={t.x} y1={height - m.b} y2={height - m.b + 5} stroke="var(--color-line-strong)" /><text x={Math.min(W - m.r - 14, Math.max(m.l + 14, t.x))} y={height - 8} fontSize="13" fill="var(--color-muted)" textAnchor="middle">{t.y}</text></g>)}
            {forecast.length > 0 && <>
              <polygon fill="var(--color-accent)" opacity="0.16" points={[...band.map((b) => `${X(b.x)},${Y(b.high)}`), ...[...band].reverse().map((b) => `${X(b.x)},${Y(b.low)}`)].join(" ")} />
              <polyline fill="none" stroke="var(--color-accent)" strokeWidth={2} strokeDasharray="5 4" points={[last, ...forecast].map((p) => `${X(p.x)},${Y(p.value)}`).join(" ")} />
            </>}
            <polyline fill="none" stroke="var(--color-accent)" strokeWidth={2} strokeLinejoin="round" points={history.map((p) => `${X(p.x)},${Y(p.value)}`).join(" ")} />
            <circle cx={X(last.x)} cy={Y(last.value)} r={4} fill="var(--color-accent)" stroke="var(--color-paper)" strokeWidth={2} />
            {h && <><line x1={X(h.x)} x2={X(h.x)} y1={m.t} y2={height - m.b} stroke="var(--color-line-strong)" /><circle cx={X(h.x)} cy={Y(h.value)} r={4.5} fill={h.f ? "var(--color-paper)" : "var(--color-accent)"} stroke="var(--color-accent)" strokeWidth={2} /></>}
          </svg>
          {h && <div className="pointer-events-none absolute top-0 rounded-md border border-line-strong bg-paper px-2 py-1 text-note shadow-sm" style={X(h.x) > W / 2 ? { right: `${100 - (X(h.x) / W) * 100 + 1}%` } : { left: `${(X(h.x) / W) * 100 + 1}%` }}>
            <strong className="num">{fmt(h.value, digits)} {unit}</strong><br />{label(h.x)} · {h.f ? "forecast" : "observed"}{h.low !== null && <><br />{fmt(h.low, digits)} to {fmt(h.high, digits)}</>}
          </div>}
        </div>
      )}
    </div>
  );
}
