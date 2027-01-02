"use client";
// Changed patches per year, stacked by kind. Every value is also in the tooltip and in the table.
import { useState } from "react";
import { FAMILIES, YearCount, yearKinds } from "@/lib/explore";
import { fmtInt } from "@/lib/format";

const nice = (v: number) => { const p = 10 ** Math.floor(Math.log10(Math.max(v, 1))), x = v / p; return (x <= 1 ? 1 : x <= 2 ? 2 : x <= 4 ? 4 : x <= 5 ? 5 : x <= 8 ? 8 : 10) * p; };

export default function Columns({ years, onPick, picked }: { years: YearCount[]; onPick?: (year: number) => void; picked?: number | null }) {
  const [hover, setHover] = useState<number | null>(null);
  const [table, setTable] = useState(false);
  if (!years.length) return <p className="caption">No change is stored for this choice.</p>;
  const all = Array.from({ length: years[years.length - 1].year - years[0].year + 1 }, (_, i) => years[0].year + i);      // a year without a change stays visible as a gap
  const rows = all.map((year) => { const kinds = yearKinds(years.find((y) => y.year === year)); return { year, kinds, n: kinds.reduce((s, k) => s + k.n, 0) }; });
  const top = nice(Math.max(...rows.map((r) => r.n)));
  const H = 168, shown = FAMILIES.filter((f) => rows.some((r) => r.kinds.some((k) => k.key === f.key)));
  const h = hover === null ? null : rows[hover];
  return (
    <div>
      <div className="mb-3 flex flex-wrap items-center justify-between gap-x-4 gap-y-1 text-[13.5px] text-ink-2">
        <ul className="flex flex-wrap gap-x-4 gap-y-1">{shown.map((f) => <li key={f.key} className="inline-flex items-center gap-1.5"><span aria-hidden className="h-2.5 w-2.5 rounded-[2px]" style={{ background: f.color }} />{f.label}</li>)}</ul>
        <button className="text-[13px] text-accent" onClick={() => setTable(!table)}>{table ? "Show chart" : "Show as table"}</button>
      </div>
      {table ? <table className="data"><thead><tr><th>Year</th>{shown.map((f) => <th key={f.key} className="!text-right">{f.label}</th>)}<th className="!text-right">Together</th></tr></thead>
        <tbody>{rows.map((r) => <tr key={r.year}><td>{r.year}</td>{shown.map((f) => <td key={f.key} className="num text-right">{fmtInt(r.kinds.find((k) => k.key === f.key)?.n || 0)}</td>)}<td className="num text-right">{fmtInt(r.n)}</td></tr>)}</tbody></table>
        : <div className="relative pl-9" onMouseLeave={() => setHover(null)}>
          {[0, 0.5, 1].map((t) => <div key={t} aria-hidden className="absolute left-0 right-0 flex h-0 items-center" style={{ top: H * (1 - t) }}><span className="num w-9 pr-1.5 text-right text-[12.5px] text-muted">{fmtInt(top * t)}</span><span className={`h-px flex-1 ${t ? "bg-line" : "bg-line-strong"}`} /></div>)}
          <ol className="relative flex" aria-label="Changes per year">
            {rows.map((r, i) => <li key={r.year} className="min-w-0 flex-1">
              <button type="button" disabled={!onPick || !r.n} onClick={() => onPick?.(r.year)} aria-pressed={onPick ? picked === r.year : undefined} onMouseEnter={() => setHover(i)} onFocus={() => setHover(i)} onBlur={() => setHover(null)}
                aria-label={`${r.year}: ${r.n} changes. ${r.kinds.map((k) => `${k.label} ${k.n}`).join(", ")}`} className="block w-full text-center">
                <span className="flex flex-col-reverse items-center gap-[2px]" style={{ height: H }}>
                  {r.kinds.map((k, j) => <span key={k.key} className="w-full max-w-6 shrink-0" style={{ height: Math.max(2, (H * k.n) / top - (j ? 2 : 0)), background: k.color, opacity: picked && picked !== r.year ? 0.35 : 1, borderRadius: j === r.kinds.length - 1 ? "4px 4px 0 0" : 0 }} />)}
                </span>
                <span className={`num mt-1 block text-[13px] ${picked === r.year ? "font-semibold text-ink" : "text-muted"}`}>{r.year}</span>
              </button></li>)}
          </ol>
          {h && hover !== null && h.n > 0 && <div className="pointer-events-none absolute top-0 z-10 w-36 rounded-[6px] border border-line-strong bg-white px-2.5 py-1.5 text-[13px] shadow-open" style={hover < rows.length / 2 ? { left: `calc(36px + ${((hover + 1) / rows.length) * 100}% - ${(36 * (hover + 1)) / rows.length}px)` } : { right: `calc(${((rows.length - hover) / rows.length) * 100}% - ${(36 * (rows.length - hover)) / rows.length}px)` }}>
            <div className="font-semibold">{h.year}</div>{[...h.kinds].reverse().map((k) => <div key={k.key} className="flex items-center justify-between gap-2"><span className="inline-flex items-center gap-1.5"><span className="h-2 w-2 rounded-[2px]" style={{ background: k.color }} />{k.label}</span><span className="num">{fmtInt(k.n)}</span></div>)}
          </div>}
        </div>}
    </div>
  );
}
