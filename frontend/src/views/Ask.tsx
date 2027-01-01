"use client";
import { useRouter, useSearchParams } from "next/navigation";
import { useState } from "react";
import Claims, { ClaimSet } from "@/components/Claims";
import Explanation from "@/components/Explanation";
import AreaAnswer from "@/components/explore/AreaAnswer";
import type { AreaOverview } from "@/lib/explore";
import JobProgress from "@/components/JobProgress";
import Statistics, { Counted } from "@/components/Statistics";
import Assistant from "@/components/explore/Assistant";
import { Button, ErrorPanel, Field, Loading, Note, PageHeader, Section } from "@/components/ui";
import { api, ApiError } from "@/lib/api";
import { useCanEdit } from "@/lib/auth";
import { fmtDate, fmtDateTime } from "@/lib/format";
import { useApi, usePoll } from "@/lib/hooks";
import type { Bbox } from "@/lib/types";
import PlaceSearch from "@/components/PlaceSearch";

type Answer = ClaimSet & { overview?: AreaOverview; route?: "database" | "evidence"; statistics?: Counted; cached?: boolean; partial?: boolean; error?: string; question: string; answered: boolean; message: string | null; vector_search?: string; searched_documents?: number; understood?: { place: string | null; bbox: Bbox | null; start: string | null; end: string | null }; model?: { model: string; seconds: number } };
type Asked = { report_id: string; question: string; status: string; job_id: string; created_at: string; doc: Partial<Answer>; job: { message: string | null } | null };
type Doc = { doc_id: string; title: string; text: string; source: string; url: string | null; date_start: string | null; date_end: string | null; added_by: string | null };

const IDEAS = ["What changed in Jammu since 2021?", "Where are new buildings in Jammu?", "How many changes are there per area?", "What were the largest construction changes during the last three years?"];

/** Every conversation has its own address, so an answer stays when you leave the page, go back or reload. Answers of older versions open under their old address. */
export default function Ask() {
  const params = useSearchParams(), id = params.get("id"), q = params.get("q");
  const router = useRouter();
  const talks = useApi<{ thread_id: string; title: string; updated_at: string }[]>("/api/assistant/threads");
  const old = useApi<{ items: { report_id: string; question: string; status: string; created_at: string }[] }>("/api/ask/history");
  const [err, setErr] = useState<ApiError | null>(null);
  const [n, setN] = useState(8);
  const [made, setMade] = useState<string | null>(null);        // the conversation that began on this page keeps its component when its address appears
  const [fresh, setFresh] = useState(0);
  const report = !!id && !id.startsWith("CHAT-");
  const all = [...(talks.data || []).map((x) => ({ id: x.thread_id, title: x.title, at: x.updated_at, url: `/api/assistant/threads/${x.thread_id}` })), ...(old.data?.items || []).map((x) => ({ id: x.report_id, title: x.question, at: x.created_at, url: `/api/ask/${x.report_id}` }))].sort((a, b) => (a.at < b.at ? 1 : -1));
  const open = (tid: string | null) => { if (!tid) setMade(null); else if (tid !== id) { setMade(tid); router.replace(`/ask/?id=${tid}`); } talks.reload(); };
  const remove = (x: (typeof all)[number]) => api(x.url, { method: "DELETE" }).then(() => { talks.reload(); old.reload(); if (x.id === id) router.push("/ask/"); }).catch(setErr);
  return (
    <div className="space-y-4">
      <PageHeader title="Ask a question" description="Numbers are counted in the database and come at once. The AI model on this server only adds explanations, and each of its sentences names its source." actions={id ? <Button onClick={() => { setMade(null); setFresh(fresh + 1); router.push("/ask/"); }}>New question</Button> : undefined} />
      <div className="grid gap-6 lg:grid-cols-[minmax(0,1fr)_280px]">
        <div className="min-w-0">{report ? <AnswerView key={id} id={id!} onEnd={old.reload} /> : <Assistant key={id && id !== made ? id : `new-${fresh}`} wide open={id === made ? null : id} first={id ? null : q} ideas={IDEAS} onThread={open} area={null} eventId={params.get("event")} view={null} onWish={() => {}} onChanged={() => {}} onEvent={(e) => router.push(`/event/?id=${e}`)} />}</div>
        <aside className="min-w-0 space-y-4">
          <ErrorPanel error={err} compact />
          {all.length > 0 && <div><h2 className="eyebrow mb-1">Your earlier questions</h2>
            <ul className="divide-y divide-line border-y border-line text-[13px]">{all.slice(0, n).map((x) => <li key={x.id} className="flex items-baseline justify-between gap-2 py-1.5">
              <a className={`min-w-0 truncate ${x.id === id ? "font-semibold" : ""}`} href={`/ask/?id=${x.id}`} title={fmtDateTime(x.at)}>{x.title}</a>
              <button className="caption shrink-0 hover:text-bad" aria-label={`Delete the question ${x.title}`} onClick={() => remove(x)}>Delete</button></li>)}</ul>
            <p className="caption mt-1">Only you can see them.{all.length > n && <> <button className="text-accent" onClick={() => setN(n + 20)}>Show more</button></>}</p></div>}
        </aside>
      </div>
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
      {r.status === "running" && <div className="mt-4"><p className="mb-2 text-[13.5px]">The answer above is complete. The AI model now adds what may explain it.</p><JobProgress id={r.job_id} onDone={() => { reload(); onEnd(); }} /></div>}
      {r.status === "failed" && <div className="mt-4"><Note tone="warn">The AI explanation is missing: {a.error || "the model did not answer"}. The answer above does not depend on it.</Note></div>}
      {a.message && <div className="mt-4"><Note>{a.message}</Note></div>}
      {!a.statistics && <div className="mt-4"><Explanation data={a} /></div>}
      {(a.statistics || !!a.evidence?.length) && <details className="mt-4"><summary className="text-[13.5px] text-accent">Technical details</summary><div className="mt-3">{a.statistics ? <Statistics s={a.statistics} /> : <Claims data={a as ClaimSet} />}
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
        <div className="mb-4 grid gap-3 rounded-[4px] border border-line p-3 md:grid-cols-2">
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
          <li key={d.doc_id} className="flex items-start justify-between gap-3 py-2 text-[13.5px]">
            <div><span className="font-medium">{d.title}</span> <span className="caption">{d.source}{d.date_start ? ` · ${fmtDate(d.date_start)}` : ""}</span><p className="line-clamp-2 text-ink-2">{d.text}</p></div>
            {canEdit && <Button size="sm" variant="ghost" onClick={() => window.confirm(`Delete "${d.title}"?`) && api(`/api/documents/${d.doc_id}`, { method: "DELETE" }).then(reload)}>Delete</Button>}
          </li>
        ))}
      </ul>
    </Section>
  );
}
