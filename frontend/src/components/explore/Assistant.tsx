"use client";
// Conversation beside the map. Every line about a tool comes from the backend after the tool ran; nothing is made up here.
import { useCallback, useEffect, useRef, useState } from "react";
import Claims, { ClaimSet } from "@/components/Claims";
import Explanation from "@/components/Explanation";
import AreaAnswer from "./AreaAnswer";
import { Button, ErrorPanel } from "@/components/ui";
import { api, ApiError, apiUrl } from "@/lib/api";
import { AreaOverview, familyColor, Family, FoundEvent, PickedArea, PictureFrame } from "@/lib/explore";
import { fmt, fmtDate } from "@/lib/format";
import type { Bbox, Geometry } from "@/lib/types";

export type MapWish = {
  area?: { name: string; geometry: Geometry; bbox: Bbox; km2: number } | null; filters?: { families: Family[]; from: number | null; to: number | null };
  compare?: { bbox: Bbox; a: string; b: string } | null; event_pictures?: { event_id: string; sensor: string; frame: PictureFrame; before: string; after: string };
  prediction?: { job_id: string; year: number }; boxes?: { name: string; bbox: Bbox }[];
};
type Step = { tool: string; label: string; status: "waiting" | "working" | "running" | "done" | "ask" | "stopped" | "failed"; text?: string; note?: string; counted?: boolean; events?: FoundEvent[]; table?: { columns: string[]; rows: (string | number | null)[][] } | null; map?: MapWish;
  link?: string; files?: { name: string; url: string }[]; claims?: ClaimSet | null; overview?: AreaOverview | null; evidence_only?: { title: string; source: string }[] | null; now?: { progress: number; message: string | null }; refresh?: string };
type Message = { id: number; role: "user" | "assistant"; text: string; status: string; doc: { steps?: Step[] } };
type Thread = { thread_id: string; title: string; messages: Message[]; busy: boolean };

const KEY = "geopulse.chat";
const IDEAS_AREA = ["Show building changes here since 2020", "Which part changed most?", "Compare this area with 2021", "Predict growth for the next 3 years", "Make a report"];
const IDEAS = ["Show building changes in Jammu since 2020", "Which areas are growing fastest?", "Show satellite pictures of Dubai from 2018 and 2026"];
const MARK: Record<Step["status"], { sign: string; tone: string; word: string }> = {
  waiting: { sign: "○", tone: "text-muted", word: "waiting" }, working: { sign: "…", tone: "text-accent", word: "working" }, running: { sign: "…", tone: "text-accent", word: "running in the background" },
  done: { sign: "✓", tone: "text-ok", word: "done" }, ask: { sign: "?", tone: "text-warn", word: "waits for your answer" }, stopped: { sign: "–", tone: "text-muted", word: "not done" }, failed: { sign: "!", tone: "text-bad", word: "failed" },
};

