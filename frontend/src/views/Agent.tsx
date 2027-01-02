"use client";
import Link from "@/components/Link";
import { useRouter, useSearchParams } from "next/navigation";
import { useState } from "react";
import AreaChooser, { Area } from "@/components/AreaChooser";
import Claims, { ClaimSet } from "@/components/Claims";
import Explanation from "@/components/Explanation";
import AreaAnswer, { Sureness } from "@/components/explore/AreaAnswer";
import { Thumbs } from "@/components/explore/Sites";
import type { AreaOverview, LookAt } from "@/lib/explore";
import JobProgress, { isActive } from "@/components/JobProgress";
import { Button, Empty, ErrorPanel, Field, LinkButton, Loading, Note, PageHeader, Section, Status } from "@/components/ui";
import { api, ApiError } from "@/lib/api";
import { useCanEdit } from "@/lib/auth";
import { fmtDateTime, humanize } from "@/lib/format";
import { useApi, usePoll } from "@/lib/hooks";

type Step = { n: number; action: string; arguments: Record<string, string>; reason: string; planned_by: string; status: string; result: string; seconds?: number };
type Doc = ClaimSet & { overview?: AreaOverview; place?: LookAt; steps: Step[]; uncertainty: string; reasons: string[]; main_event?: string; enough?: boolean; plan?: { need: string; status: string }[]; suggestion?: { action: string; kinds: string[] }; stages?: { name: string; status: "done" | "working" | "waiting" }[]; not_available?: string[]; limits?: string[]; message?: string; error?: string };
type Report = { report_id: string; title: string; question: string; status: string; job_id: string; created_by: string; created_at: string; doc: Partial<Doc> };

export default function Agent() {
  const id = useSearchParams().get("id");
  return id ? <ReportView id={id} /> : <Start />;
}

function Start() {
  const eventId = useSearchParams().get("event") || "";
  const router = useRouter();
  const canEdit = useCanEdit();
  const list = useApi<Report[]>("/api/agent/investigations");
  const [q, setQ] = useState(eventId ? "What happened here, how did it develop, and how sure is it?" : "What changed in this area, and which changes belong together?");
  const [area, setArea] = useState<Area | null>(null);
  const [err, setErr] = useState<ApiError | null>(null);
  const [busy, setBusy] = useState(false);
  const start = async () => {
    setBusy(true); setErr(null);
    try {
      const r = await api<{ report_id: string }>("/api/agent/investigations", { method: "POST", json: { question: q, event_id: eventId || null, geometry: eventId ? null : area?.geometry, name: eventId ? null : area?.name || null } });
      router.push(`/agent/?id=${r.report_id}`);
    } catch (e) { setErr(e as ApiError); setBusy(false); }
  };
  return (
    <div className="space-y-4">
      <PageHeader title="Investigate" description="The short answer comes at once: the places that matter, why, how sure it is and what to do next. Then the history of the main places, land-cover maps and radar are checked, and the AI model adds how the changes may be connected." />
      {canEdit && <Section title={eventId ? `Investigate event ${eventId}` : "New investigation"}>
        <div className="space-y-4">
          <Field label="Question"><textarea className="input" rows={2} value={q} maxLength={500} onChange={(e) => setQ(e.target.value)} /></Field>
          {!eventId && <AreaChooser value={area} onChange={setArea} height={320} scanned />}
          <div className="flex flex-wrap items-center gap-3"><Button variant="primary" onClick={start} disabled={busy || q.trim().length < 5 || (!eventId && !area)}>{busy ? "Starting…" : "Start investigation"}</Button>{!eventId && !area && <span className="caption" role="status">Choose an area first.</span>}</div>
          <ErrorPanel error={err} compact />
        </div>
      </Section>}
      <Section title="Reports">
        <ErrorPanel error={list.error} compact />
        {list.data?.length === 0 && <p className="caption">No report yet.</p>}
        {!!list.data?.length && <table className="data"><thead><tr><th>Question</th><th>Status</th><th>Started</th><th>By</th></tr></thead><tbody>
          {list.data.map((r) => <tr key={r.report_id}><td><a href={`/agent/?id=${r.report_id}`}>{r.question}</a></td><td><Status value={r.status} /></td><td className="whitespace-nowrap">{fmtDateTime(r.created_at)}</td><td>{r.created_by}</td></tr>)}
        </tbody></table>}
      </Section>
    </div>
  );
}

/** Only what the model added. Without any statement of its own there is nothing to show. */
function Explained({ d }: { d: Partial<Doc> }) {
  const any = [...(d.observations || []), ...(d.interpretations || []), ...(d.predictions || [])].some((c) => !c.counted);
  return any ? <Section><Explanation data={d} title="How it may be connected, and what may explain it" /></Section> : null;
}

