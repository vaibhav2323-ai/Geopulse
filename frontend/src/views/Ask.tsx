"use client";
import { useRouter, useSearchParams } from "next/navigation";
import { useState } from "react";
import Claims, { ClaimSet } from "@/components/Claims";
import Explanation from "@/components/Explanation";
import AreaAnswer from "@/components/explore/AreaAnswer";
import type { AreaOverview } from "@/lib/explore";
import JobProgress from "@/components/JobProgress";
import Statistics, { Counted } from "@/components/Statistics";
import { Button, ErrorPanel, Field, Loading, Note, PageHeader, Section, Status } from "@/components/ui";
import { api, ApiError } from "@/lib/api";
import { useCanEdit } from "@/lib/auth";
import { fmtDate, fmtDateTime } from "@/lib/format";
import { useApi, usePoll } from "@/lib/hooks";
import type { Bbox } from "@/lib/types";
import PlaceSearch from "@/components/PlaceSearch";

type Answer = ClaimSet & { overview?: AreaOverview; route?: "database" | "evidence"; statistics?: Counted; cached?: boolean; partial?: boolean; error?: string; question: string; answered: boolean; message: string | null; vector_search?: string; searched_documents?: number; understood?: { place: string | null; bbox: Bbox | null; start: string | null; end: string | null }; model?: { model: string; seconds: number } };
type Asked = { report_id: string; question: string; status: string; job_id: string; created_at: string; doc: Partial<Answer>; job: { message: string | null } | null };
type Doc = { doc_id: string; title: string; text: string; source: string; url: string | null; date_start: string | null; date_end: string | null; added_by: string | null };

const ideas = (place?: string) => [...(place ? [`What changed in ${place}?`, `Where are new buildings in ${place}?`, `Which places lost vegetation in ${place}?`] : []), "What are the most important changes?", "How many changes are there per area?", "Can I trust these results?"];

/** Every question has its own address, so an answer stays when you leave the page, go back or reload. */
export default function Ask() {
  const id = useSearchParams().get("id");
  const router = useRouter();
  const history = useApi<{ items: { report_id: string; question: string; status: string; created_at: string }[] }>("/api/ask/history");
  const known = useApi<{ items: { name: string }[] }>("/api/areas").data?.items[0]?.name.split(",")[0];
  const [q, setQ] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<ApiError | null>(null);
  const ask = async (text: string) => {
    if (text.trim().length < 3 || busy) return;
    setBusy(true); setErr(null);
    try {
      const r = await api<Asked>("/api/ask/start", { method: "POST", json: { question: text.trim() } });
      router.push(`/ask/?id=${r.report_id}`);
    } catch (x) { setErr(x as ApiError); } finally { setBusy(false); history.reload(); }
  };
  const old = history.data?.items.filter((x) => x.report_id !== id) || [];
  return (
    <div className="space-y-4">
      <PageHeader title="Ask a question" description="Name a place, and the short answer comes at once: what changed there, which places matter, how sure it is and what to do next. The AI model on this server then adds what may explain it." />
      <Section>
        <form onSubmit={(e) => { e.preventDefault(); ask(q); }} className="space-y-3">
          <Field label="Your question" help="Name a place and a period to narrow the search, for example: What changed in Navi Mumbai since 2023?">
            <textarea className="input" rows={2} maxLength={500} value={q} onChange={(e) => setQ(e.target.value)} onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); ask(q); } }} />
          </Field>
          <Button variant="primary" type="submit" disabled={busy || q.trim().length < 3}>{busy ? "Sending…" : "Ask"}</Button>
          {!id && !busy && <p className="flex flex-wrap gap-x-4 gap-y-1 text-[14px]"><span className="text-muted">For example</span>{ideas(known).map((x) => <button key={x} type="button" className="text-left text-accent" onClick={() => { setQ(x); ask(x); }}>{x}</button>)}</p>}
        </form>
        {err && <div className="mt-3"><ErrorPanel error={err} compact /></div>}
      </Section>
      {id && <AnswerView key={id} id={id} onEnd={history.reload} />}
      {old.length > 0 && <Section title="Your earlier questions" description="Only you can see them.">
        <ul className="divide-y divide-line text-[14.5px]">{old.map((x) => <li key={x.report_id} className="flex items-center justify-between gap-3 py-1.5">
          <a className="min-w-0 truncate" href={`/ask/?id=${x.report_id}`}>{x.question}</a>
          <span className="flex shrink-0 items-center gap-3">{x.status !== "succeeded" && <Status value={x.status} />}<span className="caption">{fmtDateTime(x.created_at)}</span><button className="caption hover:text-bad" aria-label={`Delete the question ${x.question}`} onClick={() => api(`/api/ask/${x.report_id}`, { method: "DELETE" }).then(history.reload).catch(setErr)}>Delete</button></span>
        </li>)}</ul>
      </Section>}
      <Documents />
    </div>
  );
}

