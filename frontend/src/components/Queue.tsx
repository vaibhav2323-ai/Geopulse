"use client";
// The places that deserve a look as a table, and the sheet of the one that is selected: what was observed, what was calculated, what the model says and what is only supposed.
import Link from "@/components/Link";
import { useState } from "react";
import { LinkButton } from "@/components/ui";
import { fmt, fmtDate } from "@/lib/format";
import type { Evidence, Insight } from "@/lib/insights";
import { Decide, Factors, FindingPictures, Others, Reliability, Steps } from "./Insight";
import { degrees, KindSign, Pane, Panes, sizeKm, Values } from "./workspace";

const LEVEL = { low: 1, medium: 2, high: 3 } as const, WORD = { low: "weak", medium: "fair", high: "strong" };
const month = (d: string) => new Date(`${d.slice(0, 10)}T00:00:00Z`).toLocaleDateString("en-GB", { month: "short", year: "numeric", timeZone: "UTC" });
const METHOD: Record<string, string> = { index: "colour index", cnn: "building network", sar: "radar echo", radar: "radar echo" };
export const show = (i: Insight) => (i.dismissed ? "Put aside" : { confirmed: "Confirmed", rejected: "Not real", pending: "Not reviewed" }[i.review] || i.review.replace(/_/g, " "));

/** One row per place. A press selects it, here and on the map. */
export function QueueTable({ items, selected, onSelect }: { items: Insight[]; selected: string | null; onSelect: (i: Insight) => void }) {
  return (
    <table className="data queue"><thead className="sticky top-0 z-10"><tr><th>No.</th><th>Event and place</th><th className="!text-right">Area, ha</th><th>First seen</th><th className="max-sm:hidden">Evidence</th></tr></thead>
      <tbody>{items.map((i) => { const on = i.event_id === selected; return (
        <tr key={i.event_id} aria-selected={on} onClick={() => onSelect(i)} className={`clickable ${on ? "picked" : ""} ${i.dismissed || i.review === "rejected" ? "opacity-60" : ""}`}>
          <td className="num text-ink-2">{i.rank}</td>
          <td className="w-full max-w-0"><button type="button" onClick={(e) => { e.stopPropagation(); onSelect(i); }} aria-pressed={on} className="flex w-full items-baseline gap-2 text-left"><KindSign family={i.family} className="self-center" /><span className="min-w-0"><span className="block truncate font-medium">{i.headline}</span><span className="block truncate text-[13px] text-muted">{i.where || i.area}{i.review !== "pending" || i.dismissed ? `. ${show(i)}` : ""}</span></span></button></td>
          <td className="num text-right">{fmt(i.area_ha, 2)}</td><td className="num whitespace-nowrap">{month(i.first)}</td><td className="whitespace-nowrap max-sm:hidden"><span className="inline-flex items-center gap-1.5"><Steps n={LEVEL[i.confidence.level]} />{WORD[i.confidence.level]}</span></td>
        </tr>); })}</tbody></table>
  );
}

const TYPE: { type: Evidence["type"]; name: string; text: string }[] = [
  { type: "observed", name: "Satellite observation", text: "stored directly from an image" }, { type: "measured", name: "Measurement", text: "calculated from two images" },
  { type: "model", name: "Model assessment", text: "the opinion of the building network, can be wrong" }, { type: "human", name: "Human review", text: "somebody looked at the pictures" },
];
const Head = ({ children, note }: { children: React.ReactNode; note?: string }) => <h3 className="mb-1 mt-4 flex flex-wrap items-baseline gap-x-2 text-[13.5px] font-semibold first:mt-0">{children}{note && <span className="font-normal text-muted">{note}</span>}</h3>;