export default function Assistant({ area, eventId, years, view, onWish, onEvent, onChanged }: { years?: [number, number] | null; area: PickedArea | null; eventId: string | null; view: Bbox | null; onWish: (w: MapWish) => void; onEvent: (id: string) => void; onChanged: () => void }) {
  const [thread, setThread] = useState<Thread | null>(null);
  const [text, setText] = useState("");
  const [err, setErr] = useState<ApiError | null>(null);
  const [sending, setSending] = useState<string | null>(null);
  const [olds, setOlds] = useState<{ thread_id: string; title: string; updated_at: string }[] | null>(null);
  const end = useRef<HTMLDivElement>(null);
  const seen = useRef(new Set<string>());      // map changes already shown, so that a reload does not move the map again
  const wish = useRef({ onWish, onChanged });
  useEffect(() => { wish.current = { onWish, onChanged }; });

  const take = useCallback((t: Thread, quiet = false) => {
    setThread(t);
    window.localStorage.setItem(KEY, t.thread_id);
    for (const m of t.messages) (m.doc.steps || []).forEach((s, i) => {
      const k = `${m.id}.${i}.${s.status}`;
      if (["done", "running", "ask"].includes(s.status) && !seen.current.has(k)) {
        seen.current.add(k);
        if (quiet) return;
        if (s.map) wish.current.onWish(s.map);
        if (s.refresh) wish.current.onChanged();
      }
    });
  }, []);
  const load = useCallback((id: string, quiet = false) => api<Thread>(`/api/assistant/threads/${id}`).then((t) => take(t, quiet)), [take]);
  useEffect(() => {
    const id = window.localStorage.getItem(KEY);
    if (id) load(id, true).catch(() => window.localStorage.removeItem(KEY));
  }, [load]);
  const fast = thread?.messages.some((m) => m.status === "working");
  useEffect(() => {
    if (!thread?.busy) return;
    const t = setTimeout(() => load(thread.thread_id).catch(setErr), fast ? 700 : 3000);
    return () => clearTimeout(t);
  }, [thread, fast, load]);
  const count = thread?.messages.length || 0;
  const stage = thread?.messages.slice(-1)[0]?.doc.steps?.map((s) => s.status).join() || "";
  useEffect(() => { end.current?.scrollIntoView({ block: "end" }); }, [count, sending, stage]);

  const send = async (q: string) => {
    const s = q.trim();
    if (!s || sending) return;
    const m = thread?.messages[thread.messages.length - 1], open = m?.doc.steps?.findIndex((x) => x.status === "ask") ?? -1;
    if (m && open >= 0 && /^(yes|yes please|y|ok|okay|sure|no|n|nope)[.!]?$/i.test(s)) { setText(""); answer(m.id, open, !/^n/i.test(s)); return; }        // typed instead of pressed
    setErr(null); setSending(s); setText("");
    try {
      const r = await api<{ thread_id: string }>("/api/assistant/messages", { method: "POST", json: { text: s, thread_id: thread?.thread_id, area: area ? { geometry: area.geometry } : undefined, area_name: area?.name, event_id: eventId, view, years } });
      await load(r.thread_id);
    } catch (e) { setErr(e as ApiError); setText(s); } finally { setSending(null); }
  };
  const answer = async (message_id: number, step: number, yes: boolean) => {
    setErr(null);
    try { await api(`/api/assistant/threads/${thread!.thread_id}/confirm`, { method: "POST", json: { message_id, step, yes } }); await load(thread!.thread_id); } catch (e) { setErr(e as ApiError); }
  };
  const fresh = () => { window.localStorage.removeItem(KEY); setThread(null); setOlds(null); };
  const chosen = eventId ? "the open change" : area ? area.name : null;

  return (
    <div className="flex h-full flex-col">
      <div className="flex-1 overflow-y-auto overscroll-contain px-4 py-3">
        <div className="mb-3 flex items-center gap-4 text-[13.5px]">
          {!!count && <button className="text-accent" onClick={fresh}>New conversation</button>}
          <button className="text-accent" aria-expanded={!!olds} onClick={() => (olds ? setOlds(null) : api<typeof olds>("/api/assistant/threads").then(setOlds).catch(setErr))}>Earlier conversations</button>
        </div>
        {olds && <ul className="mb-4 border-y border-line">{olds.length === 0 && <li className="caption py-2">None yet.</li>}{olds.map((o) => <li key={o.thread_id} className="flex items-center justify-between gap-2 border-b border-line py-1.5 text-[14px] last:border-0"><button className="min-w-0 truncate text-left hover:text-accent" onClick={() => { setOlds(null); load(o.thread_id, true).catch(setErr); }}>{o.title}</button><button className="caption shrink-0 hover:text-bad" aria-label={`Delete the conversation ${o.title}`} onClick={() => api(`/api/assistant/threads/${o.thread_id}`, { method: "DELETE" }).then(() => { setOlds((v) => v?.filter((x) => x.thread_id !== o.thread_id) || null); if (thread?.thread_id === o.thread_id) fresh(); }).catch(setErr)}>Delete</button></li>)}</ul>}
        {!count && !sending && <div>
          <p className="text-[15px] text-ink-2">Say what you want to see or do. I run the tools of GeoPulse for you and show each step.</p>
          <ul className="mt-3 border-t border-line">{(chosen ? IDEAS_AREA : IDEAS).map((x) => <li key={x} className="border-b border-line"><button className="w-full py-2 text-left text-[14.5px] text-accent hover:bg-wash" onClick={() => send(x)}>{x}</button></li>)}</ul>
        </div>}
        <ol className="space-y-4">
          {thread?.messages.map((m) => m.role === "user"
            ? <li key={m.id} className="ml-10 w-fit max-w-[calc(100%-40px)] justify-self-end rounded-[10px] bg-accent-wash px-3 py-1.5 text-[15px]">{m.text}</li>
            : <li key={m.id} className="space-y-3" aria-live="polite">
              {m.status === "working" && !m.doc.steps?.length && <Waiting />}
              {m.text && <p className="text-[15px]">{m.text}</p>}
              {m.doc.steps?.map((s, i) => <StepView key={i} s={s} onEvent={onEvent} onShow={() => s.map && onWish(s.map)} onAnswer={(yes) => answer(m.id, i, yes)} />)}
            </li>)}
          {sending && <li className="ml-10 w-fit rounded-[10px] bg-accent-wash px-3 py-1.5 text-[15px]">{sending}</li>}
        </ol>
        <div className="mt-3"><ErrorPanel error={err} compact /></div>
        <div ref={end} />
      </div>
      <form className="border-t border-line p-3" onSubmit={(e) => { e.preventDefault(); send(text); }}>
        {chosen && <p className="caption mb-1.5">“Here” means {chosen}.</p>}
        <div className="flex gap-2">
          <input className="input" aria-label="Your request" value={text} maxLength={500} placeholder="Ask, or tell me what to do" onChange={(e) => setText(e.target.value)} />
          <Button variant="primary" type="submit" disabled={!text.trim() || !!sending || fast}>Send</Button>
        </div>
      </form>
    </div>
  );
}

