"use client";
// The places that deserve a look as a table, and the sheet of the one that is selected: what was observed, what was calculated, what the model says and what is only supposed.
import Link from "@/components/Link";
import { ArrowDown, ArrowRight, ArrowUpDown, CircleHelp, Cpu, Lightbulb, Ruler, Satellite, UserCheck, type LucideIcon } from "lucide-react";
import { useState } from "react";
import { LinkButton } from "@/components/ui";
import { familyColor } from "@/lib/explore";
import { fmt, fmtDate } from "@/lib/format";
import type { Evidence, Insight } from "@/lib/insights";
import { Decide, Factors, FindingPictures, Reliability, Steps } from "./Insight";
import { degrees, Pane, Panes, sizeKm, Values } from "./workspace";

const LEVEL = { low: 1, medium: 2, high: 3 } as const, WORD = { low: "weak", medium: "fair", high: "strong" };
const month = (d: string) => new Date(`${d.slice(0, 10)}T00:00:00Z`).toLocaleDateString("en-GB", { month: "short", year: "numeric", timeZone: "UTC" });
const METHOD: Record<string, string> = { index: "colour index", cnn: "building network", sar: "radar echo", radar: "radar echo" };
export const show = (i: Insight) => (i.dismissed ? "Put aside" : { confirmed: "Confirmed", rejected: "Not real", pending: "Not reviewed" }[i.review] || i.review.replace(/_/g, " "));

type Sort = "rank" | "area" | "first" | "evidence";
const BY: Record<Sort, (a: Insight, b: Insight) => number> = { rank: (a, b) => a.rank - b.rank, area: (a, b) => b.area_ha - a.area_ha, first: (a, b) => b.first.localeCompare(a.first), evidence: (a, b) => LEVEL[b.confidence.level] - LEVEL[a.confidence.level] || a.rank - b.rank };
export const SORTED: Record<Sort, string> = { rank: "most important first", area: "largest first", first: "newest first", evidence: "strongest evidence first" };

/** One row per place. A press selects it, here and on the map. The heads of the columns sort what is loaded. */
export function QueueTable({ items, selected, onSelect, sort, onSort }: { items: Insight[]; selected: string | null; onSelect: (i: Insight) => void; sort: Sort; onSort: (s: Sort) => void }) {
  const head = (k: Sort, name: string, cls = "") => <th aria-sort={sort === k ? (k === "rank" ? "ascending" : "descending") : "none"} className={cls}><button onClick={() => onSort(k)} title={`Sort: ${SORTED[k]}`} className={`group inline-flex items-center gap-0.5 hover:text-ink ${sort === k ? "font-semibold text-ink" : ""}`}>{name}{sort === k ? <ArrowDown aria-hidden className="-mr-4 size-3.5" /> : <ArrowUpDown aria-hidden className="-mr-4 size-3.5 opacity-0 group-hover:opacity-60" />}</button></th>;
  return (
    <table className="data queue"><thead className="sticky top-0 z-10"><tr>{head("rank", "No.")}<th>Event and place</th>{head("area", "Area", "!text-right !pr-4")}{head("first", "First seen")}{head("evidence", "Evidence", "max-sm:hidden")}</tr></thead>
      <tbody>{[...items].sort(BY[sort]).map((i) => { const on = i.event_id === selected; return (
        <tr key={i.event_id} aria-selected={on} onClick={() => onSelect(i)} className={`clickable ${on ? "picked" : ""} ${i.dismissed || i.review === "rejected" ? "opacity-60" : ""}`}>
          <td><RankSign rank={i.rank} family={i.family} /></td>
          <td className="w-full max-w-0"><button type="button" onClick={(e) => { e.stopPropagation(); onSelect(i); }} aria-pressed={on} className="block w-full text-left"><span className="block truncate font-semibold" title={i.headline}>{i.headline}</span><span className="block truncate text-note text-muted">{i.where || i.area}{i.review !== "pending" || i.dismissed ? `. ${show(i)}` : ""}</span></button></td>
          <td className="num whitespace-nowrap text-right !pr-4">{fmt(i.area_ha, 2)} <span className="text-note text-muted">ha</span></td><td className="num whitespace-nowrap">{month(i.first)}</td><td className="max-sm:hidden"><span title={`${WORD[i.confidence.level]} evidence`}><Steps n={LEVEL[i.confidence.level]} /><span className="block text-note text-muted">{WORD[i.confidence.level]}</span></span></td>
        </tr>); })}</tbody></table>
  );
}
export type { Sort };

