"use client";
// The few places that matter, in plain words: what changed, where, how sure we are and what to do next.
import { useEffect, useRef, useState } from "react";
import { apiUrl } from "@/lib/api";
import { began, Confidence, EventImages, familyColor, FAMILIES, LEVEL, Site, SitesFound } from "@/lib/explore";
import { fmt, fmtDate, fmtInt } from "@/lib/format";
import { useApi } from "@/lib/hooks";
import Icon from "@/components/Icon";
import Outline from "./Outline";
import { Button, Loading } from "@/components/ui";

/** Three steps and the level in words, so that it does not depend on colour. */
export function ConfidenceMark({ c }: { c: Confidence }) {
  const n = { low: 1, medium: 2, high: 3 }[c.level];
  return <span className="inline-flex items-center gap-2 whitespace-nowrap text-[13.5px]"><span aria-hidden className="inline-flex items-end gap-[2px]">{[1, 2, 3].map((i) => <span key={i} className="w-[5px] rounded-[1.5px]" style={{ height: 4 + i * 3, background: i <= n ? "#0e6178" : "#cfd6dd" }} />)}</span><strong className="font-semibold">{LEVEL[c.level]}</strong></span>;
}

export function Pin({ site, size = 22 }: { site: Pick<Site, "family" | "confidence"> & { rank?: number }; size?: number }) {
  const low = site.confidence.level === "low", c = familyColor(site.family);
  return <span aria-hidden className="num inline-flex shrink-0 items-center justify-center rounded-full text-[13px] font-semibold" style={{ width: size, height: size, background: low ? "#fff" : c, color: low ? "#16212e" : "#fff", boxShadow: `inset 0 0 0 2px ${c}` }}>{site.rank}</span>;
}

const METHOD: Record<string, string> = { index: "Optical", cnn: "Building detector", sar: "Radar" };
/** Which methods saw it, and how often, as short words. */
export const Methods = ({ c }: { c: Confidence }) => <>{c.methods.map((m) => <span key={m} className="tag">{METHOD[m] || m}</span>)}<span className="tag num">{c.times} {c.times === 1 ? "period" : "periods"}</span></>;
const REVIEW: Record<string, { label: string; tone: string }> = { confirmed: { label: "Confirmed", tone: "!bg-[#e4f1e9] !text-[#1f5f3a]" }, rejected: { label: "Not a change", tone: "!bg-[#fbe9e7] !text-bad" }, needs_more_evidence: { label: "Not sure", tone: "!bg-[#fbf0dd] !text-[#7a4700]" } };
/** What a person decided about it. */
export const ReviewTag = ({ value, pending = true }: { value: string; pending?: boolean }) => { const r = REVIEW[value]; return r ? <span className={`tag ${r.tone}`}>{r.label}</span> : pending ? <span className="tag !bg-transparent !px-0 !text-muted">Not reviewed</span> : null; };

type Order = "rank" | "size" | "new";
export default function Sites({ found, busy, area, filtered, limit, onMore, onSelect, onHover, onAll, onReset }: { found: SitesFound | null; busy: boolean; area: boolean; filtered: boolean; limit: number; onMore: () => void; onSelect: (s: Site) => void; onHover: (id: string | null) => void; onAll: () => void; onReset: () => void }) {
  const [order, setOrder] = useState<Order>("rank");
  if (!found) return <div className="px-4"><Loading label="Finding the most important places…" /></div>;
  if (!found.sites.length) return <div className="border-t border-line px-4 py-6 text-[14.5px] text-ink-2"><p className="font-semibold text-ink">No changes {area ? "in this area" : "in this view"}</p><p className="mt-1">{filtered ? "Nothing matches the filters." : area ? "This area has not been scanned yet, or nothing changed there. See above." : "Only analysed areas have changes. Search a place or draw an area, then look for changes there."}</p>{filtered && <Button size="sm" className="mt-3" onClick={onReset}>Remove filters</Button>}</div>;
  const list = order === "rank" ? found.sites : [...found.sites].sort((a, b) => (order === "size" ? b.area_ha - a.area_ha : b.first.localeCompare(a.first) || a.rank - b.rank));
  const n = found.sites.length, all = found.total_sites, sure = found.levels.high + found.levels.medium;
  return (
    <div className="border-t border-line">
      <div className="px-4 pb-3 pt-3">
        <h2 className="text-[17px] font-semibold">{n < all ? `The ${n} most important places` : `${n} place${n === 1 ? "" : "s"} with changes`}{busy && <span className="caption ml-2 font-normal">updating…</span>}</h2>
        <p className="mt-1 text-[14px] text-ink-2">{fmtInt(found.total_events)} detected change{found.total_events === 1 ? "" : "s"} {area ? "in this area" : "in this view"} form {found.partial ? "more than " : ""}{fmtInt(all)} place{all === 1 ? "" : "s"}. {sure === 0 ? "None of them has more than one piece of evidence." : `${fmtInt(sure)} ${sure === 1 ? "has" : "have"} more than one piece of evidence.`}</p>
        <Kinds found={found} />
      </div>
      <div className="sticky top-0 z-10 flex items-center justify-between border-y border-line bg-white/95 px-4 py-1.5 text-[13.5px] text-ink-2"><span>Sort these {n} by</span>
        <span role="radiogroup" aria-label="Order of the places" className="flex gap-0.5">{([["rank", "Importance"], ["size", "Size"], ["new", "Newest"]] as const).map(([k, l]) => <button key={k} role="radio" aria-checked={order === k} onClick={() => setOrder(k)} className={`rounded-[6px] px-2 py-0.5 font-medium ${order === k ? "bg-accent-wash text-accent-strong" : "hover:bg-wash hover:text-ink"}`}>{l}</button>)}</span></div>
      <ol className="[&>li:first-child]:border-t-0">{list.map((s) => <Card key={s.event_id} site={s} onSelect={() => onSelect(s)} onHover={onHover} />)}</ol>
      <div className="flex flex-wrap items-center gap-2 border-t border-line px-4 py-3">
        {n < all && limit < 50 && <Button size="sm" onClick={onMore}>Show 10 more</Button>}
        <Button size="sm" variant="ghost" onClick={onAll}>Show every change</Button>
      </div>
      <p className="caption px-4 pb-4">The order follows size, how often a change was seen, and how many methods agree. The evidence is counted. It is not a probability.</p>
    </div>
  );
}

