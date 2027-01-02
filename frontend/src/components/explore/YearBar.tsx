"use client";
import { useEffect, useRef, useState } from "react";
import Icon from "@/components/Icon";
import { Filters, YearCount, yearKinds } from "@/lib/explore";
import { fmtInt } from "@/lib/format";

const FIRST = 2017;
/** Changes per year in the current view, divided by kind in the colours of the map. Click a year, drag over several, or step with the arrows. */
export default function YearBar({ years, filters, onChange }: { years: YearCount[]; filters: Filters; onChange: (f: Filters) => void }) {
  const last = new Date().getUTCFullYear();
  const all = Array.from({ length: last - FIRST + 1 }, (_, i) => FIRST + i);
  const of = (y: number) => years.find((x) => x.year === y);
  const count = (y: number) => of(y)?.events || 0;
  const words = (y: number) => [`${y}: ${fmtInt(count(y))} changes`, ...yearKinds(of(y)).map((k) => `${k.label.toLowerCase()} ${fmtInt(k.n)}`)].join(", ");
  const top = Math.max(1, ...all.map(count));
  const { from, to } = filters;
  const [look, setLook] = useState<number | null>(null);
  const drag = useRef<{ from: number; moved: boolean } | null>(null);
  useEffect(() => { const up = () => { setTimeout(() => { drag.current = null; }); }; window.addEventListener("pointerup", up); return () => window.removeEventListener("pointerup", up); }, []);
  const set = (a: number | null, b: number | null) => onChange({ ...filters, from: a, to: b });
  const on = (y: number) => (!from || y >= from) && (!to || y <= to);
  const pick = (y: number) => {
    if (drag.current?.moved) return;
    if (!from || from !== to) set(y, y);
    else if (from === y) set(null, null);
    else set(Math.min(from, y), Math.max(from, y));
  };
  const enter = (y: number) => { setLook(y); const d = drag.current; if (d && y !== d.from) { d.moved = true; set(Math.min(d.from, y), Math.max(d.from, y)); } };
  const step = (by: number) => { if (!from) { const some = all.filter(count); const y = by > 0 ? some[0] ?? FIRST : some[some.length - 1] ?? last; set(y, y); return; } const a = from + by, b = (to || from) + by; if (a >= FIRST && b <= last) set(a, b); };
  const span = !from ? "All years" : from === to || !to ? String(from) : `${from} to ${to}`;
  const seen = look ?? null, shown = seen ? of(seen) : null;
  const total = all.filter(on).reduce((s, y) => s + count(y), 0);
  const arrow = "flex h-7 w-7 items-center justify-center rounded-[7px] text-ink-2 hover:bg-wash hover:text-ink disabled:opacity-35";
  return (
    <div className="float pointer-events-auto flex w-full items-stretch gap-3 px-3.5 pb-2 pt-2.5" role="group" aria-label="Changes per year in this view" onMouseLeave={() => setLook(null)}>
      <div className="flex w-[148px] shrink-0 flex-col justify-between border-r border-line pr-3 max-sm:w-auto">
        <div aria-live="polite"><div className="num text-[16px] font-semibold leading-5">{seen || span}</div>
          <div className="caption num max-sm:hidden">{seen ? `${fmtInt(count(seen))} changes` : from ? `${fmtInt(total)} sightings` : "when it was seen"}</div></div>
        {seen && shown ? <div title="One change can count as more than one kind, so the parts can add up to more than the whole." className="num flex flex-wrap gap-x-2.5 text-[12.5px] text-ink-2 max-sm:hidden">{yearKinds(shown).map((k) => <span key={k.key} className="inline-flex items-center gap-1" title={k.label}><span aria-hidden className="h-2 w-2 rounded-[2px]" style={{ background: k.color }} />{fmtInt(k.n)}</span>)}</div>
          : <div className="-ml-1 flex items-center"><button className={arrow} aria-label="Earlier year" disabled={!!from && from <= FIRST} onClick={() => step(-1)}><Icon name="left" size={16} /></button><button className={arrow} aria-label="Later year" disabled={!!to && to >= last} onClick={() => step(1)}><Icon name="right" size={16} /></button>
            <button onClick={() => set(null, null)} aria-pressed={!from} className={`ml-1 whitespace-nowrap rounded-[7px] bg-accent-wash px-2 py-0.5 text-[13px] font-medium text-accent-strong hover:bg-[#d9e9ee] ${!from ? "invisible" : ""}`}>All years</button></div>}
      </div>
      <div className="flex min-w-0 flex-1 select-none items-stretch">
        {all.map((y) => { const n = count(y), sel = !!from && on(y); return (
          <button key={y} onClick={() => pick(y)} onPointerDown={() => { drag.current = { from: y, moved: false }; }} onPointerEnter={() => enter(y)} onFocus={() => setLook(y)} onBlur={() => setLook(null)} aria-pressed={sel} aria-label={words(y)}
            className={`group relative flex min-w-[26px] flex-1 flex-col items-center justify-end border-b-2 pb-1 pt-0.5 ${sel ? "border-accent bg-accent-wash/80" : "border-transparent hover:bg-wash"} ${sel && y === from ? "rounded-tl-[6px]" : ""} ${sel && y === (to || from) ? "rounded-tr-[6px]" : ""}`}>
            <span className={`num text-[12px] leading-4 ${n ? (on(y) ? "text-ink-2" : "text-muted") : "text-transparent"} ${n === top ? "font-semibold" : ""}`}>{fmtInt(n)}</span>
            <span className="flex h-[38px] w-full max-w-[46px] items-end border-b border-line-strong px-[5px]">
              <span className={`flex w-full flex-col gap-px overflow-hidden rounded-t-[3px] transition-[height,opacity] duration-200 ${on(y) ? "" : "opacity-30"}`} style={{ height: n ? `${Math.max(7, (100 * n) / top)}%` : 0 }}>{yearKinds(of(y)).map((k) => <span key={k.key} style={{ background: k.color, flex: k.n }} />)}</span>
            </span>
            <span className={`num mt-0.5 text-[13px] leading-[18px] ${sel ? "font-semibold text-accent-strong" : n ? "font-medium text-ink-2" : "text-muted"}`}><span className="sm:hidden">{String(y).slice(2)}</span><span className="hidden sm:inline">{y}</span></span>
          </button>); })}
      </div>
    </div>
  );
}