/** The number of a place, in the colour it has on the map. */
export const RankSign = ({ rank, family }: { rank: number; family: string }) => <span className="num inline-flex size-7 items-center justify-center rounded-full text-note font-semibold text-white" style={{ background: familyColor(family) }}>{rank}</span>;

const TYPE: { type: Evidence["type"]; name: string; text: string; icon: LucideIcon }[] = [
  { type: "observed", name: "Satellite observation", text: "Stored directly from an image", icon: Satellite }, { type: "measured", name: "Measured change", text: "Calculated from two images", icon: Ruler },
  { type: "model", name: "Model assessment", text: "The opinion of the building network. It can be wrong", icon: Cpu }, { type: "human", name: "Human review", text: "Somebody looked at the pictures", icon: UserCheck },
];
/** One kind of statement: its sign, its name, what it is worth, and then the statement. */
function Statement({ icon: Icon, title, note, children, strong }: { icon: LucideIcon; title: string; note?: string; children: React.ReactNode; strong?: boolean }) {
  return <section className={`grid grid-cols-[32px_minmax(0,1fr)] gap-x-3 py-4 first:pt-0 last:pb-0 ${strong ? "" : "border-b border-line last:border-b-0"}`}><span aria-hidden className="flex size-8 items-center justify-center rounded-md bg-rail-2 text-ink-2"><Icon className="size-[18px]" strokeWidth={1.75} /></span><div className="min-w-0"><h3 className="text-body font-semibold leading-tight">{title}</h3>{note && <p className="text-note text-muted">{note}</p>}<div className="mt-1.5 space-y-1.5 text-data">{children}</div></div></section>;
}
const Group = ({ title, children }: { title: string; children: React.ReactNode }) => <section className="[&:not(:first-child)]:mt-6"><h3 className="mb-1 text-body font-semibold">{title}</h3>{children}</section>;

/** Second column: where it is, how large, when, and how it was found. */
export function Measures({ i, short }: { i: Insight; /** the strength of the evidence stands somewhere else */ short?: boolean }) {
  const [w, h] = sizeKm(i.bbox), metres = (km: number) => fmt(km * 1000, 0);
  return <>
    <Group title="Location"><Values rows={[["Coordinates", degrees(i.lat, i.lon)], ["Nearest place", i.where || "not known"], ["Study area", i.area]]} /></Group>
    <Group title="Size"><Values rows={[["Affected area", fmt(i.area_ha, 2), "ha"], ["Extent, E × N", `${metres(w)} × ${metres(h)}`, "m"], ["Changes here", i.events]]} /></Group>
    <Group title="Time"><Values rows={[["Before", i.began_after ? fmtDate(i.began_after) : "not known"], ["First seen", fmtDate(i.first)], ["Last seen", fmtDate(i.last)], ["Separate periods", i.confidence.times]]} /></Group>
    <Group title="Detection"><Values rows={[["Methods", i.confidence.methods.map((m) => METHOD[m] || m).join(", ")]]} />{!short && <div className="mt-3"><Reliability parts={i.reliability} /></div>}</Group>
  </>;
}

