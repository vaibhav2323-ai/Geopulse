"use client";
// One change told for a decision, and what a person can do with it. Used by the overview, the register, the map and the page of a change.
import Link from "@/components/Link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { Button, ErrorPanel, LinkButton, Loading } from "@/components/ui";
import { api, ApiError } from "@/lib/api";
import { useCanEdit } from "@/lib/auth";
import { handOver } from "@/lib/explore";
import { fmtInt } from "@/lib/format";
import { useApi } from "@/lib/hooks";
import { Evidence, Factor, Feed, Insight, Part, STATEMENT } from "@/lib/insights";
import { Pin, Thumbs } from "./explore/Sites";

const N = { weak: 1, fair: 2, strong: 3 };
/** Three steps and a word, so that nothing depends on colour. */
export const Steps = ({ n }: { n: 1 | 2 | 3 }) => <span aria-hidden className="inline-flex gap-[2px]">{[1, 2, 3].map((i) => <span key={i} className={`h-[7px] w-3 rounded-[1px] ${i <= n ? "bg-ink" : "bg-line-strong"}`} />)}</span>;

export function Reliability({ parts, brief }: { parts: Part[]; brief?: boolean }) {
  if (brief) return <ul className="flex flex-wrap gap-x-4 gap-y-1 text-[12.5px]">{parts.map((p) => <li key={p.key} title={p.text} className="inline-flex items-center gap-1.5"><span className="text-ink-2">{{ detection: "Signal", pictures: "Pictures", meaning: "Meaning" }[p.key]}</span><Steps n={N[p.level] as 1} /><span className="font-medium">{p.word.toLowerCase()}</span></li>)}</ul>;
  return <dl className="divide-y divide-line">{parts.map((p) => <div key={p.key} className="grid grid-cols-[1fr_auto] gap-x-3 py-2 first:pt-0"><dt className="text-[13px] font-medium">{p.name}</dt><dd className="inline-flex items-center gap-1.5 text-[12.5px] font-semibold"><Steps n={N[p.level] as 1} />{p.word}</dd><dd className="col-span-2 text-[12.5px] text-ink-2">{p.text}.</dd></div>)}</dl>;
}

export const Kind = ({ type }: { type: Evidence["type"] | "possible" }) => <span title={STATEMENT[type].text} className={`inline-block w-[68px] shrink-0 rounded-[3px] px-1.5 py-px text-center text-[11.5px] font-medium ${type === "model" || type === "possible" ? "border border-dashed border-line-strong text-ink-2" : type === "human" ? "bg-ok-wash text-ok" : "bg-wash text-ink-2"}`}>{STATEMENT[type].name}</span>;

export function EvidenceList({ items }: { items: Evidence[] }) {
  return <ul className="space-y-2">{items.map((e, i) => <li key={i} className="flex gap-2.5 text-[13px]"><Kind type={e.type} /><span className="min-w-0">{e.text}</span></li>)}</ul>;
}
export function Others({ items }: { items: Insight["could_also_be"] }) {
  if (!items.length) return <p className="text-[13px] text-ink-2">Nothing in the stored data speaks for another explanation. That does not rule one out.</p>;
  return <ul className="space-y-2">{items.map((o) => <li key={o.text} className="flex gap-2.5 text-[13px]"><Kind type="possible" /><span>{o.text}. <span className="text-ink-2">{o.because}.</span></span></li>)}</ul>;
}
const MARK = { up: ["▲", "raises it"], none: ["●", "counts as usual"], down: ["▼", "lowers it"] } as const;
export function Factors({ items }: { items: Factor[] }) {
  return <ul className="grid gap-x-6 gap-y-1 sm:grid-cols-2">{items.map((f) => <li key={f.key} className="flex gap-2 text-[12.5px]"><span aria-hidden className={`w-3 shrink-0 text-[9px] leading-[19px] ${f.effect === "up" ? "text-accent" : "text-muted"}`}>{MARK[f.effect][0]}</span><span><span className="text-ink-2">{f.name}: </span>{f.text}<span className="sr-only">, {MARK[f.effect][1]}</span></span></li>)}</ul>;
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
  const quiet = "text-[12.5px] text-ink-2 hover:text-accent disabled:opacity-50";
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
      {said && <p role="status" className="mt-1.5 text-[12.5px] text-ok">{said}</p>}
      {err && <div className="mt-2"><ErrorPanel error={err} compact /></div>}
    </div>
  );
}