function AnswerView({ id, onEnd }: { id: string; onEnd: () => void }) {
  const { data: r, error, reload } = usePoll<Asked>(`/api/ask/${id}`, (x) => x?.status === "running", 1200);
  if (error) return <ErrorPanel error={error} onRetry={reload} />;
  if (!r) return <Loading />;
  const a = r.doc, u = a.understood, written = (["observations", "predictions", "interpretations"] as const).some((k) => a[k]?.length);
  if (a.overview) return (
    <Section title={r.question}>
      <AreaAnswer o={a.overview} wide />
      {r.status === "running" && <div className="mt-4"><p className="mb-2 text-[14.5px]">The answer above is complete. The AI model now adds what may explain it.</p><JobProgress id={r.job_id} onDone={() => { reload(); onEnd(); }} /></div>}
      {r.status === "failed" && <div className="mt-4"><Note tone="warn">The AI explanation is missing: {a.error || "the model did not answer"}. The answer above does not depend on it.</Note></div>}
      {a.message && <div className="mt-4"><Note>{a.message}</Note></div>}
      {!a.statistics && <div className="mt-4"><Explanation data={a} /></div>}
      {(a.statistics || !!a.evidence?.length) && <details className="mt-4"><summary className="text-[14.5px] text-accent">Technical details</summary><div className="mt-3">{a.statistics ? <Statistics s={a.statistics} /> : <Claims data={a as ClaimSet} />}
        {a.model && <p className="caption mt-3">The explanation was written by {a.model.model} on this server in {a.model.seconds} s, then checked against the evidence.</p>}</div></details>}
    </Section>
  );
  if (a.statistics) return <Section title={r.question}><Statistics s={a.statistics} /></Section>;
  return (
    <Section title={r.question} description={a.searched_documents ? `Searched ${a.searched_documents} stored records${u?.place ? ` for ${u.place}` : ""}${u?.start || u?.end ? `, ${u.start ? `from ${fmtDate(u.start)}` : ""} ${u.end ? `until ${fmtDate(u.end)}` : ""}` : ""}.${a.vector_search && a.vector_search !== "used" ? ` Note: ${a.vector_search}.` : ""}` : undefined}>
      {r.status === "running" && <div className="mb-4"><JobProgress id={r.job_id} onDone={() => { reload(); onEnd(); }} /></div>}
      {r.status === "failed" && <ErrorPanel compact error={new ApiError(500, { code: "failed", message: a.error || "The question could not be answered.", hint: "Ask it again in a moment." })} />}
      {r.status === "cancelled" && <Note>This question was cancelled.</Note>}
      {a.message && <div className="mb-3"><Note tone="warn">{a.message}</Note></div>}
      {r.status === "running" && !!a.evidence?.length && <p className="caption mb-2">{written ? "Each statement is already checked against its sources. More may follow." : "These records fit your question. The AI model is reading them now."}</p>}
      {!!a.evidence?.length && <Claims data={a as ClaimSet} />}
      {a.model && <p className="caption mt-3">Written by {a.model.model} on this server in {a.model.seconds} s, then checked against the evidence.{a.cached && " The same question was answered before and nothing has changed since."}</p>}
    </Section>
  );
}