/** Third column. The kinds of statement stand apart, because an observation is not an interpretation. */
export function Meaning({ i, onDone }: { i: Insight; onDone: (i: Insight | null) => void }) {
  const human = i.evidence.some((e) => e.type === "human");
  return <div>
    {TYPE.filter((t) => t.type !== "human").map((t) => { const e = i.evidence.filter((x) => x.type === t.type); return e.length > 0 && <Statement key={t.type} icon={t.icon} title={t.name} note={t.text}>{e.map((x) => <p key={x.text}>{x.text}</p>)}</Statement>; })}
    <Statement icon={Lightbulb} title="Interpretation" note="Worded by fixed rules from the measurements. Not proven"><p>{i.what}</p><p className="text-ink-2">{i.why}</p></Statement>
    <Statement icon={CircleHelp} title="Alternative explanations" note="What else could look like this">{i.could_also_be.length ? i.could_also_be.map((o) => <p key={o.text}><span className="font-medium">{o.text}.</span> <span className="text-ink-2">{o.because}.</span></p>) : <p className="text-ink-2">Nothing in the stored data speaks for another explanation. That does not rule one out.</p>}</Statement>
    <Statement icon={UserCheck} title="Human review"><p><span className={`inline-flex items-center gap-2 font-medium ${i.verified ? "text-ok" : "text-warn"}`}><span aria-hidden className="size-2 rounded-full bg-current" />{i.status}</span></p>{human && i.evidence.filter((e) => e.type === "human").map((x) => <p key={x.text}>{x.text}</p>)}
      {i.assigned_to && <p className="text-ink-2">{i.assigned_to} was asked to look at it{i.flags?.assigned_by ? ` by ${i.flags.assigned_by}` : ""}.</p>}{i.dismissed && <p className="text-ink-2">Put aside{i.flags?.dismissed_by ? ` by ${i.flags.dismissed_by}` : ""}{i.flags?.reason ? `: ${i.flags.reason}` : ""}.</p>}</Statement>
    <Statement icon={ArrowRight} title="What to do next" strong><p>{i.action.text}</p><div className="pt-1.5"><Decide key={i.event_id} i={i} onDone={onDone} /></div></Statement>
  </div>;
}
export const INVESTIGATE = "lg:grid-cols-2 xl:grid-cols-[minmax(0,1.2fr)_minmax(0,0.9fr)_minmax(0,1.12fr)]";

/** Everything about the selected place in three columns: what one can see, what was measured, what it may mean. */
export function EventSheet({ i, onChange }: { i: Insight; onChange: (i: Insight) => void }) {
  const [why, setWhy] = useState(false);
  return (
    <section aria-label={`Selected event: ${i.headline}`} className="pt-2">
      <div className="mb-3 flex flex-wrap items-center gap-x-4 gap-y-2">
        <RankSign rank={i.rank} family={i.family} />
        <div className="min-w-0"><h2 className="text-head font-semibold leading-tight tracking-[-.01em]"><Link href={`/event/?id=${i.event_id}`} className="text-ink no-underline hover:text-accent">{i.headline}</Link></h2><p className="text-data text-ink-2">{i.where || i.area}</p></div>
        <div className="ml-auto flex gap-2"><LinkButton href={`/?event=${i.event_id}`}>On the map</LinkButton><LinkButton variant="primary" href={`/event/?id=${i.event_id}`}>Open event</LinkButton></div>
      </div>
      <Panes className={INVESTIGATE}>
        <Pane title="Satellite evidence"><FindingPictures key={i.event_id} i={i} /><div className="mt-6"><Group title="Strength of the evidence"><Reliability parts={i.reliability} /></Group></div></Pane>
        <Pane title="Spatial measurements"><Measures i={i} short /></Pane>
        <Pane title="Evidence and interpretation" className="lg:col-span-2 xl:col-span-1"><Meaning i={i} onDone={(n) => n && onChange({ ...n, rank: i.rank })} />
          <button className="mt-5 text-accent" aria-expanded={why} onClick={() => setWhy(!why)}>{why ? "Hide the reasons for its rank" : `Why it stands at number ${i.rank}`}</button>{why && <div className="mt-2"><Factors items={i.factors} /></div>}</Pane>
      </Panes>
    </section>
  );
}

const TABS = [["open", "Open"], ["assigned", "Given to me"], ["dismissed", "Put aside"]] as const;
export type Show = (typeof TABS)[number][0];
export const QueueTabs = ({ value, onChange }: { value: Show; onChange: (s: Show) => void }) => <div role="group" aria-label="Which places" className="flex gap-1">{TABS.map(([k, l]) => <button key={k} aria-pressed={value === k} onClick={() => onChange(k)} className={`h-8 rounded-md px-3 text-data ${value === k ? "bg-accent-wash font-medium text-ink shadow-[inset_0_0_0_1px_var(--color-accent)]" : "text-ink-2 hover:bg-rail-2 hover:text-ink"}`}>{l}</button>)}</div>;