/** How the places divide into kinds of change. One bar, named in words with numbers. */
function Kinds({ found }: { found: SitesFound }) {
  const rows = [...FAMILIES.map((f) => ({ ...f, n: found.kinds.filter((k) => k.family === f.key).reduce((s, k) => s + k.sites, 0) }))].filter((f) => f.n);
  if (rows.length < 2) return null;
  return (
    <div className="mt-2.5">
      <div className="flex h-2 gap-[2px]" aria-hidden>{rows.map((f) => <span key={f.key} title={`${f.label}: ${f.n}`} className="rounded-[1px]" style={{ background: f.color, flex: f.n }} />)}</div>
      <ul className="mt-1.5 flex flex-wrap gap-x-3.5 gap-y-0.5 text-[13px] text-ink-2">{rows.map((f) => <li key={f.key} className="inline-flex items-center gap-1.5"><span aria-hidden className="h-2 w-2 rounded-full" style={{ background: f.color }} />{f.label} <span className="num font-semibold text-ink">{f.n}</span></li>)}</ul>
    </div>
  );
}

function Card({ site: s, onSelect, onHover }: { site: Site; onSelect: () => void; onHover: (id: string | null) => void }) {
  return (
    <li className="border-t border-line" onMouseEnter={() => onHover(s.event_id)} onMouseLeave={() => onHover(null)}>
      <button onClick={onSelect} onFocus={() => onHover(s.event_id)} onBlur={() => onHover(null)} className="group relative block w-full px-4 py-3.5 text-left hover:bg-[#f7f9fa]">
        <span aria-hidden className="absolute inset-y-0 left-0 w-[3px] origin-center scale-y-0 transition-transform duration-150 group-hover:scale-y-100 group-focus-visible:scale-y-100" style={{ background: familyColor(s.family) }} />
        <span className="flex gap-3">
          <Pin site={s} size={26} />
          <span className="min-w-0 flex-1">
            <span className="flex items-baseline justify-between gap-3"><span className="text-[15.5px] font-semibold leading-snug">{s.headline}</span><span className="num shrink-0 text-[15.5px] font-semibold">{fmt(s.area_ha, s.area_ha < 10 ? 1 : 0)} ha</span></span>
            <span className="mt-0.5 flex items-center gap-1.5 text-[13.5px] text-ink-2"><Icon name="pin" size={14} className="text-muted" />{s.where || s.place}</span>
            <span className="mt-0.5 flex items-center gap-1.5 text-[13.5px] text-ink-2"><Icon name="calendar" size={14} className="text-muted" />{began(s).replace(/^./, (c) => c.toUpperCase())}{s.still_changing ? ", still changing" : ""}</span>
          </span>
        </span>
        <Thumbs id={s.event_id} />
        <span className="mt-2.5 flex flex-wrap items-center gap-x-2 gap-y-1.5"><ConfidenceMark c={s.confidence} /><span className="ml-auto flex flex-wrap justify-end gap-1"><Methods c={s.confidence} /><ReviewTag value={s.review} pending={false} /></span></span>
      </button>
    </li>
  );
}

/** Before and after next to each other. Pictures are read from the archive only when the card comes into sight. */
export function Thumbs({ id }: { id: string }) {
  const box = useRef<HTMLSpanElement>(null);
  const [seen, setSeen] = useState(false);
  const [bad, setBad] = useState(false);
  useEffect(() => {
    if (!box.current) return;
    let t: ReturnType<typeof setTimeout> | undefined;
    const o = new IntersectionObserver(([e]) => { clearTimeout(t); if (e.isIntersecting) t = setTimeout(() => { setSeen(true); o.disconnect(); }, 350); });
    o.observe(box.current);
    return () => { clearTimeout(t); o.disconnect(); };
  }, []);
  const { data, error } = useApi<EventImages>(seen ? `/api/events/${id}/images` : null);
  const a = data?.images[0], b = data?.images[data.images.length - 1];
  if (error || bad || (data && (!a || !b || a.date === b.date))) return <span className="caption mt-2 block">No pair of pictures could be read for this place.</span>;
  return (
    <span ref={box} className="mt-2.5 grid grid-cols-2 gap-[3px] overflow-hidden rounded-[8px]">
      {[a, b].map((i, n) => <span key={n} className="relative block h-[116px] overflow-hidden bg-[#dfe4e8]">
        {/* eslint-disable-next-line @next/next/no-img-element */}
        {i && <img src={apiUrl(`/api/events/${id}/image?sensor=${data!.sensor}&date=${i.date}&small=true`)} alt={`${n ? "After" : "Before"}, ${fmtDate(i.date)}`} className="appears h-full w-full object-cover" onError={() => setBad(true)} />}
        {i && <Outline geometry={data!.geometry} bbox={data!.frame.bbox} />}
        {i && <span className="num absolute bottom-1.5 left-1.5 rounded-[5px] bg-ink/85 px-1.5 text-[12.5px] font-medium leading-5 text-white">{n ? "After" : "Before"}, {fmtDate(i.date)}</span>}
      </span>)}
    </span>
  );
}
