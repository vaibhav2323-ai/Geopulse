"use client";
// Everything known about one change, next to the map: pictures, course, confidence, explanation, forecast, connected changes.
import { useEffect } from "react";
import { Course, Pictures } from "./EventPictures";
import { Button, ErrorPanel, Facts, FlatSections, LinkButton, Loading, Section} from "@/components/ui";
import { apiUrl } from "@/lib/api";
import { Decide, EvidenceList, Others, Reliability } from "@/components/Insight";
import { Pin } from "./Sites";
import type { Insight } from "@/lib/insights";
import { familyColor, FoundEvent, MapPictures, Profile, Site, span } from "@/lib/explore";
import { fmt, fmtDate, humanize } from "@/lib/format";
import { useApi } from "@/lib/hooks";
import type { Bbox, ChangeEvent, Geometry } from "@/lib/types";
import { EventForecast, Explanation } from "@/views/EventDetail";

type Props = { id: string; site: Site | null; onReviewed: () => void; onClose: () => void; onSelect: (id: string) => void; onLoaded: (id: string, outline: Geometry, bbox: Bbox | null) => void; onMapPictures: (p: MapPictures | null) => void; shown: boolean };

export default function EventPanel({ id, site, onReviewed, onClose, onSelect, onLoaded, onMapPictures, shown }: Props) {
  const ev = useApi<ChangeEvent>(`/api/events/${id}`);
  const pro = useApi<Profile>(`/api/events/${id}/profile`);
  const told = useApi<Insight>(`/api/events/${id}/insight`);
  const e = ev.data?.event_id === id ? ev.data : null, p = pro.data?.event_id === id ? pro.data : null, i = told.data?.event_id === id ? told.data : null;
  const loaded = e && p ? e.event_id : null;
  useEffect(() => {
    if (e && p) onLoaded(e.event_id, p.outline, e.bbox);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [loaded]);
  if (ev.error) return <div className="p-4"><ErrorPanel error={ev.error} onRetry={ev.reload} compact /><Button size="sm" className="mt-3" onClick={onClose}>Back to the list</Button></div>;
  if (!e || !p) return <div className="px-4"><Loading label="Opening the change…" /></div>;
  return (
    <FlatSections.Provider value={true}>
      <div className="px-4 pb-3 pt-3">
        <button onClick={onClose} className="mb-1.5 text-[13px] text-accent">‹ Back to the list</button>
        {i ? <>
          <h2 className="flex items-start gap-2 text-[18px] font-semibold leading-snug">{site ? <Pin site={site} size={24} /> : <span aria-hidden className="mt-[7px] h-2.5 w-2.5 shrink-0 rounded-full" style={{ background: familyColor(i.family) }} />}{i.headline}</h2>
          <p className="mt-0.5 text-[13.5px] text-ink-2">{i.where || i.area}</p>
          <p className={`mt-1 text-[12.5px] font-medium ${i.verified ? "text-ok" : "text-warn"}`}>{i.status}</p>
          <p className="mt-2 text-[13.5px]">{i.what} <span className="text-ink-2">{i.why}</span>{site && site.events > 1 && ` ${site.events - 1} more change${site.events === 2 ? "" : "s"} close by, ${fmt(site.together_ha, site.together_ha < 10 ? 1 : 0)} ha together.`}</p>
          <div className="mt-2.5"><Reliability parts={i.reliability} brief /></div>
          <div className="mt-3 rounded-[6px] bg-accent-wash/60 px-3 py-2.5"><p className="mb-2 text-[13.5px]"><strong className="font-semibold">Next: </strong>{i.action.text}</p><Decide i={i} onDone={() => { told.reload(); ev.reload(); pro.reload(); onReviewed(); }} /></div>
        </> : <><h2 className="text-[18px] font-semibold leading-snug">{p.name}</h2><Loading label="Weighing the evidence…" /></>}
      </div>
      <div className="border-t border-line px-4 py-3.5"><Pictures key={id} id={id} onMapPictures={onMapPictures} shown={shown} /></div>
      {i && <Section title="What shows it"><EvidenceList items={i.evidence} /><details className="mt-3"><summary className="text-[13px] text-accent">How reliable it is, in full</summary><div className="mt-2"><Reliability parts={i.reliability} /></div></details></Section>}
      {i && <Section title="What else it could be"><Others items={i.could_also_be} /></Section>}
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
const relation = (x: FoundEvent) => Array.from(new Set((x.relations || []).filter((r) => r.kind !== "near").map((r) => r.text))).join(", ");

function Related({ title, items, onSelect, text, empty }: { title: string; items: FoundEvent[]; onSelect: (id: string) => void; text: (x: FoundEvent) => string; empty: string }) {
  return (
    <Section title={title}>
      {!items.length ? <p className="caption">{empty}</p> : <ul className="-mx-2">{items.slice(0, 5).map((x) => <li key={x.event_id}><button onClick={() => onSelect(x.event_id)} className="flex w-full items-start gap-2 rounded-[4px] px-2 py-1.5 text-left text-[13px] hover:bg-wash"><span aria-hidden className="mt-[6px] h-2 w-2 shrink-0 rounded-full" style={{ background: familyColor(x.family) }} /><span>{x.name}<span className="caption block">{text(x)}, {span(x.span_days)}</span></span></button></li>)}</ul>}
    </Section>
  );
}