export function InsightCard({ i: first, open: start = false }: { i: Insight; open?: boolean }) {
  const [i, setI] = useState(first);
  const [open, setOpen] = useState(start);
  const gone = i.dismissed || i.review === "rejected";
  return (
    <article aria-label={i.headline} className={`px-4 py-3.5 ${gone ? "opacity-60" : ""}`}>
      <div className="flex gap-3">
        <Pin site={i} size={24} />
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-baseline justify-between gap-x-3"><h3 className="text-[15px] font-semibold leading-snug"><Link href={`/event/?id=${i.event_id}`} className="text-ink no-underline hover:text-accent">{i.headline}</Link></h3><span className={`text-[12px] ${i.verified ? "font-medium text-ok" : "text-muted"}`}>{i.status}</span></div>
          <p className="text-[13px] text-ink-2">{i.where || i.area}</p>
          <div className="mt-2 grid gap-3 sm:grid-cols-[minmax(0,1fr)_200px]">
            <div className="min-w-0"><p className="text-[13.5px]">{i.what.replace(`${i.headline}, `, "").replace(/^a/, "A")} {i.why}</p>
              <p className="mt-1.5 text-[13.5px]"><span className="font-semibold">Next: </span>{i.action.text}</p></div>
            <div className="[&>span]:mt-0"><Thumbs id={i.event_id} small /></div>
          </div>
          <div className="mt-2.5"><Reliability parts={i.reliability} brief /></div>
          <div className="mt-2.5 flex flex-wrap items-start justify-between gap-x-4 gap-y-2"><Decide i={i} onDone={(n) => n && setI({ ...n, rank: i.rank })} compact /><div className="flex gap-3 text-[12.5px]"><button className="text-accent" aria-expanded={open} onClick={() => setOpen(!open)}>{open ? "Less" : "Evidence and reasons"}</button><Link href={`/?event=${i.event_id}`} className="no-underline">On the map</Link></div></div>
          {open && <div className="mt-3 space-y-4 rounded-[6px] bg-wash p-3.5">
            <section><h4 className="mb-1.5 text-[13px] font-semibold">What shows it</h4><EvidenceList items={i.evidence} /></section>
            <section><h4 className="mb-1.5 text-[13px] font-semibold">How reliable it is</h4><Reliability parts={i.reliability} /></section>
            <section><h4 className="mb-1.5 text-[13px] font-semibold">What else it could be</h4><Others items={i.could_also_be} /></section>
            <section><h4 className="mb-1.5 text-[13px] font-semibold">Why it stands at number {i.rank}</h4><Factors items={i.factors} /></section>
          </div>}
        </div>
      </div>
    </article>
  );
}

/** "Look here first": the places that deserve a look, with the reasons. `query` carries the filters of the page. */
export function LookFirst({ query = "", start = 3 }: { query?: string; start?: number }) {
  const [show, setShow] = useState<"open" | "assigned" | "dismissed">("open");
  const [n, setN] = useState(start);
  const { data, error, loading, reload } = useApi<Feed>(`/api/insights?show=${show}&limit=${n}${query ? `&${query}` : ""}`);
  return (
    <section className="panel" aria-label="Look here first">
      <div className="flex flex-wrap items-end justify-between gap-2 border-b border-line px-4 py-3">
        <div><h2 className="text-[16px] font-semibold">Look here first</h2><p className="text-[12.5px] text-ink-2">{data ? show === "open" ? `${fmtInt(data.counts.important)} of ${fmtInt(data.total)} unchecked places stand out. The most important come first.` : `${fmtInt(data.total)} ${data.total === 1 ? "place" : "places"}` : "\u00a0"}</p></div>
        <div role="group" aria-label="Which places" className="flex gap-3 text-[13px]">{([["open", "Open"], ["assigned", "Given to me"], ["dismissed", "Put aside"]] as const).map(([k, l]) => <button key={k} aria-pressed={show === k} onClick={() => { setShow(k); setN(start); }} className={show === k ? "font-semibold text-ink underline decoration-accent decoration-2 underline-offset-[6px]" : "text-ink-2 hover:text-accent"}>{l}</button>)}</div>
      </div>
      {error && <div className="p-4"><ErrorPanel error={error} onRetry={reload} /></div>}
      {!data && !error && <div className="px-4"><Loading label="Ranking the stored changes…" /></div>}
      {data && !data.items.length && <p className="px-4 py-6 text-[13.5px] text-ink-2">{show === "open" ? "No unchecked change matches. Scan an area on the map, or remove a filter." : show === "assigned" ? "Nobody asked you to look at a change." : "No change was put aside."}</p>}
      {data && <ol className={`divide-y divide-line ${loading ? "opacity-70" : ""}`}>{data.items.map((i) => <li key={i.event_id}><InsightCard i={i} /></li>)}</ol>}
      {data && data.items.length > 0 && <div className="flex flex-wrap items-center justify-between gap-2 border-t border-line px-4 py-2.5 text-[13px]">{data.total > data.items.length && n < 25 ? <button className="text-accent" disabled={loading} onClick={() => setN(Math.min(25, n + 5))}>Show 5 more</button> : <span />}<LinkButton size="sm" variant="ghost" href="/events/?review=pending&sort=priority">All unchecked changes</LinkButton></div>}
    </section>
  );
}
