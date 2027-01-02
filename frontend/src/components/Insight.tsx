"use client";
// One change told for a decision, and what a person can do with it. Used by the overview, the register, the map and the page of a change.
import Link from "@/components/Link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { Button, ErrorPanel, LinkButton, Loading, Segmented } from "@/components/ui";
import { api, ApiError, apiUrl } from "@/lib/api";
import { useCanEdit } from "@/lib/auth";
import { EventImages, handOver } from "@/lib/explore";
import { fmt, fmtInt } from "@/lib/format";
import { useApi } from "@/lib/hooks";
import { Evidence, Factor, Feed, Insight, Part, STATEMENT } from "@/lib/insights";
import { useSpeed } from "@/lib/prefs";
import Outline from "./explore/Outline";
import PictureCompare from "./explore/PictureCompare";
import { SharpView } from "./explore/SharpPictures";
import { Pin, Thumbs } from "./explore/Sites";

const N = { weak: 1, fair: 2, strong: 3 };
/** Three steps and a word, so that nothing depends on colour. */
export const Steps = ({ n }: { n: 1 | 2 | 3 }) => <span aria-hidden className="inline-flex gap-[2px]">{[1, 2, 3].map((i) => <span key={i} className={`h-[7px] w-3 rounded-[1px] ${i <= n ? "bg-ink" : "bg-line-strong"}`} />)}</span>;

export function Reliability({ parts, brief }: { parts: Part[]; brief?: boolean }) {
  if (brief) return <ul className="flex flex-wrap gap-x-5 gap-y-1 text-[14px]">{parts.map((p) => <li key={p.key} title={p.text} className="inline-flex items-center gap-1.5"><span className="text-ink-2">{{ detection: "Signal", pictures: "Pictures", meaning: "Meaning" }[p.key]}</span><Steps n={N[p.level] as 1} /><span className="font-medium">{p.word.toLowerCase()}</span></li>)}</ul>;
  return <dl className="divide-y divide-line">{parts.map((p) => <div key={p.key} className="grid grid-cols-[1fr_auto] gap-x-3 py-2 first:pt-0"><dt className="font-medium">{p.name}</dt><dd className="inline-flex items-center gap-1.5 text-[14px] font-semibold"><Steps n={N[p.level] as 1} />{p.word}</dd><dd className="col-span-2 text-[14px] text-ink-2">{p.text}.</dd></div>)}</dl>;
}

export const Kind = ({ type }: { type: Evidence["type"] | "possible" }) => <span title={STATEMENT[type].text} className={`inline-block w-[76px] shrink-0 self-start rounded-[3px] px-1.5 py-px text-center text-[13px] font-medium ${type === "model" || type === "possible" ? "border border-dashed border-line-strong text-ink-2" : type === "human" ? "bg-ok-wash text-ok" : "bg-wash text-ink-2"}`}>{STATEMENT[type].name}</span>;

export function EvidenceList({ items }: { items: Evidence[] }) {
  return <ul className="space-y-2">{items.map((e, i) => <li key={i} className="flex gap-2.5 text-[14px]"><Kind type={e.type} /><span className="min-w-0">{e.text}</span></li>)}</ul>;
}
export function Others({ items }: { items: Insight["could_also_be"] }) {
  if (!items.length) return <p className="text-[13px] text-ink-2">Nothing in the stored data speaks for another explanation. That does not rule one out.</p>;
  return <ul className="space-y-2">{items.map((o) => <li key={o.text} className="flex gap-2.5 text-[14px]"><Kind type="possible" /><span>{o.text}. <span className="text-ink-2">{o.because}.</span></span></li>)}</ul>;
}
const MARK = { up: ["▲", "raises it"], none: ["●", "counts as usual"], down: ["▼", "lowers it"] } as const;
export function Factors({ items }: { items: Factor[] }) {
  return <ul className="grid gap-x-6 gap-y-1 sm:grid-cols-2">{items.map((f) => <li key={f.key} className="flex gap-2 text-[14px]"><span aria-hidden className={`w-3 shrink-0 text-[9px] leading-[21px] ${f.effect === "up" ? "text-accent" : "text-muted"}`}>{MARK[f.effect][0]}</span><span><span className="text-ink-2">{f.name}: </span>{f.text}<span className="sr-only">, {MARK[f.effect][1]}</span></span></li>)}</ul>;
}