function Documents() {
  const { data, error, reload } = useApi<{ items: Doc[]; documents: Record<string, number>; without_vector: number }>("/api/documents");
  const canEdit = useCanEdit();
  const [open, setOpen] = useState(false);
  const [f, setF] = useState({ title: "", source: "", url: "", start: "", end: "", text: "" });
  const [place, setPlace] = useState<{ label: string; bbox: Bbox } | null>(null);
  const [err, setErr] = useState<ApiError | null>(null);
  const [busy, setBusy] = useState(false);
  const set = (k: keyof typeof f) => (e: { target: { value: string } }) => setF({ ...f, [k]: e.target.value });
  const save = async () => {
    setBusy(true); setErr(null);
    try {
      await api("/api/documents", { method: "POST", json: { ...f, url: f.url || null, start: f.start || null, end: f.end || null, bbox: place?.bbox || null } });
      setF({ title: "", source: "", url: "", start: "", end: "", text: "" }); setPlace(null); setOpen(false); reload();
    } catch (x) { setErr(x as ApiError); } finally { setBusy(false); }
  };
  return (
    <Section title="Documents you added" description={data ? `The search also covers ${data.documents.event || 0} events, ${data.documents.analysis || 0} analyses, ${data.documents.prediction || 0} predictions and ${data.documents.method || 0} method notes.` : undefined}
      actions={canEdit ? <Button size="sm" onClick={() => setOpen(!open)}>{open ? "Close" : "Add a document"}</Button> : undefined}>
      <ErrorPanel error={error} compact />
      {open && (
        <div className="mb-4 grid gap-3 rounded-[6px] border border-line p-3 md:grid-cols-2">
          <Field label="Title"><input className="input" value={f.title} onChange={set("title")} maxLength={200} /></Field>
          <Field label="Source" help="Who published it, for example a newspaper or a city plan."><input className="input" value={f.source} onChange={set("source")} maxLength={300} /></Field>
          <Field label="Web address (optional)"><input className="input" type="url" value={f.url} onChange={set("url")} placeholder="https://" /></Field>
          <div><PlaceSearch label="Place it is about (optional)" onPick={setPlace} />{place && <p className="caption mt-1">{place.label}</p>}</div>
          <Field label="Valid from (optional)"><input className="input" type="date" value={f.start} onChange={set("start")} /></Field>
          <Field label="Valid until (optional)"><input className="input" type="date" value={f.end} onChange={set("end")} /></Field>
          <div className="md:col-span-2"><Field label="Text" help="20 to 20,000 characters."><textarea className="input" rows={5} value={f.text} onChange={set("text")} maxLength={20000} /></Field></div>
          <div><Button variant="primary" onClick={save} disabled={busy || f.title.length < 3 || f.source.length < 3 || f.text.length < 20}>Save document</Button></div>
          <ErrorPanel error={err} compact />
        </div>
      )}
      {data?.items.length === 0 && <p className="caption">None yet. Add news, plans or reports so that answers can cite them.</p>}
      <ul className="divide-y divide-line">
        {data?.items.map((d) => (
          <li key={d.doc_id} className="flex items-start justify-between gap-3 py-2 text-[14.5px]">
            <div><span className="font-medium">{d.title}</span> <span className="caption">{d.source}{d.date_start ? ` · ${fmtDate(d.date_start)}` : ""}</span><p className="line-clamp-2 text-ink-2">{d.text}</p></div>
            {canEdit && <Button size="sm" variant="ghost" onClick={() => window.confirm(`Delete "${d.title}"?`) && api(`/api/documents/${d.doc_id}`, { method: "DELETE" }).then(reload)}>Delete</Button>}
          </li>
        ))}
      </ul>
    </Section>
  );
}
