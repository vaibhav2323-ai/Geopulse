"use client";
import { Filters, YearCount, yearKinds } from "@/lib/explore";
import { fmtInt } from "@/lib/format";

/** Changes per year in the current view, divided by kind in the colours of the layers. Click a year, then another one to choose a range. */
export default function YearBar({ years, filters, onChange }: { years: YearCount[]; filters: Filters; onChange: (f: Filters) => void }) {
  const last = new Date().getUTCFullYear();
  const all = Array.from({ length: last - 2017 + 1 }, (_, i) => 2017 + i);
  const count = (y: number) => years.find((x) => x.year === y)?.events || 0;
  const kinds = (y: number) => yearKinds(years.find((x) => x.year === y));
  const words = (y: number) => [`${y}: ${fmtInt(count(y))} changes`, ...kinds(y).map((k) => `${k.label.toLowerCase()} ${fmtInt(k.n)}`)].join(", ");
  const top = Math.max(1, ...all.map(count));
  const { from, to } = filters;
  const on = (y: number) => (!from || y >= from) && (!to || y <= to);
  const pick = (y: number) => {
    if (!from || from !== to) onChange({ ...filters, from: y, to: y });
    else if (from === y) onChange({ ...filters, from: null, to: null });
    else onChange({ ...filters, from: Math.min(from, y), to: Math.max(from, y) });
  };
  return (
    <div className="flex items-end gap-2 overflow-x-auto px-3 pb-1 pt-2" role="group" aria-label="Changes per year in this view">
      <button onClick={() => onChange({ ...filters, from: null, to: null })} aria-pressed={!from} className={`mb-0.5 whitespace-nowrap rounded-[3px] px-2 py-1 text-[12.5px] ${!from ? "bg-accent-wash font-semibold text-accent-strong" : "text-accent hover:bg-wash"}`}>All years</button>
      <div className="@container flex min-w-0 flex-1 items-end">
        {all.map((y) => (
          <button key={y} onClick={() => pick(y)} aria-pressed={!!from && on(y)} aria-label={words(y)} title={words(y)} className="group flex min-w-[24px] max-w-[110px] flex-1 flex-col items-center">
            <span className="flex h-9 w-full items-end px-1"><span className={`flex w-full flex-col gap-px overflow-hidden rounded-t-[2px] ${count(y) ? "" : "bg-line-strong"} ${on(y) ? "" : "opacity-30"} group-hover:opacity-75`} style={{ height: count(y) ? `${Math.max(8, (100 * count(y)) / top)}%` : "1px" }}>{kinds(y).map((k) => <span key={k.key} style={{ background: k.color, flex: k.n }} />)}</span></span>
            <span className={`num mt-0.5 text-[12px] ${from && on(y) ? "font-semibold text-ink" : "text-muted"}`}><span className="@min-[560px]:hidden">{String(y).slice(2)}</span><span className="hidden @min-[560px]:inline">{y}</span></span>
          </button>
        ))}
      </div>
    </div>
  );
}