/** The decisions a person can take: real, not real, put aside, ask somebody, add a note, have the place checked regularly. */
export function Decide({ i, onDone, compact }: { i: Insight; onDone: (i: Insight | null) => void; compact?: boolean }) {
  const canEdit = useCanEdit();
  const router = useRouter();
  const [box, setBox] = useState<"none" | "note" | "assign" | "aside">("none");
  const [text, setText] = useState("");
  const [who, setWho] = useState(i.assigned_to || "");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<ApiError | null>(null);
  const [said, setSaid] = useState("");
  const people = useApi<{ items: string[] }>(box === "assign" ? "/api/people" : null);
  if (!canEdit) return null;
  const act = async (what: () => Promise<unknown>, done: string) => {
    setBusy(true); setErr(null);
    try { await what(); setSaid(done); setBox("none"); setText(""); onDone(await api<Insight>(`/api/events/${i.event_id}/insight`)); window.dispatchEvent(new Event("geopulse:notifications")); } catch (e) { setErr(e as ApiError); } finally { setBusy(false); }
  };
  const review = (s: string, done: string) => act(() => api(`/api/events/${i.event_id}`, { method: "PATCH", json: { review_status: s } }), done);
  const decide = (json: object, done: string) => act(() => api(`/api/events/${i.event_id}/decision`, { method: "PUT", json }), done);
  const watch = () => { const [w, s, e, n] = i.bbox, g = 0.004; handOver({ name: `${i.headline}, ${i.where || i.area}`.slice(0, 100), geometry: { type: "Polygon", coordinates: [[[w - g, s - g], [e + g, s - g], [e + g, n + g], [w - g, n + g], [w - g, s - g]]] } }); router.push("/monitoring/"); };
  const quiet = "text-[14px] text-ink-2 hover:text-accent disabled:opacity-50";
  return (
    <div>
      <div className="flex flex-wrap items-center gap-x-3 gap-y-2">
        {i.review !== "confirmed" ? <Button size="sm" disabled={busy} onClick={() => review("confirmed", "Saved as a real change.")}>It is real</Button> : <Button size="sm" disabled={busy} onClick={() => review("pending", "Waits for a check again.")}>Take back “real”</Button>}
        {i.review !== "rejected" && <Button size="sm" disabled={busy} onClick={() => review("rejected", "Saved as not real. It no longer counts.")}>Not real</Button>}
        {i.dismissed ? <button className={quiet} disabled={busy} onClick={() => decide({ dismissed: false }, "Back in the list.")}>Take back into the list</button> : <button className={quiet} disabled={busy} aria-expanded={box === "aside"} onClick={() => setBox(box === "aside" ? "none" : "aside")}>Put aside</button>}
        <button className={quiet} aria-expanded={box === "assign"} onClick={() => setBox(box === "assign" ? "none" : "assign")}>{i.assigned_to ? `Given to ${i.assigned_to}` : "Ask somebody"}</button>
        <button className={quiet} aria-expanded={box === "note"} onClick={() => setBox(box === "note" ? "none" : "note")}>Add a note</button>
        {!compact && <button className={quiet} onClick={watch}>Check this place regularly</button>}
      </div>
      {(box === "note" || box === "aside") && <form className="mt-2 flex gap-2" onSubmit={(e) => { e.preventDefault(); if (box === "aside") decide({ dismissed: true, reason: text }, "Put aside. It stays stored and counts as before."); else if (text.trim()) act(() => api(`/api/events/${i.event_id}`, { method: "PATCH", json: { note: text.trim() } }), "The note stands in the history."); }}>
        <input autoFocus className="input" maxLength={500} aria-label={box === "note" ? "Your note" : "Why, if you like"} placeholder={box === "note" ? "What did you see or learn?" : "Why, if you like"} value={text} onChange={(e) => setText(e.target.value)} /><Button size="sm" variant="primary" disabled={busy || (box === "note" && !text.trim())}>{box === "note" ? "Save" : "Put aside"}</Button></form>}
      {box === "assign" && <div className="mt-2 flex gap-2"><select className="input" aria-label="Who should look at it" value={who} onChange={(e) => setWho(e.target.value)}><option value="">Nobody</option>{people.data?.items.map((n) => <option key={n}>{n}</option>)}</select><Button size="sm" variant="primary" disabled={busy || who === (i.assigned_to || "")} onClick={() => decide({ assign_to: who }, who ? `${who} finds it under Messages.` : "Nobody has to look at it now.")}>Save</Button></div>}
      {said && <p role="status" className="mt-1.5 text-[14px] text-ok">{said}</p>}
      {err && <div className="mt-2"><ErrorPanel error={err} compact /></div>}
    </div>
  );
}

const sentence = (i: Insight) => i.what.replace(`${i.headline}, `, "").replace(/^a/, "A");

