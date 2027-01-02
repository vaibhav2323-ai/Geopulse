"use client";
// How the changes spread over the years: one line of columns for the whole area, and the same years for each kind beside each other.
import Link from "@/components/Link";
import { useState } from "react";
import { familyColor, Family, kindOf, YearCount, yearKinds } from "@/lib/explore";
import { fmtInt } from "@/lib/format";

const span = (years: YearCount[]) => (years.length ? Array.from({ length: years[years.length - 1].year - years[0].year + 1 }, (_, i) => years[0].year + i) : []);      // a year without a change stays visible as a gap

/** The years of the study as columns. A year can be pressed to look at it alone. */
export function Pulse({ years, picked, onPick, height = 64 }: { years: YearCount[]; picked: number | null; onPick: (y: number) => void; height?: number }) {
  const [on, setOn] = useState<number | null>(null);
  const rows = span(years).map((year) => { const kinds = yearKinds(years.find((y) => y.year === year)); return { year, kinds, n: kinds.reduce((s, k) => s + k.n, 0) }; });
  const top = Math.max(1, ...rows.map((r) => r.n));
  return (
    <ol className="flex gap-1.5" aria-label="Changes per year" onMouseLeave={() => setOn(null)}>
      {rows.map((r) => <li key={r.year} className="relative min-w-0 flex-1">
        <button type="button" disabled={!r.n} onClick={() => onPick(r.year)} onMouseEnter={() => setOn(r.year)} onFocus={() => setOn(r.year)} onBlur={() => setOn(null)} aria-pressed={picked === r.year}
          aria-label={`${r.year}: ${r.n} changes. ${r.kinds.map((k) => `${k.label} ${k.n}`).join(", ")}`} className={`block w-full ${picked && picked !== r.year ? "opacity-40" : ""}`}>
          <span className="mx-auto flex w-full max-w-11 flex-col-reverse gap-[2px]" style={{ height }}>{r.kinds.map((k, i) => <span key={k.key} className={`w-full shrink-0 ${i === r.kinds.length - 1 ? "rounded-t-[3px]" : ""}`} style={{ height: Math.max(2, ((height - 6) * k.n) / top), background: k.color }} />)}</span>
          <span className={`num mt-1.5 block border-t border-ink/30 pt-1 text-[13px] ${picked === r.year ? "font-semibold text-ink" : "text-ink-2"}`}>{r.year}</span>
        </button>
        {on === r.year && r.n > 0 && <div className="pop pointer-events-none absolute bottom-full left-1/2 z-10 mb-2 w-44 -translate-x-1/2 px-3 py-2 text-[13px]"><div className="flex justify-between font-semibold"><span>{r.year}</span><span className="num">{fmtInt(r.n)}</span></div>{[...r.kinds].reverse().map((k) => <div key={k.key} className="flex items-center justify-between gap-2 text-ink-2"><span className="inline-flex items-center gap-1.5"><i className="size-2 rounded-[2px]" style={{ background: k.color }} />{k.label}</span><span className="num">{fmtInt(k.n)}</span></div>)}</div>}
      </li>)}
    </ol>
  );
}

