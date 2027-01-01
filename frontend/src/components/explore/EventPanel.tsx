"use client";
// Everything known about one change, next to the map: pictures, course, confidence, explanation, forecast, connected changes.
import { useEffect, useState } from "react";
import { Course, Pictures } from "./EventPictures";
import { Button, ErrorPanel, Facts, FlatSections, LinkButton, Loading, Section} from "@/components/ui";
import { api, ApiError, apiUrl } from "@/lib/api";
import { useCanEdit } from "@/lib/auth";
import { ConfidenceMark, Pin } from "./Sites";
import { began, familyColor, FoundEvent, MapPictures, Profile, Site, SiteCard, span } from "@/lib/explore";
import { fmt, fmtDate, humanize } from "@/lib/format";
import { useApi } from "@/lib/hooks";
import type { Bbox, ChangeEvent, Geometry } from "@/lib/types";
import { EventForecast, Explanation } from "@/views/EventDetail";

type Props = { id: string; site: Site | null; onReviewed: () => void; onClose: () => void; onSelect: (id: string) => void; onLoaded: (id: string, outline: Geometry, bbox: Bbox | null) => void; onMapPictures: (p: MapPictures | null) => void; shown: boolean };

export default function EventPanel({ id, site, onReviewed, onClose, onSelect, onLoaded, onMapPictures, shown }: Props) {
  const ev = useApi<ChangeEvent>(`/api/events/${id}`);
  const pro = useApi<Profile>(`/api/events/${id}/profile`);
  const e = ev.data?.event_id === id ? ev.data : null, p = pro.data?.event_id === id ? pro.data : null;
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
      <div className="px-4 pb-3 pt-3">
        <button onClick={onClose} className="mb-1.5 text-[13px] text-accent">‹ Back to the list</button>
        {card ? <Story card={card} site={site} /> : <>
        <h2 className="flex items-start gap-2 text-[17px] font-semibold leading-snug"><span aria-hidden className="mt-[7px] h-2.5 w-2.5 shrink-0 rounded-full" style={{ background: familyColor(p.family) }} />{p.name}</h2>
        <p className="mt-0.5 text-[13px] text-ink-2">{e.roi_name}, {fmtDate(p.first)}{p.last !== p.first && <> to {fmtDate(p.last)}</>}</p>
        <p className="num mt-0.5 text-[12px] text-muted">{id}, {Math.abs(p.lat).toFixed(4)}° {p.lat >= 0 ? "N" : "S"}, {Math.abs(p.lon).toFixed(4)}° {p.lon >= 0 ? "E" : "W"}</p></>}
      </div>
      <div className="border-t border-line px-4 py-3.5"><Pictures key={id} id={id} onMapPictures={onMapPictures} shown={shown} /></div>
      <Review ev={e} reload={() => { ev.reload(); pro.reload(); onReviewed(); }} />
      <Section title="Details">
        <p className="mb-2 text-[14px]">{p.course} <span className="text-ink-2">Signal: {p.label}.</span></p>
        <Facts cols={1} rows={[
          { label: "Affected area", value: `${fmt(p.area_ha, 2)} ha`, term: "affected_area" },
          { label: "Change began between", value: e.onset_window ? `${fmtDate(e.onset_window.after)} and ${fmtDate(e.onset_window.before)}` : "not known", term: "onset_window" },
          { label: "Strength of the signal", value: strength(e, p), term: "evidence_score" },
          { label: "Priority", value: `${Math.round(p.priority)} of 100`, hint: p.rank_in_area ? `number ${p.rank_in_area} of ${p.events_in_area} in this area` : undefined },
          { label: "Review", value: humanize(e.review_status) },
          { label: "Position", value: `${Math.abs(p.lat).toFixed(4)}° ${p.lat >= 0 ? "N" : "S"}, ${Math.abs(p.lon).toFixed(4)}° ${p.lon >= 0 ? "E" : "W"}` },
          { label: "Number", value: id },
        ]} />
        <details className="mt-2 text-[12.5px] text-ink-2"><summary className="text-accent">How the priority is made up</summary>
          <ul className="mt-1.5 space-y-1.5">{p.priority_parts.map((x) => <li key={x.part}><div className="flex justify-between"><span>{x.text}</span><span className="num ml-3 whitespace-nowrap">{fmt(x.points, 0)} of {fmt(x.of, 0)}</span></div><div className="mt-0.5 h-1 bg-line"><div className="h-full bg-accent" style={{ width: `${(100 * x.points) / Math.max(1, x.of)}%` }} /></div></li>)}</ul>
        </details>
        {e.uncertainty.flags.length > 0 && <p className="caption mt-2">Take care: {e.uncertainty.flags.map((f) => humanize(f).toLowerCase()).join(", ")}.</p>}
        {p.open_water && <p className="caption mt-2">This place lies on water, in a river bed or on a shore, where water and sand move every year. Its priority is lowered.</p>}
      </Section>
      <Course ev={e} />
      <Explanation ev={e} reload={ev.reload} />
      <EventForecast ev={e} reload={ev.reload} />
      <Related title="Connected changes" items={p.related} onSelect={onSelect} text={(x) => [relation(x), x.distance_m ? `${Math.round(x.distance_m)} m away` : "touching"].filter(Boolean).join(", ")} empty="No other change was found within 500 m." />
      <Related title="Similar changes" items={p.similar} onSelect={onSelect} text={(x) => `${x.place ? `${x.place}, ` : ""}${fmt(x.area_ha, 1)} ha, ${fmtDate(x.first)}`} empty="No similar change is stored yet." />
      {p.reports.length > 0 && <Section title="Reports about this change"><ul className="space-y-1 text-[13px]">{p.reports.map((r) => <li key={r.report_id}><a href={`/agent/?id=${r.report_id}`}>{r.title}</a></li>)}</ul></Section>}
      <Section><div className="flex flex-wrap gap-2"><LinkButton size="sm" href={`/event/?id=${id}`}>Full record</LinkButton><LinkButton size="sm" href={`/agent/?event=${id}`}>Investigate with the agent</LinkButton><LinkButton size="sm" href={apiUrl(`/api/events/${id}`)} target="_blank">Data (JSON)</LinkButton></div></Section>
    </FlatSections.Provider>
  );
}

