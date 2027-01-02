"use client";
// One change told for a decision, and what a person can do with it. Used by the overview, the register, the map and the page of a change.
import { useRouter } from "next/navigation";
import { useState } from "react";
import { Button, ErrorPanel, Loading, Segmented } from "@/components/ui";
import { api, ApiError, apiUrl } from "@/lib/api";
import { useCanEdit } from "@/lib/auth";
import { EventImages, handOver } from "@/lib/explore";
import { fmt, fmtDate } from "@/lib/format";
import { useApi } from "@/lib/hooks";
import { Evidence, Factor, Insight, Part, STATEMENT } from "@/lib/insights";
import { useSpeed } from "@/lib/prefs";
import Outline from "./explore/Outline";
import PictureCompare from "./explore/PictureCompare";
import { platformName, SharpView, Sources } from "./explore/SharpPictures";

const N = { weak: 1, fair: 2, strong: 3 };
/** Three steps and a word, so that nothing depends on colour. */
export const Steps = ({ n }: { n: 1 | 2 | 3 }) => <span aria-hidden className="inline-flex gap-[2px]">{[1, 2, 3].map((i) => <span key={i} className={`h-2 w-3.5 rounded-[1px] ${i <= n ? "bg-ink" : "bg-line-strong"}`} />)}</span>;

export function Reliability({ parts, brief }: { parts: Part[]; brief?: boolean }) {
  if (brief) return <ul className="flex flex-wrap gap-x-5 gap-y-1 text-data">{parts.map((p) => <li key={p.key} title={p.text} className="inline-flex items-center gap-1.5"><span className="text-ink-2">{{ detection: "Signal", pictures: "Pictures", meaning: "Meaning" }[p.key]}</span><Steps n={N[p.level] as 1} /><span className="font-medium">{p.word.toLowerCase()}</span></li>)}</ul>;
  return <dl className="divide-y divide-line">{parts.map((p) => <div key={p.key} className="grid grid-cols-[1fr_auto] gap-x-3 py-3 first:pt-0"><dt className="font-medium">{p.name}</dt><dd className="inline-flex items-center gap-1.5 text-data font-semibold"><Steps n={N[p.level] as 1} />{p.word}</dd><dd className="col-span-2 text-data text-ink-2">{p.text}.</dd></div>)}</dl>;
}

export const Kind = ({ type }: { type: Evidence["type"] | "possible" }) => <span title={STATEMENT[type].text} className={`inline-block w-[84px] shrink-0 self-start rounded-sm px-1.5 py-px text-center text-note font-medium ${type === "model" || type === "possible" ? "border border-dashed border-line-strong text-ink-2" : type === "human" ? "bg-ok-wash text-ok" : "bg-wash text-ink-2"}`}>{STATEMENT[type].name}</span>;

export function EvidenceList({ items }: { items: Evidence[] }) {
  return <ul className="space-y-2">{items.map((e, i) => <li key={i} className="flex gap-2.5 text-data"><Kind type={e.type} /><span className="min-w-0">{e.text}</span></li>)}</ul>;
}
export function Others({ items }: { items: Insight["could_also_be"] }) {
  if (!items.length) return <p className="text-note text-ink-2">Nothing in the stored data speaks for another explanation. That does not rule one out.</p>;
  return <ul className="space-y-2">{items.map((o) => <li key={o.text} className="flex gap-2.5 text-data"><Kind type="possible" /><span>{o.text}. <span className="text-ink-2">{o.because}.</span></span></li>)}</ul>;
}
const MARK = { up: ["▲", "raises it"], none: ["●", "counts as usual"], down: ["▼", "lowers it"] } as const;
export function Factors({ items }: { items: Factor[] }) {
  return <ul className="grid gap-x-6 gap-y-1 sm:grid-cols-2">{items.map((f) => <li key={f.key} className="flex gap-2 text-data"><span aria-hidden className={`w-3 shrink-0 text-glyph leading-[21px] ${f.effect === "up" ? "text-accent" : "text-muted"}`}>{MARK[f.effect][0]}</span><span><span className="text-ink-2">{f.name}: </span>{f.text}<span className="sr-only">, {MARK[f.effect][1]}</span></span></li>)}</ul>;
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
  const quiet = "text-data text-ink-2 hover:text-accent disabled:opacity-50";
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
      {said && <p role="status" className="mt-1.5 text-data text-ok">{said}</p>}
      {err && <div className="mt-2"><ErrorPanel error={err} compact /></div>}
    </div>
  );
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
      <div className="mb-4"><Segmented label="Pictures" value={way || ("" as "sharp")} onChange={setFrom} options={[{ key: "sharp", label: "High resolution" }, { key: "sentinel", label: "Sentinel, as measured" }]} /></div>
      {!way && <p className="rounded-md border border-dashed border-line-strong p-6 text-data text-ink-2">The lightweight mode loads pictures when you choose one.</p>}
      {way === "sharp" && <SharpView bbox={i.bbox} geometry={i.geometry} began={i.began_after} last={i.last} />}
      {way === "sentinel" && (sentinel.error || (sentinel.data && (!a || !b || a.date === b.date)) ? <p className="text-data text-ink-2">No pair of Sentinel pictures could be read for this place.</p> : !a || !b ? <Loading label="Reading the satellite archive…" /> : <>
        <PictureCompare before={{ url: url(a.date), date: a.date }} after={{ url: url(b.date), date: b.date }} label={i.headline}><Outline geometry={sentinel.data!.geometry} bbox={sentinel.data!.frame.bbox} /></PictureCompare>
        <Sources rows={[a, b].map((x) => ({ date: fmtDate(x.date), source: platformName(x.platform, sentinel.data!.sensor), detail: x.cloud_pct === null || x.cloud_pct === undefined ? "10 m per pixel" : `10 m per pixel, ${fmt(x.cloud_pct, 0)} % cloud` }))} />
        <p className="caption mt-1.5">{sentinel.data!.sensor === "radar" ? "Sentinel-1 radar" : "Sentinel-2"}, one cell is 10 m wide. The outline is what was measured. {fmt(sentinel.data!.frame.side_km, 1)} km across.</p></>)}
    </div>
  );
}
