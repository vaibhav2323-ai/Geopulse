"use client";
// Everything known about one change, next to the map: pictures, course, confidence, explanation, forecast, connected changes.
import { useEffect, useState } from "react";
import { Course, Pictures } from "./EventPictures";
import { Button, ErrorPanel, Facts, FlatSections, LinkButton, Loading, Section} from "@/components/ui";
import { api, ApiError, apiUrl } from "@/lib/api";
import { useCanEdit } from "@/lib/auth";
import ReportMaker from "@/components/ReportMaker";
import Icon from "@/components/Icon";
import { ConfidenceMark, Methods, Pin, ReviewTag } from "./Sites";
import { began, familyColor, FoundEvent, MapPictures, Profile, Site, SiteCard, span } from "@/lib/explore";
import { fmt, fmtDate, humanize } from "@/lib/format";
import { useApi } from "@/lib/hooks";
import type { Bbox, ChangeEvent, Geometry } from "@/lib/types";
import { EventForecast, Explanation } from "@/views/EventDetail";

/** Where this change stands in the list beside the map, and the ways to its neighbours. */
export type Walk = { at: number; of: number; prev: (() => void) | null; next: (() => void) | null } | null;
type Props = { id: string; nav?: Walk; site: Site | null; onReviewed: () => void; onClose: () => void; onSelect: (id: string) => void; onLoaded: (id: string, outline: Geometry, bbox: Bbox | null) => void; onMapPictures: (p: MapPictures | null) => void; shown: boolean };