/** Everything about the selected place. The kinds of statement stand apart, because an observation is not an interpretation. */
export function EventSheet({ i, onChange, onClose }: { i: Insight; onChange: (i: Insight) => void; onClose?: () => void }) {
  const [why, setWhy] = useState(false);
  const [w, h] = sizeKm(i.bbox), metres = (km: number) => fmt(km * 1000, 0);
  return (
    <section aria-label={`Selected event: ${i.headline}`}>
      <div className="flex min-h-11 flex-wrap items-center gap-x-3 gap-y-1 border-b border-line bg-bar px-4 py-1.5">
        <KindSign family={i.family} size={13} /><h2 className="text-[16px] font-semibold"><Link href={`/event/?id=${i.event_id}`} className="text-ink no-underline hover:text-accent">{i.headline}</Link></h2><span className="text-ink-2">{i.where || i.area}</span>
        <span className={`rounded-[3px] border px-1.5 text-[13px] ${i.verified ? "border-ok text-ok" : "border-line-strong text-ink-2"}`}>{i.status}</span>
        <div className="ml-auto flex gap-2"><LinkButton size="sm" href={`/?event=${i.event_id}`}>On the map</LinkButton><LinkButton size="sm" variant="primary" href={`/event/?id=${i.event_id}`}>Open event</LinkButton>{onClose && <button className="px-1 text-accent" onClick={onClose}>Close</button>}</div>
      </div>
      <Panes className="lg:grid-cols-[minmax(0,1fr)_minmax(0,1fr)] xl:grid-cols-[minmax(0,1.1fr)_minmax(0,0.85fr)_minmax(0,1.1fr)]">
        <Pane title="Satellite pictures" className="lg:row-span-2 xl:row-span-1"><FindingPictures key={i.event_id} i={i} /></Pane>
        <Pane title="Place and measurements">
          <Values rows={[
            ["Position", degrees(i.lat, i.lon)], ["Study area", i.area], ["Affected area", fmt(i.area_ha, 2), "ha"], ["Extent, east by north", `${metres(w)} × ${metres(h)}`, "m"],
            ["Began between", i.began_after ? `${fmtDate(i.began_after)} and ${fmtDate(i.first)}` : `before ${fmtDate(i.first)}`], ["Last seen", fmtDate(i.last)], ["Separate periods", i.confidence.times], ["Methods", i.confidence.methods.map((m) => METHOD[m] || m).join(", ")], ["Changes at this place", i.events],
          ]} />
          <Head>Strength of the evidence</Head><Reliability parts={i.reliability} />
        </Pane>
        <Pane title="Evidence and interpretation">
          {TYPE.map((t) => { const e = i.evidence.filter((x) => x.type === t.type); return e.length > 0 && <div key={t.type} className="[&:not(:first-child)]:mt-4"><Head note={t.text}>{t.name}</Head><ul className="space-y-1">{e.map((x) => <li key={x.text}>{x.text}</li>)}</ul></div>; })}
          <Head note="what it may mean">Interpretation</Head><p>{i.what} {i.why}</p>
          <Head note="not proven">Other possible explanations</Head><Others items={i.could_also_be} />
          {!i.evidence.some((e) => e.type === "human") && <><Head>Human review</Head><p className="text-ink-2">{i.status}. Nobody has confirmed this.</p></>}
          <Head>Next step</Head><p>{i.action.text}</p>
          <div className="mt-3"><Decide key={i.event_id} i={i} onDone={(n) => n && onChange({ ...n, rank: i.rank })} /></div>
          <button className="mt-4 text-accent" aria-expanded={why} onClick={() => setWhy(!why)}>{why ? "Hide the reasons for its rank" : `Why it stands at number ${i.rank}`}</button>{why && <div className="mt-2"><Factors items={i.factors} /></div>}
        </Pane>
      </Panes>
    </section>
  );
}

const TABS = [["open", "Open"], ["assigned", "Given to me"], ["dismissed", "Put aside"]] as const;
export type Show = (typeof TABS)[number][0];
export const QueueTabs = ({ value, onChange }: { value: Show; onChange: (s: Show) => void }) => <div role="group" aria-label="Which places" className="flex gap-1">{TABS.map(([k, l]) => <button key={k} aria-pressed={value === k} onClick={() => onChange(k)} className={`h-7 rounded-[4px] px-2 text-[13px] ${value === k ? "bg-rail-2 font-medium text-ink shadow-[inset_0_0_0_1px_var(--color-line-strong)]" : "text-ink-2 hover:bg-rail-2 hover:text-ink"}`}>{l}</button>)}</div>;
