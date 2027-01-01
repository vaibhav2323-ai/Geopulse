"use client";
// Small SVG charts drawn from backend numbers only. Thin marks, recessive axes, hover tooltip, legend + table fallback.
import { useMemo, useState } from "react";
import { fmt, fmtDate } from "@/lib/format";

// Same series colours as terramind/legends.py INDEX_COLORS (validated: CVD-separable; MNDWI is low-contrast, so every
// series is also direct-labelled and a table view is offered).
export const INDEX_COLORS: Record<string, string> = { ndvi: "#2ca25f", ndwi: "#3182bd", mndwi: "#17becf", ndbi: "#e6550d" };

type Pt = { date: string; value: number | null };

function scale(d0: number, d1: number, r0: number, r1: number) {
  return (v: number) => (d1 === d0 ? (r0 + r1) / 2 : r0 + ((v - d0) / (d1 - d0)) * (r1 - r0));
}
function niceTicks(lo: number, hi: number, n = 5) {
  const span = hi - lo || 1;
  const step = Math.pow(10, Math.floor(Math.log10(span / n)));
  const err = span / n / step;
  const s = step * (err >= 7.5 ? 10 : err >= 3.5 ? 5 : err >= 1.5 ? 2 : 1);
  const out = [];
  for (let v = Math.ceil(lo / s) * s; v <= hi + 1e-9; v += s) out.push(+v.toFixed(6));
  return out;
}