/** The four answers about a single change. */
function OnePlace({ p }: { p: LookAt }) {
  return (
    <div className="space-y-2 text-[15px]">
      <h3 className="text-[19px] font-semibold leading-snug">{p.where || "This place"}: {p.headline[0].toLowerCase() + p.headline.slice(1)}</h3>
      <p>{p.what}</p>
      <div className="max-w-xl"><Thumbs id={p.event_id} /></div>
      <p><strong className="font-semibold">Why it matters:</strong> {p.why}</p>
      <p className="flex flex-wrap items-center gap-x-2"><Sureness c={p.confidence} /><span className="text-[14px] text-ink-2">{[...p.confidence.for, ...p.confidence.against].join(". ")}.</span></p>
      <p><strong className="font-semibold">Next:</strong> {p.next} <a href={`/?event=${p.event_id}`}>Open it on the map</a></p>
    </div>
  );
}

function ReportView({ id }: { id: string }) {
  const { data: r, error, reload } = usePoll<Report>(`/api/agent/investigations/${id}`, (x) => x?.status === "running", 1500);
  if (error) return <ErrorPanel error={error} onRetry={reload} />;
  if (!r) return <Loading />;
  const d = r.doc;
  return (
    <div className="space-y-4">
      <PageHeader kicker="Investigation report" title={r.question} description={`Started ${fmtDateTime(r.created_at)} by ${r.created_by}`} actions={<><Button size="sm" onClick={() => window.print()}>Print</Button><LinkButton href="/agent/" size="sm">All reports</LinkButton></>} />
      {r.status === "running" && <Section title="The agent is working"><JobProgress id={r.job_id} onDone={reload} />
        {d.stages && <ol className="mt-4 flex flex-wrap gap-x-6 gap-y-1 text-[14px]" aria-label="Stages">{d.stages.map((s) => <li key={s.name} aria-current={s.status === "working" ? "step" : undefined} className={s.status === "waiting" ? "text-muted" : ""}><span aria-hidden className={s.status === "done" ? "text-ok" : "text-accent"}>{s.status === "done" ? "✓ " : s.status === "working" ? "… " : "○ "}</span>{s.name}<span className="sr-only">, {s.status}</span></li>)}</ol>}
      </Section>}
      {d.overview && <Section title="Short answer"><AreaAnswer o={d.overview} wide /></Section>}
      {d.place && <Section title="Short answer"><OnePlace p={d.place} /></Section>}
      {r.status === "failed" && <JobProgress id={r.job_id} onDone={() => undefined} />}
      {r.status === "cancelled" && <Empty title="This investigation was cancelled" />}
      {d.message && <Note tone="warn">{d.message}{d.suggestion?.action === "analyse" && <> Choose the area on the <Link href="/">map</Link> and press “Scan the whole area”{d.suggestion.kinds.length ? ` with ${d.suggestion.kinds.join(" and ")} chosen under Options` : ""}. Then ask again.</>}</Note>}
      {d.evidence && d.enough !== false && <Explained d={d} />}
      {d.evidence && <Section>
        <details><summary className="text-[15px] font-semibold text-accent">Technical details</summary><div className="mt-4 space-y-5">
          <Claims data={d as ClaimSet} />
          {r.status === "succeeded" && !!d.reasons?.length && d.enough !== false && <p className="text-[14.5px]">What the evidence of the main change rests on: {d.reasons.join("; ")}. {d.main_event && <a href={`/event/?id=${d.main_event}`}>Open the main change</a>}</p>}
          {!!d.not_available?.length && <Note tone="warn">Not available for this report: {d.not_available.join("; ")}.</Note>}
          {d.limits?.map((l) => <p key={l} className="caption">{l}</p>)}
          {!!d.steps?.length && <div><h3 className="mb-1.5 text-[14.5px] font-semibold">What was done, step by step</h3>
            <table className="data"><thead><tr><th>#</th><th>Action</th><th>Why</th><th>Chosen by</th><th>Result</th><th className="text-right">Seconds</th></tr></thead><tbody>
              {d.steps.map((s) => <tr key={s.n}><td className="num">{s.n}</td><td>{humanize(s.action)}<div className="caption font-mono">{Object.values(s.arguments).join(" ")}</div></td><td>{s.reason}</td><td>{s.planned_by}</td><td><Status value={s.status === "ok" ? "ok" : s.status === "failed" ? "failed" : "pending"} label={s.result} /></td><td className="num text-right">{s.seconds ?? "—"}</td></tr>)}
            </tbody></table></div>}
        </div></details>
      </Section>}
      {r.status !== "succeeded" && !isActive(r.status) && r.status !== "cancelled" && <LinkButton href="/agent/">Start again</LinkButton>}
    </div>
  );
}
