"use client";
import { useState } from "react";
import JobProgress from "./JobProgress";
import { Button, ErrorPanel } from "./ui";
import { api, ApiError, apiUrl } from "@/lib/api";
import { useApi } from "@/lib/hooks";
import type { Geometry } from "@/lib/types";

const KINDS = [
  { key: "area", label: "Study area", text: "What changed, where it gathers, which places matter and how sure it is." },
  { key: "temporal", label: "Changes over time", text: "What each pair of images found, and what lasted or came back." },
  { key: "environment", label: "Environment", text: "Plants and water: gains against losses, with yearly land-cover maps." },
  { key: "urban", label: "Urban development", text: "Signs of new building, where they group, and mapped built-up land." },
  { key: "short", label: "Short report", text: "Two to four pages with the main places." },
] as const;
type Kind = (typeof KINDS)[number]["key"];
type Made = { job_id: string; report_id: string; ready: boolean };
type Ai = { language?: { ready: boolean; model: string | null; hosted?: { provider: string; may_learn_from_data?: boolean } | null } };

/** Makes a report on an area or, with `eventId`, on one change. The result is a web page and a PDF. */
export default function ReportMaker({ name, geometry, eventId, blocked, onDone }: { name?: string; geometry?: Geometry; eventId?: string; /** Why no report can be made now. */ blocked?: string; onDone?: () => void }) {
  const ai = useApi<Ai>("/api/ai/status").data?.language;
  const [kind, setKind] = useState<Kind>("area");
  const [withAi, setWithAi] = useState(false);
  const [made, setMade] = useState<Made | null>(null);
  const [err, setErr] = useState<ApiError | null>(null);
  const [busy, setBusy] = useState(false);
  const start = async () => {
    setErr(null); setBusy(true);
    const json = eventId ? { ai: withAi } : { name, geometry, type: kind, ai: withAi && kind !== "short" };
    try { setMade({ ...(await api<Omit<Made, "ready">>(eventId ? `/api/events/${eventId}/report` : "/api/actions/report", { method: "POST", json })), ready: false }); } catch (e) { setErr(e as ApiError); } finally { setBusy(false); }
  };
  return (
    <div>
      {!eventId && <div role="radiogroup" aria-label="Kind of report" className="grid gap-1.5 [grid-template-columns:repeat(auto-fit,minmax(190px,1fr))]">{KINDS.map((k) => (
        <button key={k.key} role="radio" aria-checked={kind === k.key} onClick={() => setKind(k.key)} className={`rounded-[8px] border px-3 py-2 text-left ${kind === k.key ? "border-accent bg-accent-wash shadow-[inset_0_0_0_1px_var(--color-accent)]" : "border-line-strong bg-white hover:bg-wash"}`}>
          <span className="block text-[14.5px] font-semibold">{k.label}</span><span className="block text-[13px] leading-snug text-ink-2">{k.text}</span></button>))}</div>}
      {ai?.ready && (eventId || kind !== "short") && <label className="mt-2.5 flex items-start gap-2 text-[14px]"><input type="checkbox" className="mt-[3px]" checked={withAi} onChange={(e) => setWithAi(e.target.checked)} /><span>Add a discussion by the AI model
        <span className="caption block">It is marked as AI text and checked against the counted results.{ai.hosted ? ` The results, with place names, are sent to ${ai.hosted.provider}${ai.hosted.may_learn_from_data ? ", which may use them to improve its products" : ""}.` : " It runs on this server."}</span></span></label>}
      <div className="mt-3"><Button variant={eventId ? "secondary" : "primary"} size="sm" disabled={busy || !!blocked || (!eventId && !geometry) || (!!made && !made.ready)} title={blocked} onClick={start}>{busy ? "Starting…" : "Make the report"}</Button>{blocked && <p className="caption mt-1.5">{blocked}</p>}</div>
      {made && !made.ready && <div className="mt-3"><JobProgress id={made.job_id} onDone={(j) => { setMade(j.status === "succeeded" ? { ...made, ready: true } : null); onDone?.(); }} /></div>}
      {made?.ready && <p className="mt-3 text-[14.5px]" role="status">The report is ready. <a href={apiUrl(`/api/area-reports/${made.report_id}/report.html`)} target="_blank" rel="noreferrer">Open it</a> or <a href={apiUrl(`/api/area-reports/${made.report_id}/report.pdf?download=true`)}>download the PDF</a>.</p>}
      <div className="mt-2"><ErrorPanel error={err} compact /></div>
    </div>
  );
}