function Reasons({ i }: { i: Insight }) {
  return <div className="mt-4 grid gap-x-10 gap-y-6 border-t border-line pt-5 md:grid-cols-2">
    <section><h4 className="mb-2 font-semibold">What shows it</h4><EvidenceList items={i.evidence} /></section>
    <section><h4 className="mb-2 font-semibold">How reliable it is</h4><Reliability parts={i.reliability} /></section>
    <section><h4 className="mb-2 font-semibold">What else it could be</h4><Others items={i.could_also_be} /></section>
    <section><h4 className="mb-2 font-semibold">Why it stands at number {i.rank}</h4><Factors items={i.factors} /></section>
  </div>;
}

/** Two archives of the same spot: sharp pictures for the eye, and the Sentinel pictures in which the change was measured. */
export function FindingPictures({ i }: { i: Insight }) {
  const light = useSpeed() === "light";
  const [from, setFrom] = useState<"sharp" | "sentinel" | null>(null);
  const way = from || (light ? null : "sharp");
  const sentinel = useApi<EventImages>(way === "sentinel" ? `/api/events/${i.event_id}/images` : null);
  const a = sentinel.data?.images[0], b = sentinel.data?.images[sentinel.data.images.length - 1];
  const url = (d: string) => apiUrl(`/api/events/${i.event_id}/image?sensor=${sentinel.data!.sensor}&date=${d}`);
  return (
    <div>
      <div className="mb-2.5"><Segmented label="Pictures" value={way || ("" as "sharp")} onChange={setFrom} options={[{ key: "sharp", label: "High resolution" }, { key: "sentinel", label: "Sentinel, as measured" }]} /></div>
      {!way && <p className="rounded-[6px] border border-dashed border-line-strong p-6 text-[14px] text-ink-2">The lightweight mode loads pictures when you choose one.</p>}
      {way === "sharp" && <SharpView bbox={i.bbox} geometry={i.geometry} began={i.began_after} last={i.last} />}
      {way === "sentinel" && (sentinel.error || (sentinel.data && (!a || !b || a.date === b.date)) ? <p className="text-[14px] text-ink-2">No pair of Sentinel pictures could be read for this place.</p> : !a || !b ? <Loading label="Reading the satellite archive…" /> : <>
        <PictureCompare before={{ url: url(a.date), date: a.date }} after={{ url: url(b.date), date: b.date }} label={i.headline}><Outline geometry={sentinel.data!.geometry} bbox={sentinel.data!.frame.bbox} /></PictureCompare>
        <p className="caption mt-1.5">{sentinel.data!.sensor === "radar" ? "Sentinel-1 radar" : "Sentinel-2"}, one cell is 10 m wide. The outline is what was measured. {fmt(sentinel.data!.frame.side_km, 1)} km across.</p></>)}
    </div>
  );
}

/** The place that stands out most, told at full size: the pictures first, then what was concluded from them. */
function Lead({ i, set }: { i: Insight; set: (i: Insight) => void }) {
  const [open, setOpen] = useState(false);
  return (
    <article aria-label={i.headline}>
      <div className="grid gap-x-10 gap-y-5 lg:grid-cols-[minmax(0,1.15fr)_minmax(0,1fr)]">
        <FindingPictures i={i} />
        <div className="min-w-0 lg:pt-1">
          <p className="flex flex-wrap items-center gap-x-3 gap-y-1 text-[14px] text-ink-2"><span className="inline-flex items-center gap-2"><Pin site={i} size={24} />{i.where || i.area}</span><span className={i.verified ? "text-ok" : "text-muted"}>{i.status}</span></p>
          <h3 className="mt-3 font-serif text-[30px] leading-[1.15] text-ink"><Link href={`/event/?id=${i.event_id}`} className="text-ink no-underline hover:text-accent">{i.headline}</Link></h3>
          <p className="mt-3 max-w-[56ch] text-[16px]">{sentence(i)}</p>
          <p className="mt-2 max-w-[56ch] font-serif text-[18px] leading-[1.45] text-ink-2">{i.why}</p>
          <div className="mt-5"><Reliability parts={i.reliability} brief /></div>
          <div className="mt-5 max-w-[60ch]"><EvidenceList items={i.evidence} /></div>
          <p className="mt-5 max-w-[56ch] text-[15px]"><span className="font-semibold">Next: </span>{i.action.text}</p>
          <div className="mt-5 flex flex-wrap gap-2"><LinkButton href={`/event/?id=${i.event_id}`} variant="primary">Investigate</LinkButton><LinkButton href={`/?event=${i.event_id}`}>On the map</LinkButton><Button variant="ghost" aria-expanded={open} onClick={() => setOpen(!open)}>{open ? "Less" : "All reasons"}</Button></div>
          <div className="mt-5"><Decide i={i} onDone={(n) => n && set({ ...n, rank: i.rank })} compact /></div>
        </div>
      </div>
      {open && <Reasons i={i} />}
    </article>
  );
}