type Cat = { category: string; family: Family; name: string; events: number; area_ha: number };
/** One small chart per kind, all with the same scale, so that the kinds can be compared. A year lights up in all of them at once. */
export default function Trends({ years, kinds, href, picked, onPick }: { years: YearCount[]; kinds: Cat[]; href: (category: string) => string; picked: number | null; onPick: (y: number) => void }) {
  const [on, setOn] = useState<number | null>(null);
  const [table, setTable] = useState(false);
  const all = span(years), H = 92;
  const value = (y: number, c: string) => years.find((x) => x.year === y)?.by_category[c]?.events || 0;
  const top = Math.max(1, ...kinds.flatMap((k) => all.map((y) => value(y, k.category))));
  if (!kinds.length) return <p className="text-ink-2">Nothing matches this choice.</p>;
  return (
    <div>
      <div className="mb-5 flex flex-wrap items-baseline justify-between gap-x-6 gap-y-1"><p className="max-w-[65ch] text-[14px] text-ink-2">Changes seen per year, by kind. All charts share one scale, from 0 to {fmtInt(top)}. A change that went on counts in every year it was seen.</p><button className="text-[14px] text-accent" onClick={() => setTable(!table)}>{table ? "Show charts" : "Show as table"}</button></div>
      {table ? <div className="overflow-x-auto"><table className="data"><thead><tr><th>Kind</th>{all.map((y) => <th key={y} className="!text-right">{y}</th>)}<th className="!text-right">Changes</th><th className="!text-right">Area, ha</th></tr></thead><tbody>{kinds.map((k) => <tr key={k.category}><td>{k.name}</td>{all.map((y) => <td key={y} className="num text-right">{fmtInt(value(y, k.category))}</td>)}<td className="num text-right font-semibold">{fmtInt(k.events)}</td><td className="num text-right">{fmtInt(k.area_ha)}</td></tr>)}</tbody></table></div>
        : <ul className="grid grid-cols-1 gap-x-10 gap-y-8 sm:grid-cols-2 xl:grid-cols-3" onMouseLeave={() => setOn(null)}>{kinds.map((k) => <li key={k.category}>
          <div className="flex items-baseline justify-between gap-3"><Link href={href(k.category)} className="text-[16px] font-semibold text-ink no-underline hover:text-accent">{k.name || kindOf(k.category)}</Link><span className="num text-[14px] text-ink-2">{fmtInt(k.events)}<span className="text-muted">, {fmtInt(k.area_ha)} ha</span></span></div>
          <ol className="mt-3 flex gap-1" aria-label={`${k.name} per year`}>{all.map((y) => { const n = value(y, k.category), lit = on === y || picked === y; return <li key={y} className="min-w-0 flex-1"><button type="button" onClick={() => onPick(y)} onMouseEnter={() => setOn(y)} onFocus={() => setOn(y)} onBlur={() => setOn(null)} aria-label={`${y}: ${n} changes, ${k.name}`} aria-pressed={picked === y} className="block w-full">
            <span className="flex flex-col justify-end" style={{ height: H }}><span className={`num mb-1 text-center text-[13px] ${lit ? "text-ink" : "text-transparent"}`}>{fmtInt(n)}</span><span className="mx-auto w-full max-w-7 rounded-t-[3px]" style={{ height: n ? Math.max(2, ((H - 24) * n) / top) : 0, background: familyColor(k.family), opacity: on || picked ? (lit ? 1 : 0.4) : 1 }} /></span>
            <span className={`num block border-t border-line-strong pt-1 text-center text-[13px] ${lit ? "text-ink" : "text-muted"}`}>{`’${String(y).slice(2)}`}</span></button></li>; })}</ol>
        </li>)}</ul>}
    </div>
  );
}

/** What the evidence says, as shares of all places. Named in words, so it does not depend on the shade. */
export function Evidence({ counts }: { counts: { places: number; sure: number; possible: number; passing: number } }) {
  const rows = [{ n: counts.sure, name: "More than one sign", text: "Two methods agree, or it was seen again in another period.", look: "bg-ink" }, { n: counts.possible, name: "One sign only", text: "Possible. It needs a look at the pictures.", look: "bg-muted" }, { n: counts.passing, name: "Probably no lasting change", text: "Season of the fields, went back again, or a river bed. Not counted as findings.", look: "bg-line-strong" }];
  if (!counts.places) return null;
  return (
    <div>
      <div aria-hidden className="flex h-3 gap-[2px]">{rows.filter((r) => r.n).map((r) => <span key={r.name} className={`first:rounded-l-[3px] last:rounded-r-[3px] ${r.look}`} style={{ flex: r.n }} />)}</div>
      <ul className="mt-4 space-y-3">{rows.map((r) => <li key={r.name} className="grid grid-cols-[12px_minmax(0,1fr)_auto] gap-x-2.5"><i className={`mt-[7px] size-2.5 rounded-[2px] ${r.look}`} /><span><span className="font-medium">{r.name}</span><span className="block text-[14px] text-ink-2">{r.text}</span></span><span className="num font-semibold">{fmtInt(r.n)}<span className="ml-2 inline-block w-10 text-right font-normal text-muted">{Math.round((100 * r.n) / counts.places)} %</span></span></li>)}</ul>
    </div>
  );
}
