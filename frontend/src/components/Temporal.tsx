"use client";
// Changes over the years with axes and units, the kinds in a table, and the evidence. Everything that is drawn can also be read as numbers.
import Link from "@/components/Link";
import { useState } from "react";
import { familyColor, Family, FAMILIES, familyOf, YearCount } from "@/lib/explore";
import { fmt, fmtInt } from "@/lib/format";
import { KindSign, toolClass } from "./workspace";

const span = (years: YearCount[]) => (years.length ? Array.from({ length: years[years.length - 1].year - years[0].year + 1 }, (_, i) => years[0].year + i) : []);      // a year without a change stays visible as a gap
const nice = (v: number) => { const p = 10 ** Math.floor(Math.log10(Math.max(v, 1))), x = v / p; return (x <= 1 ? 1 : x <= 2 ? 2 : x <= 2.5 ? 2.5 : x <= 4 ? 4 : x <= 5 ? 5 : x <= 8 ? 8 : 10) * p; };
type By = "events" | "area_ha";

/** Stacked columns per year. Press a year to look at it alone. */
export function TemporalChart({ years, picked, onPick, height = 190 }: { years: YearCount[]; picked: number | null; onPick: (y: number) => void; height?: number }) {
  const [by, setBy] = useState<By>("events");
  const [table, setTable] = useState(false);
  const [on, setOn] = useState<number | null>(null);
  const rows = span(years).map((year) => { const y = years.find((v) => v.year === year); const kinds = FAMILIES.map((f) => ({ ...f, n: Object.entries(y?.by_category || {}).reduce((s, [c, v]) => s + (familyOf(c) === f.key ? v[by] : 0), 0) })).filter((k) => k.n > 0); return { year, kinds, n: kinds.reduce((s, k) => s + k.n, 0) }; });
  if (!rows.length) return <p className="text-ink-2">Nothing matches this choice.</p>;
  const top = nice(Math.max(...rows.map((r) => r.n))), shown = FAMILIES.filter((f) => rows.some((r) => r.kinds.some((k) => k.key === f.key)));
  const h = rows.find((r) => r.year === on);
  return (
    <div>
      <div className="mb-3 flex flex-wrap items-center gap-x-4 gap-y-1 text-[13px]">
        <div role="radiogroup" aria-label="Measure" className="flex gap-0.5">{([["events", "Changes"], ["area_ha", "Area"]] as const).map(([k, l]) => <button key={k} role="radio" aria-checked={by === k} onClick={() => setBy(k)} className={`${toolClass(by === k)} !h-7`}>{l}</button>)}</div>
        <ul className="flex flex-wrap gap-x-4">{shown.map((f) => <li key={f.key} className="inline-flex items-center gap-1.5 text-ink-2"><KindSign family={f.key} />{f.label}</li>)}</ul>
        <button className="ml-auto text-accent" onClick={() => setTable(!table)}>{table ? "Show chart" : "Show as table"}</button>
      </div>
      {table ? <div className="overflow-x-auto"><table className="data"><thead><tr><th>Year</th>{shown.map((f) => <th key={f.key} className="!text-right">{f.label}</th>)}<th className="!text-right">{by === "events" ? "Changes" : "Area, ha"}</th></tr></thead><tbody>{rows.map((r) => <tr key={r.year}><td>{r.year}</td>{shown.map((f) => <td key={f.key} className="num text-right">{fmtInt(r.kinds.find((k) => k.key === f.key)?.n || 0)}</td>)}<td className="num text-right font-semibold">{fmtInt(r.n)}</td></tr>)}</tbody></table></div>
        : <figure>
          <figcaption className="text-[13px] text-muted">{by === "events" ? "Changes seen per year, number" : "Ground affected per year, hectares"}</figcaption>
          <div className="relative mt-3 pl-11" onMouseLeave={() => setOn(null)}>
            {[0, 0.25, 0.5, 0.75, 1].map((t) => <div key={t} aria-hidden className="absolute left-0 right-0 flex h-0 items-center" style={{ top: height * (1 - t) }}><span className="num w-11 pr-2 text-right text-[12.5px] text-muted">{fmtInt(top * t)}</span><span className={`h-px flex-1 ${t ? "bg-line" : "bg-muted"}`} /></div>)}
            <ol className="relative flex" aria-label={by === "events" ? "Changes per year" : "Hectares per year"}>{rows.map((r) => <li key={r.year} className="min-w-0 flex-1"><button type="button" disabled={!r.n} aria-pressed={picked === r.year} onClick={() => onPick(r.year)} onMouseEnter={() => setOn(r.year)} onFocus={() => setOn(r.year)} onBlur={() => setOn(null)} aria-label={`${r.year}: ${fmtInt(r.n)} ${by === "events" ? "changes" : "ha"}. ${r.kinds.map((k) => `${k.label} ${fmtInt(k.n)}`).join(", ")}`} className={`block w-full ${on === r.year ? "bg-rail-2/60" : ""}`}>
              <span className={`mx-auto flex w-full max-w-8 flex-col-reverse gap-[2px] ${picked && picked !== r.year ? "opacity-35" : ""}`} style={{ height }}>{r.kinds.map((k, i) => <span key={k.key} className={`w-full shrink-0 ${i === r.kinds.length - 1 ? "rounded-t-[2px]" : ""}`} style={{ height: Math.max(1, (height * k.n) / top - (i ? 2 : 0)), background: k.color }} />)}</span>
              <span className={`num mt-1.5 block text-[12.5px] ${picked === r.year ? "font-semibold text-ink" : "text-ink-2"}`}>{r.year}</span></button></li>)}</ol>
            {h && h.n > 0 && <div className="pop pointer-events-none absolute top-0 z-10 w-44 px-3 py-2 text-[13px]" style={rows.indexOf(h) < rows.length / 2 ? { left: `calc(44px + (100% - 44px) * ${(rows.indexOf(h) + 1) / rows.length})` } : { right: `calc((100% - 44px) * ${(rows.length - rows.indexOf(h)) / rows.length})` }}><div className="flex justify-between font-semibold"><span>{h.year}</span><span className="num">{fmtInt(h.n)}{by === "area_ha" && " ha"}</span></div>{[...h.kinds].reverse().map((k) => <div key={k.key} className="flex items-center justify-between gap-2 text-ink-2"><span className="inline-flex items-center gap-1.5"><KindSign family={k.key} size={9} />{k.label}</span><span className="num">{fmtInt(k.n)}</span></div>)}</div>}
          </div>
        </figure>}
      <p className="caption mt-3">A change that went on counts in every year it was seen.{picked ? ` Showing ${picked} in all panes.` : " Press a year to look at it alone."}</p>
    </div>
  );
}