export function InsightCard({ i: first, lead }: { i: Insight; /** shown large, with the sharp pictures */ lead?: boolean }) {
  const [i, setI] = useState(first);
  const [open, setOpen] = useState(false);
  const gone = i.dismissed || i.review === "rejected";
  if (lead) return <div className={gone ? "opacity-60" : ""}><Lead i={i} set={setI} /></div>;
  return (
    <article aria-label={i.headline} className={gone ? "opacity-60" : ""}>
      <div className="grid gap-x-7 gap-y-3 md:grid-cols-[300px_minmax(0,1fr)]">
        <div className="[&>span]:mt-0"><Thumbs id={i.event_id} /></div>
        <div className="min-w-0">
          <p className="flex flex-wrap items-center gap-x-3 text-[14px] text-ink-2"><span className="inline-flex items-center gap-2"><Pin site={i} size={22} />{i.where || i.area}</span><span className={i.verified ? "text-ok" : "text-muted"}>{i.status}</span></p>
          <h3 className="mt-1.5 font-serif text-[22px] leading-tight"><Link href={`/event/?id=${i.event_id}`} className="text-ink no-underline hover:text-accent">{i.headline}</Link></h3>
          <p className="mt-1.5 max-w-[72ch] text-[15px]">{sentence(i)} <span className="text-ink-2">{i.why}</span></p>
          <p className="mt-1.5 max-w-[72ch] text-[15px]"><span className="font-semibold">Next: </span>{i.action.text}</p>
          <div className="mt-3"><Reliability parts={i.reliability} brief /></div>
          <div className="mt-3 flex flex-wrap items-start justify-between gap-x-5 gap-y-2"><Decide i={i} onDone={(n) => n && setI({ ...n, rank: i.rank })} compact /><div className="flex gap-4 text-[14px]"><button className="text-accent" aria-expanded={open} onClick={() => setOpen(!open)}>{open ? "Less" : "Evidence and reasons"}</button><Link href={`/?event=${i.event_id}`} className="no-underline">On the map</Link></div></div>
        </div>
      </div>
      {open && <Reasons i={i} />}
    </article>
  );
}

/** "Look here first": the places that deserve a look, with the reasons. The first one is shown large. `query` carries the filters of the page. */
export function LookFirst({ query = "", start = 4 }: { query?: string; start?: number }) {
  const [show, setShow] = useState<"open" | "assigned" | "dismissed">("open");
  const [n, setN] = useState(start);
  const { data, error, loading, reload } = useApi<Feed>(`/api/insights?show=${show}&limit=${n}${query ? `&${query}` : ""}`);
  return (
    <section aria-label="Look here first">
      <div className="mb-6 flex flex-wrap items-end justify-between gap-x-8 gap-y-3">
        <div><h2 className="text-[24px] font-semibold leading-tight tracking-[-.015em]">Look here first</h2><p className="mt-1 text-ink-2">{data ? show === "open" ? `${fmtInt(data.counts.important)} of ${fmtInt(data.total)} unchecked places stand out. The most important come first.` : `${fmtInt(data.total)} ${data.total === 1 ? "place" : "places"}` : "\u00a0"}</p></div>
        <div role="group" aria-label="Which places" className="flex gap-5">{([["open", "Open"], ["assigned", "Given to me"], ["dismissed", "Put aside"]] as const).map(([k, l]) => <button key={k} aria-pressed={show === k} onClick={() => { setShow(k); setN(start); }} className={`border-b-2 pb-1 ${show === k ? "border-ink font-semibold text-ink" : "border-transparent text-ink-2 hover:text-accent"}`}>{l}</button>)}</div>
      </div>
      {error && <ErrorPanel error={error} onRetry={reload} />}
      {!data && !error && <Loading label="Ranking the stored changes…" />}
      {data && !data.items.length && <p className="border-t border-line py-8 text-ink-2">{show === "open" ? "No unchecked change matches. Scan an area on the map, or remove a filter." : show === "assigned" ? "Nobody asked you to look at a change." : "No change was put aside."}</p>}
      {data && <ol className={loading ? "opacity-70" : ""}>{data.items.map((i, k) => <li key={i.event_id} className={k ? "mt-8 border-t border-line pt-8" : ""}><InsightCard i={i} lead={!k && show === "open"} /></li>)}</ol>}
      {data && data.items.length > 0 && <div className="mt-8 flex flex-wrap items-center gap-2 border-t border-line pt-4">{data.total > data.items.length && n < 25 && <Button disabled={loading} onClick={() => setN(Math.min(25, n + 5))}>Show 5 more</Button>}<LinkButton variant="ghost" href={`/events/?review=pending&sort=priority${query ? `&${query}` : ""}`}>All unchecked changes</LinkButton></div>}
    </section>
  );
}