const strength = (e: ChangeEvent, p: Profile) => {
  const s = e.confidence.evidence_score ?? 0;
  return `${s >= 0.75 ? "strong" : s >= 0.5 ? "medium" : "weak"}, ${p.detectors} method${p.detectors === 1 ? "" : "s"}, ${p.dates} date${p.dates === 1 ? "" : "s"}`;
};
/** What changed, where, how sure we are and what to do next, before any detail. */
function Story({ card: c, site }: { card: SiteCard; site: Site | null }) {
  return <>
    <h2 className="flex items-start gap-2 text-[18px] font-semibold leading-snug">{site ? <Pin site={site} size={24} /> : <span aria-hidden className="mt-[7px] h-2.5 w-2.5 shrink-0 rounded-full" style={{ background: familyColor(c.family) }} />}{c.headline}</h2>
    <p className="mt-0.5 text-[13.5px] text-ink-2">{c.where || c.place}</p>
    <p className="mt-1.5 text-[13.5px]">About {fmt(c.area_ha, c.area_ha < 10 ? 1 : 0)} ha, {began(c)}{c.still_changing ? " and still changing in the newest images" : ""}.{site && site.events > 1 && ` ${site.events - 1} more change${site.events === 2 ? "" : "s"} close by, ${fmt(site.together_ha, site.together_ha < 10 ? 1 : 0)} ha together.`}</p>
    <div className="mt-3 rounded-[4px] bg-wash px-3 py-2.5">
      <ConfidenceMark c={c.confidence} />
      <ul className="mt-1 space-y-0.5 text-[13px]">{c.confidence.for.map((t) => <li key={t} className="flex gap-2"><span aria-label="Speaks for it" className="w-3 shrink-0 font-semibold text-ok">+</span>{t}</li>)}{c.confidence.against.map((t) => <li key={t} className="flex gap-2"><span aria-label="Speaks against it" className="w-3 shrink-0 font-semibold text-warn">−</span>{t}</li>)}</ul>
      {c.also.length > 0 && <p className="mt-1 text-[12.5px] text-ink-2">On the same ground: {c.also.join(", ").toLowerCase()}.</p>}
    </div>
    <p className="mt-2.5 text-[13px]"><strong className="font-semibold">Next:</strong> {c.next}</p>
    {c.meaning && <p className="mt-1 text-[12.5px] text-ink-2">{c.meaning}</p>}
  </>;
}
const relation = (x: FoundEvent) => Array.from(new Set((x.relations || []).filter((r) => r.kind !== "near").map((r) => r.text))).join(", ");

function Related({ title, items, onSelect, text, empty }: { title: string; items: FoundEvent[]; onSelect: (id: string) => void; text: (x: FoundEvent) => string; empty: string }) {
  return (
    <Section title={title}>
      {!items.length ? <p className="caption">{empty}</p> : <ul className="-mx-2">{items.slice(0, 5).map((x) => <li key={x.event_id}><button onClick={() => onSelect(x.event_id)} className="flex w-full items-start gap-2 rounded-[4px] px-2 py-1.5 text-left text-[13px] hover:bg-wash"><span aria-hidden className="mt-[6px] h-2 w-2 shrink-0 rounded-full" style={{ background: familyColor(x.family) }} /><span>{x.name}<span className="caption block">{text(x)}, {span(x.span_days)}</span></span></button></li>)}</ul>}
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
      <div className="flex flex-wrap gap-2">{[["confirmed", "Real change"], ["rejected", "Not a change"], ["needs_more_evidence", "Not sure"]].map(([k, l]) => <Button key={k} size="sm" variant={ev.review_status === k ? "primary" : "secondary"} aria-pressed={ev.review_status === k} disabled={busy} onClick={() => set(ev.review_status === k ? "pending" : k)}>{l}</Button>)}</div>
      <div className="mt-2"><ErrorPanel error={err} compact /></div>
    </Section>
  );
}
