"use client";
import { useState } from "react";
import Claims, { ClaimSet } from "@/components/Claims";
import Statistics, { Counted } from "@/components/Statistics";
import { Button, ErrorPanel, Field, Loading, Note, PageHeader, Section } from "@/components/ui";
import { api, ApiError } from "@/lib/api";
import { useCanEdit } from "@/lib/auth";
import { fmtDate } from "@/lib/format";
import { useApi } from "@/lib/hooks";
import type { Bbox } from "@/lib/types";
import PlaceSearch from "@/components/PlaceSearch";

type Answer = ClaimSet & { route?: "database" | "evidence"; statistics?: Counted; cached?: boolean; question: string; answered: boolean; message: string | null; vector_search?: string; searched_documents?: number; understood?: { place: string | null; bbox: Bbox | null; start: string | null; end: string | null }; model?: { model: string; seconds: number } };
type Doc = { doc_id: string; title: string; text: string; source: string; url: string | null; date_start: string | null; date_end: string | null; added_by: string | null };

const IDEAS = ["How many changes are there per area?", "Which are the largest changes?", "How many changes were found per year?", "Which kinds of change are most frequent?"];

export default function Ask() {
  const [q, setQ] = useState("");
  const [busy, setBusy] = useState(false);
  const [a, setA] = useState<Answer | null>(null);
  const [err, setErr] = useState<ApiError | null>(null);
  const ask = async (text: string) => {
    if (text.trim().length < 3 || busy) return;
    setBusy(true); setErr(null); setA(null);
    try {
      setA(await api<Answer>("/api/ask", { method: "POST", json: { question: text.trim() } }));
    } catch (x) {
      setErr(x as ApiError);
    } finally {
      setBusy(false);
    }
  };
  const u = a?.understood;
  return (
    <div className="space-y-4">
      <PageHeader title="Ask a question" description="Questions about numbers are counted in the database and answered at once. Other questions are answered by the AI model on this server from stored records only, with the source of every sentence." />
      <Section>
        <form onSubmit={(e) => { e.preventDefault(); ask(q); }} className="space-y-3">
          <Field label="Your question" help="Name a place and a period to narrow the search, for example: What changed in Navi Mumbai since 2023?">
            <textarea className="input" rows={2} maxLength={500} value={q} onChange={(e) => setQ(e.target.value)} />
          </Field>
          <Button variant="primary" type="submit" disabled={busy || q.trim().length < 3}>{busy ? "Reading the evidence…" : "Ask"}</Button>
          {!a && !busy && <p className="flex flex-wrap gap-x-4 gap-y-1 text-[13px]"><span className="text-muted">For example</span>{IDEAS.map((x) => <button key={x} type="button" className="text-accent" onClick={() => { setQ(x); ask(x); }}>{x}</button>)}</p>}
        </form>
        {busy && <Loading label="The local AI model is writing an answer. This can take a minute or two." />}
        {err && <div className="mt-3"><ErrorPanel error={err} compact /></div>}
      </Section>
      {a?.statistics && <Section title={a.question}><Statistics s={a.statistics} /></Section>}
      {a && !a.statistics && (
        <Section title={a.question} description={`Searched ${a.searched_documents} stored records${u?.place ? ` for ${u.place}` : ""}${u?.start || u?.end ? `, ${u.start ? `from ${fmtDate(u.start)}` : ""} ${u.end ? `until ${fmtDate(u.end)}` : ""}` : ""}.${a.vector_search && a.vector_search !== "used" ? ` Note: ${a.vector_search}.` : ""}`}>
          {a.message && <div className="mb-3"><Note tone="warn">{a.message}</Note></div>}
          {a.evidence.length > 0 && <Claims data={a} />}
          {a.model && <p className="caption mt-3">Written by {a.model.model} on this server in {a.model.seconds} s, then checked against the evidence.{a.cached && " The same question was answered before and nothing has changed since."}</p>}
        </Section>
      )}
      <Documents />
    </div>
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
