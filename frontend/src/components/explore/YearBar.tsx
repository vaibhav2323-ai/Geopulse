"use client";
import { ChevronLeft, ChevronRight } from "lucide-react";
import { toolClass } from "@/components/workspace";
import { Filters, YearCount, yearKinds } from "@/lib/explore";
import { fmtInt } from "@/lib/format";

const FIRST = 2017;
/** Changes per year in the current view, divided by kind in the colours of the layers. Click a year, then another one to choose a range. The arrows go one year back or forward. */
export default function YearBar({ years, filters, onChange }: { years: YearCount[]; filters: Filters; onChange: (f: Filters) => void }) {
  const last = new Date().getUTCFullYear();
  const all = Array.from({ length: last - FIRST + 1 }, (_, i) => FIRST + i);
  const count = (y: number) => years.find((x) => x.year === y)?.events || 0;
  const kinds = (y: number) => yearKinds(years.find((x) => x.year === y));
  const words = (y: number) => [`${y}: ${fmtInt(count(y))} changes`, ...kinds(y).map((k) => `${k.label.toLowerCase()} ${fmtInt(k.n)}`)].join(", ");
  const top = Math.max(1, ...all.map(count));
  const { from, to } = filters;
  const on = (y: number) => (!from || y >= from) && (!to || y <= to);
  const set = (a: number | null, b: number | null) => onChange({ ...filters, from: a, to: b });
  const pick = (y: number) => {
    if (!from || from !== to) set(y, y);
    else if (from === y) set(null, null);
    else set(Math.min(from, y), Math.max(from, y));
  };
  // one year back or forward. Without a choice the arrows begin at the newest or the oldest year with changes.
  const full = all.filter(count), step = (d: 1 | -1) => { const y = from && to ? (d > 0 ? to : from) + d : d > 0 ? full[0] : full[full.length - 1]; if (y && y >= FIRST && y <= last) set(y, y); };
  const arrow = "inline-flex size-8 items-center justify-center rounded-md text-ink-2 hover:bg-rail-2 hover:text-ink disabled:opacity-35";
  return (
    <div className="flex items-stretch gap-4 overflow-x-auto px-4 pb-2 pt-3" role="group" aria-label="Changes per year in this view">
      <div className="flex shrink-0 flex-col justify-between gap-1 pb-0.5">
        <div><div className="text-note text-muted">Changes per year</div><div className="num text-body font-semibold" aria-live="polite">{!from ? `${FIRST} to ${last}` : from === to ? from : `${from} to ${to}`}</div></div>
        <div className="flex items-center gap-0.5"><button className={arrow} aria-label="One year back" title="One year back" disabled={from === FIRST} onClick={() => step(-1)}><ChevronLeft aria-hidden className="size-5" /></button><button className={arrow} aria-label="One year forward" title="One year forward" disabled={to === last} onClick={() => step(1)}><ChevronRight aria-hidden className="size-5" /></button><button onClick={() => set(null, null)} aria-pressed={!from} className={`${toolClass(!from)} ml-1 !h-8`}>All years</button></div>
      </div>
      <div className="@container flex min-w-0 flex-1 items-end border-l border-line pl-3">
        {all.map((y) => (
          <button key={y} onClick={() => pick(y)} aria-pressed={!!from && on(y)} aria-label={words(y)} title={words(y)} className={`group flex min-w-[24px] max-w-[130px] flex-1 flex-col items-center rounded-md ${from && on(y) ? "bg-accent-wash" : "hover:bg-rail-2"}`}>
            <span className="num h-5 text-note text-muted"><span className="hidden @min-[480px]:inline">{count(y) ? fmtInt(count(y)) : ""}</span></span>
            <span className="flex h-11 w-full items-end px-[14%]"><span className={`flex w-full flex-col gap-px overflow-hidden rounded-t-[3px] ${count(y) ? "" : "bg-line-strong"} ${on(y) ? "" : "opacity-35"}`} style={{ height: count(y) ? `${Math.max(8, (100 * count(y)) / top)}%` : "1px" }}>{kinds(y).map((k) => <span key={k.key} style={{ background: k.color, flex: k.n }} />)}</span></span>
            <span className={`num mt-1 text-note ${from && on(y) ? "font-semibold text-ink" : "text-ink-2"}`}><span className="@min-[480px]:hidden">{String(y).slice(2)}</span><span className="hidden @min-[480px]:inline">{y}</span></span>
          </button>
        ))}
      </div>
    </div>
  );
}