export default function EventPanel({ id, nav, site, onReviewed, onClose, onSelect, onLoaded, onMapPictures, shown }: Props) {
  const ev = useApi<ChangeEvent>(`/api/events/${id}`);
  const pro = useApi<Profile>(`/api/events/${id}/profile`);
  const e = ev.data?.event_id === id ? ev.data : null, p = pro.data?.event_id === id ? pro.data : null;
  const canEdit = useCanEdit();
  const loaded = e && p ? e.event_id : null;
  useEffect(() => {
    if (e && p) onLoaded(e.event_id, p.outline, e.bbox);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [loaded]);
  if (ev.error) return <div className="p-4"><ErrorPanel error={ev.error} onRetry={ev.reload} compact /><Button size="sm" className="mt-3" onClick={onClose}>Back to the list</Button></div>;
  if (!e || !p) return <div className="px-4"><Loading label="Opening the change…" /></div>;
  // the server tells the same story for any change; the numbered place adds its rank and the changes around it
  const card: SiteCard | null = p.site ? { ...site, ...p.site } : null;
  return (
    <FlatSections.Provider value={true}>
      <div className="sticky top-0 z-20 border-b border-line bg-white">
        <div className="flex items-center justify-between py-1.5 pl-2.5 pr-3">
          <button onClick={onClose} className="inline-flex items-center gap-1 rounded-[7px] px-1.5 py-1 text-[14px] font-medium text-accent hover:bg-accent-wash"><Icon name="left" size={16} />Back to the list</button>
          {nav && <div className="flex items-center gap-1 text-[13.5px] text-ink-2"><span className="num mr-1">{nav.at} of {nav.of}</span><Step label="Previous change" icon="left" go={nav.prev} /><Step label="Next change" icon="right" go={nav.next} /></div>}
        </div>
        <nav aria-label="Parts of this change" className="flex gap-1 px-3 pb-1.5 text-[13.5px]">{[["pictures", "Pictures"], ["evidence", "Evidence"], ["history", "History"], ["meaning", "Meaning"], ["details", "Details"]].map(([k, l]) => <button key={k} onClick={() => document.getElementById(`change-${k}`)?.scrollIntoView({ block: "start" })} className="rounded-[6px] px-2 py-0.5 font-medium text-ink-2 hover:bg-wash hover:text-ink">{l}</button>)}</nav>
      </div>
      <div className="appears px-4 pb-4 pt-3.5">
        {card ? <Story card={card} site={site} /> : <>
        <h2 className="flex items-start gap-2 text-[20px] font-semibold leading-snug"><span aria-hidden className="mt-[7px] h-2.5 w-2.5 shrink-0 rounded-full" style={{ background: familyColor(p.family) }} />{p.name}</h2>
        <p className="mt-0.5 text-[14px] text-ink-2">{e.roi_name}, {fmtDate(p.first)}{p.last !== p.first && <> to {fmtDate(p.last)}</>}</p>
        <p className="num mt-0.5 text-[13px] text-muted">{id}, {Math.abs(p.lat).toFixed(4)}° {p.lat >= 0 ? "N" : "S"}, {Math.abs(p.lon).toFixed(4)}° {p.lon >= 0 ? "E" : "W"}</p></>}
      </div>
      <div id="change-pictures" className={`${PART} px-4 py-4`}><Pictures key={id} id={id} onMapPictures={onMapPictures} shown={shown} /></div>
      {card && <div id="change-evidence" className={`${PART} px-4 py-4`}><Evidence card={card} /></div>}
      <Review ev={e} reload={() => { ev.reload(); pro.reload(); onReviewed(); }} />
      <div id="change-history" className="scroll-mt-[76px]"><Course ev={e} /></div>
      <div id="change-meaning" className="scroll-mt-[76px]"><Explanation ev={e} reload={ev.reload} /></div>
      <EventForecast ev={e} reload={ev.reload} />
      <Section title="Details" id="change-details" className="scroll-mt-[76px]">
        <p className="mb-2 text-[15px]">{p.course} <span className="text-ink-2">Signal: {p.label}.</span></p>
        <Facts cols={1} rows={[
          { label: "Affected area", value: `${fmt(p.area_ha, 2)} ha`, term: "affected_area" },
          { label: "Change began between", value: e.onset_window ? `${fmtDate(e.onset_window.after)} and ${fmtDate(e.onset_window.before)}` : "not known", term: "onset_window" },
          { label: "Strength of the signal", value: strength(e, p), term: "evidence_score" },
          { label: "Priority", value: `${Math.round(p.priority)} of 100`, hint: p.rank_in_area ? `number ${p.rank_in_area} of ${p.events_in_area} in this area` : undefined },
          { label: "Review", value: humanize(e.review_status) },
          { label: "Position", value: `${Math.abs(p.lat).toFixed(4)}° ${p.lat >= 0 ? "N" : "S"}, ${Math.abs(p.lon).toFixed(4)}° ${p.lon >= 0 ? "E" : "W"}` },
          { label: "Number", value: id },
        ]} />
        <details className="mt-2 text-[13.5px] text-ink-2"><summary className="text-accent">How the priority is made up</summary>
          <ul className="mt-1.5 space-y-1.5">{p.priority_parts.map((x) => <li key={x.part}><div className="flex justify-between"><span>{x.text}</span><span className="num ml-3 whitespace-nowrap">{fmt(x.points, 0)} of {fmt(x.of, 0)}</span></div><div className="mt-0.5 h-1 bg-line"><div className="h-full bg-accent" style={{ width: `${(100 * x.points) / Math.max(1, x.of)}%` }} /></div></li>)}</ul>
        </details>
        {e.uncertainty.flags.length > 0 && <p className="caption mt-2">Take care: {e.uncertainty.flags.map((f) => humanize(f).toLowerCase()).join(", ")}.</p>}
        {p.open_water && <p className="caption mt-2">This place lies on water, in a river bed or on a shore, where water and sand move every year. Its priority is lowered.</p>}
      </Section>
      <Related title="Connected changes" items={p.related} onSelect={onSelect} text={(x) => [relation(x), x.distance_m ? `${Math.round(x.distance_m)} m away` : "touching"].filter(Boolean).join(", ")} empty="No other change was found within 500 m." />
      <Related title="Similar changes" items={p.similar} onSelect={onSelect} text={(x) => `${x.place ? `${x.place}, ` : ""}${fmt(x.area_ha, 1)} ha, ${fmtDate(x.first)}`} empty="No similar change is stored yet." />
      {canEdit && <Section title="Report on this change" description="Pictures, measurements, evidence, doubts and other explanations, as a web page and a PDF."><ReportMaker eventId={id} /></Section>}
      {p.reports.length > 0 && <Section title="Reports about this change"><ul className="space-y-1 text-[14px]">{p.reports.map((r) => <li key={r.report_id}><a href={`/agent/?id=${r.report_id}`}>{r.title}</a></li>)}</ul></Section>}
      <Section><div className="flex flex-wrap gap-2"><LinkButton size="sm" href={`/event/?id=${id}`}>Full record</LinkButton><LinkButton size="sm" href={`/agent/?event=${id}`}>Investigate with the agent</LinkButton><LinkButton size="sm" href={apiUrl(`/api/events/${id}`)} target="_blank">Data (JSON)</LinkButton></div></Section>
    </FlatSections.Provider>
  );
}

const strength = (e: ChangeEvent, p: Profile) => {
  const s = e.confidence.evidence_score ?? 0;
  return `${s >= 0.75 ? "strong" : s >= 0.5 ? "medium" : "weak"}, ${p.detectors} method${p.detectors === 1 ? "" : "s"}, ${p.dates} date${p.dates === 1 ? "" : "s"}`;
};
const PART = "scroll-mt-[76px] border-t border-line";
const Step = ({ label, icon, go }: { label: string; icon: "left" | "right"; go: (() => void) | null }) => <button aria-label={label} title={label} disabled={!go} onClick={() => go?.()} className="flex h-8 w-8 items-center justify-center rounded-[7px] border border-line-strong bg-white text-ink hover:bg-wash disabled:opacity-35"><Icon name={icon} size={16} /></button>;

/** What changed, where, how large and how sure we are, before any detail. */
function Story({ card: c, site }: { card: SiteCard; site: Site | null }) {
  const near = site && site.events > 1 ? `${site.events - 1} more change${site.events === 2 ? "" : "s"} close by` : null;
  return <>
    <div className="flex items-start gap-3">{site ? <Pin site={site} size={30} /> : <span aria-hidden className="mt-[9px] h-3 w-3 shrink-0 rounded-[3px]" style={{ background: familyColor(c.family) }} />}
      <div className="min-w-0"><h2 className="text-[22px] font-semibold leading-[1.25]">{c.headline}</h2>
        <p className="mt-1 flex items-center gap-1.5 text-[14.5px] text-ink-2"><Icon name="pin" size={15} className="text-muted" />{c.where || c.place}</p></div></div>
    <dl className="mt-3.5 grid grid-cols-[auto_1fr] gap-x-5 rounded-[9px] bg-wash px-3.5 py-3">
      <div className="border-r border-line-strong pr-5"><dt className="caption">Area</dt><dd className="num text-[22px] font-semibold leading-7">{fmt(c.area_ha, c.area_ha < 10 ? 1 : 0)} ha</dd></div>
      <div className="min-w-0"><dt className="caption">When</dt><dd className="text-[15px] font-semibold leading-snug">{began(c).replace(/^./, (x) => x.toUpperCase())}</dd><dd className="text-[13.5px] text-ink-2">{c.still_changing ? "Still changing in the newest images" : `Last seen ${fmtDate(c.last)}`}</dd></div>
    </dl>
    <div className="mt-3 flex flex-wrap items-center gap-x-2 gap-y-1.5"><ConfidenceMark c={c.confidence} /><Methods c={c.confidence} /><ReviewTag value={c.review} /></div>
    {near && <p className="mt-2 text-[14px] text-ink-2">{near}, {fmt(site!.together_ha, site!.together_ha < 10 ? 1 : 0)} ha together.</p>}
  </>;
}

/** What speaks for it, what speaks against it, and what to do next. Counted facts stand apart from what they may mean. */
function Evidence({ card: c }: { card: SiteCard }) {
  return <>
    <h3 className="text-[17px] font-semibold">Evidence</h3>
    <ul className="mt-2 space-y-1.5 text-[14.5px]">{c.confidence.for.map((t) => <li key={t} className="flex gap-2.5"><span role="img" aria-label="Speaks for it" className="mt-[2px] flex h-[18px] w-[18px] shrink-0 items-center justify-center rounded-full bg-[#e4f1e9] text-ok"><Icon name="check" size={12} /></span>{t}</li>)}
      {c.confidence.against.map((t) => <li key={t} className="flex gap-2.5"><span role="img" aria-label="Speaks against it" className="mt-[2px] flex h-[18px] w-[18px] shrink-0 items-center justify-center rounded-full bg-[#fbf0dd] text-warn"><Icon name="minus" size={12} /></span>{t}</li>)}</ul>
    {c.also.length > 0 && <p className="mt-2 text-[14px] text-ink-2">On the same ground: {c.also.join(", ").toLowerCase()}.</p>}
    <div className="mt-3 rounded-[9px] border border-line px-3.5 py-3 text-[14.5px]"><p><strong className="font-semibold">Next step.</strong> {c.next}</p>{c.meaning && <p className="mt-1.5 text-[14px] text-ink-2">{c.meaning}</p>}</div>
  </>;
}
const relation = (x: FoundEvent) => Array.from(new Set((x.relations || []).filter((r) => r.kind !== "near").map((r) => r.text))).join(", ");

function Related({ title, items, onSelect, text, empty }: { title: string; items: FoundEvent[]; onSelect: (id: string) => void; text: (x: FoundEvent) => string; empty: string }) {
  return (
    <Section title={title}>
      {!items.length ? <p className="caption">{empty}</p> : <ul className="-mx-2">{items.slice(0, 5).map((x) => <li key={x.event_id}><button onClick={() => onSelect(x.event_id)} className="flex w-full items-start gap-2 rounded-[6px] px-2 py-1.5 text-left text-[14px] hover:bg-wash"><span aria-hidden className="mt-[6px] h-2 w-2 shrink-0 rounded-full" style={{ background: familyColor(x.family) }} /><span>{x.name}<span className="caption block">{text(x)}, {span(x.span_days)}</span></span></button></li>)}</ul>}
    </Section>
  );
}

function Review({ ev, reload }: { ev: ChangeEvent; reload: () => void }) {
  const canEdit = useCanEdit();
  const [err, setErr] = useState<ApiError | null>(null);
  const [busy, setBusy] = useState(false);
  if (!canEdit) return null;
  const set = async (review_status: string) => {
    setBusy(true); setErr(null);
    try { await api(`/api/events/${ev.event_id}`, { method: "PATCH", json: { actor: "map", review_status } }); reload(); } catch (e) { setErr(e as ApiError); } finally { setBusy(false); }
  };
  return (
    <Section title="Your decision" description="Rejected changes drop to the end of every list.">
      <div className="grid grid-cols-3 gap-2">{([["confirmed", "Real change", "check"], ["needs_more_evidence", "Not sure", "question"], ["rejected", "Not a change", "reject"]] as const).map(([k, l, i]) => <Button key={k} size="sm" className="!h-10 !px-1" variant={ev.review_status === k ? "primary" : "secondary"} aria-pressed={ev.review_status === k} disabled={busy} onClick={() => set(ev.review_status === k ? "pending" : k)}><Icon name={i} size={16} />{l}</Button>)}</div>
      <div className="mt-2"><ErrorPanel error={err} compact /></div>
    </Section>
  );
}