/** A long wait is explained, so that nobody thinks the page is stuck. */
function Waiting() {
  const [sec, setSec] = useState(0);
  useEffect(() => { const t = setInterval(() => setSec((n) => n + 1), 1000); return () => clearInterval(t); }, []);
  return <p className="caption" role="status">{sec < 6 ? "Reading your request…" : sec < 60 ? "The AI is reading your request. On a server without a graphics card this can take up to a minute." : "This takes longer than usual. If the AI does not answer, I will say so and show what is stored."}</p>;
}

function StepView({ s, onEvent, onShow, onAnswer }: { s: Step; onEvent: (id: string) => void; onShow: () => void; onAnswer: (yes: boolean) => void }) {
  const k = MARK[s.status];
  const [all, setAll] = useState(false);
  const rows = s.events || [];
  const spin = s.status === "working" || s.status === "running";
  return (
    <div className="text-[15px]">
      <p className="mb-1 flex items-center gap-1.5 text-[13px] text-ink-2">{spin ? <span aria-hidden className="inline-block h-3 w-3 animate-spin rounded-full border-2 border-line-strong border-t-accent" /> : <span aria-hidden className={`w-3 text-center font-semibold ${k.tone}`}>{k.sign}</span>}{s.label}<span className="text-muted">{k.word}</span></p>
      {s.text && <p>{s.text}</p>}
      {s.now && <div className="mt-1.5"><div className="flex justify-between gap-2 text-[13.5px] text-ink-2"><span>{s.now.message}</span><span className="num">{Math.round(s.now.progress * 100)} %</span></div><div className="mt-1 h-1.5 bg-line"><div className="h-full bg-accent" style={{ width: `${Math.max(2, s.now.progress * 100)}%` }} /></div></div>}
      {s.status === "ask" && <div className="mt-2 flex gap-2"><Button size="sm" variant="primary" onClick={() => onAnswer(true)}>Yes, start</Button><Button size="sm" onClick={() => onAnswer(false)}>No</Button></div>}
      {rows.length > 0 && <ul className="mt-2 border-t border-line">{rows.slice(0, all ? 12 : 4).map((e) => <li key={e.event_id} className="border-b border-line"><button onClick={() => onEvent(e.event_id)} className="flex w-full items-start gap-2 py-1.5 text-left text-[14px] hover:bg-wash"><span aria-hidden className="mt-[6px] h-2 w-2 shrink-0 rounded-full" style={{ background: familyColor(e.family) }} /><span>{e.name}<span className="caption block">{e.place ? `${e.place}, ` : ""}{fmt(e.area_ha, 1)} ha, {fmtDate(e.first)}</span></span></button></li>)}</ul>}
      {rows.length > 4 && <button className="mt-1 text-[13.5px] text-accent" onClick={() => setAll(!all)}>{all ? "Show fewer" : `Show ${rows.length - 4} more`}</button>}
      {s.table && <div className="mt-2 overflow-x-auto"><table className="w-full text-[13.5px]"><thead><tr>{s.table.columns.map((c, i) => <th key={c} className={`border-b border-line-strong py-1 pr-2 font-semibold ${i ? "text-right" : "text-left"}`}>{c}</th>)}</tr></thead><tbody>{s.table.rows.map((r, i) => <tr key={i}>{r.map((v, j) => <td key={j} className={`border-b border-line py-1 pr-2 align-top ${typeof v === "number" ? "num text-right" : j ? "text-right" : ""}`}>{typeof v === "number" ? (s.table!.columns[j] === "Year" ? v : v.toLocaleString("en-GB")) : v ?? "—"}</td>)}</tr>)}</tbody></table></div>}
      {s.note && <p className="caption mt-1.5">{s.note}</p>}
      {s.overview && <div className="mt-2"><AreaAnswer o={s.overview} onSelect={onEvent} /></div>}
      {s.claims && (s.overview ? <div className="mt-3"><Explanation data={s.claims} /><details className="mt-3"><summary className="text-[14px] text-accent">Technical details</summary><div className="mt-2"><Claims data={s.claims} /></div></details></div> : <div className="mt-3"><Claims data={s.claims} /></div>)}
      {s.evidence_only && <details className="mt-2 text-[13.5px]"><summary className="text-accent">Records that were read</summary><ul className="mt-1 list-disc space-y-1 pl-4 text-ink-2">{s.evidence_only.map((e, i) => <li key={i}>{e.title} <span className="text-muted">{e.source}</span></li>)}</ul></details>}
      {(s.files || s.link || (s.map && s.status !== "ask" && (s.map.compare || s.map.prediction || s.map.boxes || s.map.event_pictures))) && <div className="mt-2 flex flex-wrap gap-x-4 gap-y-1 text-[14px]">
        {s.files?.filter((f) => f.name !== "report.json").map((f) => <a key={f.name} href={apiUrl(f.url) + (f.name.endsWith("pdf") ? "?download=true" : "")} target="_blank" rel="noreferrer">{f.name.endsWith("pdf") ? "Download the PDF" : "Open the report"}</a>)}
        {s.link && <a href={s.link}>Open the full page</a>}
        {s.map && (s.map.compare || s.map.prediction || s.map.boxes || s.map.event_pictures) && <button className="text-accent" onClick={onShow}>Show on the map</button>}
      </div>}
    </div>
  );
}