type Cat = { category: string; family: Family; name: string; events: number; area_ha: number };
/** The kinds of change as a table with the course of each. */
export function KindTable({ kinds, years, href }: { kinds: Cat[]; years: YearCount[]; href: (category: string) => string }) {
  const all = span(years);
  const n = (y: number, c: string) => years.find((v) => v.year === y)?.by_category[c]?.events || 0;
  if (!kinds.length) return <p className="p-4 text-ink-2">Nothing matches this choice.</p>;
  return (
    <div className="overflow-x-auto"><table className="data queue"><thead><tr><th>Kind</th><th>{all.length ? `${all[0]} to ${all[all.length - 1]}` : "Course"}</th><th className="!text-right">Changes</th><th className="!text-right">Area, ha</th><th className="!text-right">Mean, ha</th></tr></thead>
      <tbody>{kinds.map((k) => { const top = Math.max(1, ...all.map((y) => n(y, k.category))); return <tr key={k.category}><td><Link href={href(k.category)} className="inline-flex items-center gap-2 font-medium text-ink no-underline hover:text-accent"><KindSign family={k.family} />{k.name}</Link></td>
        <td title={all.map((y) => `${y}: ${n(y, k.category)}`).join(", ")}><svg role="img" aria-label={`${k.name} per year: ${all.map((y) => `${y} ${n(y, k.category)}`).join(", ")}`} width={all.length * 9} height="18" className="block">{all.map((y, i) => { const v = n(y, k.category), t = v ? Math.max(1.5, (17 * v) / top) : 0; return <rect key={y} x={i * 9} y={18 - t} width="7" height={t} fill={familyColor(k.family)} />; })}</svg></td>
        <td className="num text-right font-medium">{fmtInt(k.events)}</td><td className="num text-right">{fmtInt(k.area_ha)}</td><td className="num text-right">{fmt(k.area_ha / Math.max(1, k.events), 2)}</td></tr>; })}</tbody></table></div>
  );
}

/** What the evidence says, as shares of all places. Named in words, so it does not depend on the shade. */
export function Evidence({ counts }: { counts: { places: number; sure: number; possible: number; passing: number } }) {
  if (!counts.places) return <p className="text-ink-2">No place is stored for this choice.</p>;
  const rows = [{ n: counts.sure, name: "More than one sign", text: "two methods agree, or seen again in another period", look: "bg-ink" }, { n: counts.possible, name: "One sign only", text: "possible, needs a look at the pictures", look: "bg-muted" }, { n: counts.passing, name: "Probably not lasting", text: "season, went back again, or a river bed. Not counted as a finding", look: "bg-line-strong" }];
  return (
    <div>
      <p className="text-[13px] text-muted">Places by evidence, {fmtInt(counts.places)} in all</p>
      <div aria-hidden className="mt-2.5 flex h-4 gap-[2px]">{rows.filter((r) => r.n).map((r) => <span key={r.name} className={r.look} style={{ flex: r.n }} />)}</div>
      <div aria-hidden className="num mt-1 flex justify-between text-[12.5px] text-muted"><span>0 %</span><span>50 %</span><span>100 %</span></div>
      <ul className="mt-3">{rows.map((r) => <li key={r.name} className="grid grid-cols-[10px_minmax(0,1fr)_auto_3rem] gap-x-2.5 border-t border-line py-2 text-[13.5px]"><i className={`mt-[6px] size-2.5 ${r.look}`} /><span>{r.name}<span className="block text-[13px] text-muted">{r.text}</span></span><span className="num font-semibold">{fmtInt(r.n)}</span><span className="num text-right text-ink-2">{Math.round((100 * r.n) / counts.places)} %</span></li>)}</ul>
      <p className="caption mt-1">This counts signs. It is not a probability.</p>
    </div>
  );
}