export function TimeSeriesChart({ series, height = 220, yLabel, labels }: { series: { key: string; label: string; points: Pt[] }[]; height?: number; yLabel: string; labels?: Record<string, string> }) {
  const [hover, setHover] = useState<number | null>(null);
  const [table, setTable] = useState(false);
  const width = 760;
  const m = { l: 46, r: 70, t: 12, b: 28 };
  const dates = useMemo(() => Array.from(new Set(series.flatMap((s) => s.points.map((p) => p.date)))).sort(), [series]);
  const vals = series.flatMap((s) => s.points.map((p) => p.value).filter((v): v is number => v !== null));
  if (!dates.length || !vals.length) return <div className="caption">No values to plot.</div>;
  const lo = Math.min(...vals), hi = Math.max(...vals);
  const pad = (hi - lo) * 0.12 || 0.05;
  const t = dates.map((d) => Date.parse(d));
  const x = scale(Math.min(...t), Math.max(...t), m.l, width - m.r);
  const y = scale(lo - pad, hi + pad, height - m.b, m.t);
  const ticks = niceTicks(lo - pad, hi + pad, 4);
  const hx = hover !== null ? x(t[hover]) : null;
  // Direct end labels: keep at least 13 px between them so close series (e.g. NDBI and MNDWI) stay readable.
  const endLabelY: Record<string, number> = {};
  const ends = series
    .map((s) => { const p = s.points.filter((q) => q.value !== null).sort((a, b) => a.date.localeCompare(b.date)).pop(); return p ? { key: s.key, y: y(p.value as number) } : null; })
    .filter((e): e is { key: string; y: number } => e !== null)
    .sort((a, b) => a.y - b.y);
  ends.forEach((e, i) => { endLabelY[e.key] = i === 0 ? e.y : Math.max(e.y, endLabelY[ends[i - 1].key] + 13); });
  return (
    <div>
      <div className="mb-1 flex items-center justify-between">
        <div className="flex flex-wrap gap-3 text-[12.5px]">
          {series.map((s) => (
            <span key={s.key} className="inline-flex items-center gap-1.5">
              <span aria-hidden className="inline-block h-0.5 w-4" style={{ background: INDEX_COLORS[s.key] || "var(--color-ink)" }} />
              {s.label}
            </span>
          ))}
        </div>
        <button className="text-[12px] text-accent" onClick={() => setTable((v) => !v)}>
          {table ? "Show chart" : "Show as table"}
        </button>
      </div>
      {table ? (
        <table className="data">
          <thead>
            <tr>
              <th>Date</th>
              {series.map((s) => (
                <th key={s.key} className="text-right">{s.label}</th>
              ))}
            </tr>
          </thead>
          <tbody>
            {dates.map((d) => (
              <tr key={d}>
                <td>{fmtDate(d)}</td>
                {series.map((s) => (
                  <td key={s.key} className="num text-right">{fmt(s.points.find((p) => p.date === d)?.value ?? null, 3)}</td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      ) : (
        <svg viewBox={`0 0 ${width} ${height}`} className="w-full" role="img" aria-label={`${yLabel} over time`}
          onMouseLeave={() => setHover(null)}
          onMouseMove={(e) => {
            const r = (e.currentTarget as SVGSVGElement).getBoundingClientRect();
            const px = ((e.clientX - r.left) / r.width) * width;
            let best = 0;
            t.forEach((tv, i) => Math.abs(x(tv) - px) < Math.abs(x(t[best]) - px) && (best = i));
            setHover(best);
          }}>
          {ticks.map((v) => (
            <g key={v}>
              <line x1={m.l} x2={width - m.r} y1={y(v)} y2={y(v)} stroke="var(--color-line)" />
              <text x={m.l - 6} y={y(v) + 4} textAnchor="end" fontSize="11" fill="var(--color-muted)">{v.toFixed(2)}</text>
            </g>
          ))}
          <text x={12} y={m.t + (height - m.t - m.b) / 2} fontSize="11" fill="var(--color-muted)" transform={`rotate(-90 12 ${m.t + (height - m.t - m.b) / 2})`} textAnchor="middle">{yLabel}</text>
          {dates.map((d, i) => (i === 0 || i === dates.length - 1 || dates.length <= 6 ? (
            <text key={d} x={x(t[i])} y={height - 8} fontSize="11" fill="var(--color-muted)" textAnchor={i === 0 ? "start" : i === dates.length - 1 ? "end" : "middle"}>{fmtDate(d)}</text>
          ) : null))}
          {series.map((s) => {
            const pts = s.points.filter((p) => p.value !== null).sort((a, b) => a.date.localeCompare(b.date));
            const labelY = endLabelY[s.key];
            const c = INDEX_COLORS[s.key] || "var(--color-ink)";
            const last = pts[pts.length - 1];
            return (
              <g key={s.key}>
                <polyline fill="none" stroke={c} strokeWidth={2} points={pts.map((p) => `${x(Date.parse(p.date))},${y(p.value as number)}`).join(" ")} />
                {pts.map((p) => <circle key={p.date} cx={x(Date.parse(p.date))} cy={y(p.value as number)} r={4} fill={c} stroke="var(--color-paper)" strokeWidth={2} />)}
                {last && <text x={x(Date.parse(last.date)) + 8} y={(labelY ?? y(last.value as number)) + 4} fontSize="11" fill="var(--color-ink-2)">{labels?.[s.key] || s.label}</text>}
              </g>
            );
          })}
          {hx !== null && hover !== null && (
            <g pointerEvents="none">
              <line x1={hx} x2={hx} y1={m.t} y2={height - m.b} stroke="var(--color-line-strong)" />
              <foreignObject x={Math.min(hx + 8, width - 190)} y={m.t} width={180} height={20 + 18 * series.length}>
                <div className="rounded-[3px] border border-line-strong bg-paper px-2 py-1 text-[11.5px] shadow-sm">
                  <div className="font-semibold">{fmtDate(dates[hover])}</div>
                  {series.map((s) => (
                    <div key={s.key} className="flex justify-between gap-2">
                      <span>{s.label}</span>
                      <span className="num">{fmt(s.points.find((p) => p.date === dates[hover])?.value ?? null, 3)}</span>
                    </div>
                  ))}
                </div>
              </foreignObject>
            </g>
          )}
        </svg>
      )}
    </div>
  );
}

/** Distribution of Δ across comparable pixels; bars coloured by class (threshold lines marked). */
export function DeltaHistogram({ bins, threshold, palette, indexLabel }: { bins: { delta_from: number; delta_to: number; area_ha: number }[]; threshold: number; palette: Record<string, string>; indexLabel: string }) {
  const [hover, setHover] = useState<number | null>(null);
  const used = bins.filter((b) => b.delta_to > -0.8 && b.delta_from < 0.8);
  const width = 760, height = 200;
  const m = { l: 46, r: 12, t: 10, b: 30 };
  const maxA = Math.max(...used.map((b) => b.area_ha), 0.001);
  const x = scale(-0.8, 0.8, m.l, width - m.r);
  const y = scale(0, maxA, height - m.b, m.t);
  const colour = (b: { delta_from: number; delta_to: number }) =>
    b.delta_to <= -threshold + 1e-9 ? palette.decrease : b.delta_from >= threshold - 1e-9 ? palette.increase : "var(--color-line-strong)";
  return (
    <svg viewBox={`0 0 ${width} ${height}`} className="w-full" role="img" aria-label={`Histogram of ${indexLabel} change`} onMouseLeave={() => setHover(null)}>
      {niceTicks(0, maxA, 3).map((v) => (
        <g key={v}>
          <line x1={m.l} x2={width - m.r} y1={y(v)} y2={y(v)} stroke="var(--color-line)" />
          <text x={m.l - 6} y={y(v) + 4} fontSize="11" textAnchor="end" fill="var(--color-muted)">{fmt(v, 0)}</text>
        </g>
      ))}
      {used.map((b, i) => {
        const x0 = x(b.delta_from) + 1, x1 = x(b.delta_to) - 1;
        return (
          <rect key={i} x={x0} y={y(b.area_ha)} width={Math.max(1, x1 - x0)} height={height - m.b - y(b.area_ha)} fill={colour(b)} onMouseEnter={() => setHover(i)} />
        );
      })}
      {[-threshold, threshold].map((v) => (
        <line key={v} x1={x(v)} x2={x(v)} y1={m.t} y2={height - m.b} stroke="var(--color-ink)" strokeDasharray="3 3" />
      ))}
      {[-0.8, -0.4, 0, 0.4, 0.8].map((v) => (
        <text key={v} x={x(v)} y={height - 12} fontSize="11" textAnchor="middle" fill="var(--color-muted)">{v > 0 ? "+" : ""}{v}</text>
      ))}
      <text x={m.l} y={height - 1} fontSize="11" fill="var(--color-muted)">Δ{indexLabel} (later − earlier) · y: area in hectares · dashed: ±threshold</text>
      {hover !== null && (
        <text x={width - m.r} y={m.t + 10} fontSize="11.5" textAnchor="end" fill="var(--color-ink)">
          Δ {used[hover].delta_from.toFixed(2)} to {used[hover].delta_to.toFixed(2)}: {fmt(used[hover].area_ha, 1)} ha
        </text>
      )}
    </svg>
  );
}

/** Decrease vs increase area per period between consecutive images (grouped bars, one axis). */
export function PeriodBars({ periods, palette }: { periods: { from: string; to: string; decrease_ha?: number; increase_ha?: number; error?: string }[]; palette: Record<string, string> }) {
  const ok = periods.filter((p) => !p.error);
  if (!ok.length) return <div className="caption">No comparable periods.</div>;
  const width = 760, height = 200, m = { l: 46, r: 10, t: 10, b: 34 };
  const maxA = Math.max(...ok.flatMap((p) => [p.decrease_ha || 0, p.increase_ha || 0]), 0.001);
  const bw = (width - m.l - m.r) / ok.length;
  const y = scale(0, maxA, height - m.b, m.t);
  return (
    <div>
      <div className="mb-1 flex gap-4 text-[12.5px]">
        <span className="inline-flex items-center gap-1.5"><span className="inline-block h-3 w-3 rounded-[2px]" style={{ background: palette.decrease }} />Decrease</span>
        <span className="inline-flex items-center gap-1.5"><span className="inline-block h-3 w-3 rounded-[2px]" style={{ background: palette.increase }} />Increase</span>
      </div>
      <svg viewBox={`0 0 ${width} ${height}`} className="w-full" role="img" aria-label="Changed area per period">
        {niceTicks(0, maxA, 3).map((v) => (
          <g key={v}>
            <line x1={m.l} x2={width - m.r} y1={y(v)} y2={y(v)} stroke="var(--color-line)" />
            <text x={m.l - 6} y={y(v) + 4} fontSize="11" textAnchor="end" fill="var(--color-muted)">{fmt(v, 0)}</text>
          </g>
        ))}
        {ok.map((p, i) => {
          const cx = m.l + bw * i + bw / 2;
          const w = Math.min(28, bw / 3);
          return (
            <g key={i}>
              <rect x={cx - w - 1} y={y(p.decrease_ha || 0)} width={w} height={height - m.b - y(p.decrease_ha || 0)} fill={palette.decrease}><title>{`${p.from} → ${p.to}: decrease ${fmt(p.decrease_ha, 1)} ha`}</title></rect>
              <rect x={cx + 1} y={y(p.increase_ha || 0)} width={w} height={height - m.b - y(p.increase_ha || 0)} fill={palette.increase}><title>{`${p.from} → ${p.to}: increase ${fmt(p.increase_ha, 1)} ha`}</title></rect>
              <text x={cx} y={height - 18} fontSize="10.5" textAnchor="middle" fill="var(--color-muted)">{fmtDate(p.from)}</text>
              <text x={cx} y={height - 5} fontSize="10.5" textAnchor="middle" fill="var(--color-muted)">→ {fmtDate(p.to)}</text>
            </g>
          );
        })}
      </svg>
    </div>
  );
}

/** One row per catalogue observation on a time axis: processed, excluded, not selected; plus empty quarters. */
export function ObservationStrip({ rows, start, end }: { rows: { date: string; status: string; cloud_cover_pct?: number | null; note?: string | null }[]; start: string; end: string }) {
  const width = 760, height = 92, m = { l: 92, r: 12 };
  const x = scale(Date.parse(start), Date.parse(end), m.l, width - m.r);
  const lanes: { key: string; label: string; color: string }[] = [
    { key: "processed", label: "Analysed", color: "var(--color-accent)" },
    { key: "excluded", label: "Excluded", color: "var(--color-warn)" },
    { key: "not selected", label: "Not selected", color: "var(--color-line-strong)" },
    { key: "no observation in quarter", label: "Empty quarter", color: "var(--color-bad)" },
  ];
  const years: number[] = [];
  for (let yv = new Date(start).getUTCFullYear(); yv <= new Date(end).getUTCFullYear(); yv++) years.push(yv);
  return (
    <svg viewBox={`0 0 ${width} ${height}`} className="w-full" role="img" aria-label="Observation timeline">
      {years.map((yv) => {
        const xv = x(Date.UTC(yv, 0, 1));
        return xv >= m.l ? (
          <g key={yv}>
            <line x1={xv} x2={xv} y1={4} y2={height - 14} stroke="var(--color-line)" />
            <text x={xv + 2} y={height - 2} fontSize="10.5" fill="var(--color-muted)">{yv}</text>
          </g>
        ) : null;
      })}
      {lanes.map((l, li) => (
        <g key={l.key}>
          <text x={0} y={14 + li * 18} fontSize="11" fill="var(--color-ink-2)">{l.label}</text>
          {rows.filter((r) => r.status === l.key).map((r, i) =>
            l.key === "no observation in quarter" ? (
              <rect key={i} x={x(Date.parse(r.date)) - 10} y={5 + li * 18} width={20} height={12} fill={l.color} opacity={0.18}><title>{r.note}</title></rect>
            ) : (
              <rect key={i} x={x(Date.parse(r.date)) - 1.5} y={5 + li * 18} width={3} height={12} fill={l.color}>
                <title>{`${r.date}${r.cloud_cover_pct != null ? ` · scene cloud ${r.cloud_cover_pct.toFixed(1)} %` : ""}${r.note ? ` · ${r.note}` : ""}`}</title>
              </rect>
            ),
          )}
        </g>
      ))}
    </svg>
  );
}
