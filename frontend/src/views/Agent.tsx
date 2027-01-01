"use client";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useState } from "react";
import AreaChooser, { Area } from "@/components/AreaChooser";
import Claims, { ClaimSet, Uncertainty } from "@/components/Claims";
import JobProgress, { isActive } from "@/components/JobProgress";
import { Button, Empty, ErrorPanel, Field, LinkButton, Loading, Note, PageHeader, Section, Status } from "@/components/ui";
import { api, ApiError } from "@/lib/api";
import { useCanEdit } from "@/lib/auth";
import { fmtDateTime, humanize } from "@/lib/format";
import { useApi, usePoll } from "@/lib/hooks";

type Step = { n: number; action: string; arguments: Record<string, string>; reason: string; planned_by: string; status: string; result: string; seconds?: number };
type Doc = ClaimSet & { steps: Step[]; uncertainty: string; reasons: string[]; main_event?: string; enough?: boolean; plan?: { need: string; status: string }[]; suggestion?: { action: string; kinds: string[] }; stages?: { name: string; status: "done" | "working" | "waiting" }[]; not_available?: string[]; limits?: string[]; message?: string; error?: string };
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
      const r = await api<{ report_id: string }>("/api/agent/investigations", { method: "POST", json: { question: q, event_id: eventId || null, geometry: eventId ? null : area?.geometry } });
      router.push(`/agent/?id=${r.report_id}`);
    } catch (e) { setErr(e as ApiError); setBusy(false); }
  };
  return (
    <div className="space-y-4">
      <PageHeader title="Investigation agent" description="The agent collects evidence step by step: event history, nearby events, land-cover maps and radar. What can be counted is shown at once. Then the AI model adds connections and possible explanations, with sources." />
      {canEdit && <Section title={eventId ? `Investigate event ${eventId}` : "New investigation"}>
        <div className="space-y-4">
          <Field label="Question"><textarea className="input" rows={2} value={q} maxLength={500} onChange={(e) => setQ(e.target.value)} /></Field>
          {!eventId && <AreaChooser value={area} onChange={setArea} height={320} />}
          <Button variant="primary" onClick={start} disabled={busy || q.trim().length < 5 || (!eventId && !area)}>{busy ? "Starting…" : "Start investigation"}</Button>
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

function ReportView({ id }: { id: string }) {
  const { data: r, error, reload } = usePoll<Report>(`/api/agent/investigations/${id}`, (x) => x?.status === "running", 1500);
  if (error) return <ErrorPanel error={error} onRetry={reload} />;
  if (!r) return <Loading />;
  const d = r.doc;
  return (
    <div className="space-y-4">
      <PageHeader kicker="Investigation report" title={r.question} description={`Started ${fmtDateTime(r.created_at)} by ${r.created_by}`} actions={<><Button size="sm" onClick={() => window.print()}>Print</Button><LinkButton href="/agent/" size="sm">All reports</LinkButton></>} />
      {r.status === "running" && <Section title="The agent is working"><JobProgress id={r.job_id} onDone={reload} />
        {d.stages && <ol className="mt-4 flex flex-wrap gap-x-6 gap-y-1 text-[13px]" aria-label="Stages">{d.stages.map((s) => <li key={s.name} aria-current={s.status === "working" ? "step" : undefined} className={s.status === "waiting" ? "text-muted" : ""}><span aria-hidden className={s.status === "done" ? "text-ok" : "text-accent"}>{s.status === "done" ? "✓ " : s.status === "working" ? "… " : "○ "}</span>{s.name}<span className="sr-only">, {s.status}</span></li>)}</ol>}
      </Section>}
      {r.status === "running" && d.evidence && <Section title="Statements so far" description="Each one is already checked against the evidence. The report is not complete yet."><Claims data={d as ClaimSet} /></Section>}
      {r.status === "failed" && <JobProgress id={r.job_id} onDone={() => undefined} />}
      {r.status === "cancelled" && <Empty title="This investigation was cancelled" />}
      {r.status === "succeeded" && d.evidence && <>
        {!!d.plan?.length && <Section title="What the question needed"><ul className="space-y-1 text-[13.5px]">{d.plan.map((p) => <li key={p.need} className="flex gap-2"><span aria-hidden className={p.status === "covered" ? "text-ok" : "text-warn"}>{p.status === "covered" ? "✓" : "!"}</span>{p.need[0].toUpperCase() + p.need.slice(1)}<span className="text-muted">{p.status === "open" ? "not reached" : p.status}</span></li>)}</ul></Section>}
        <Section title="Findings" actions={d.main_event ? <LinkButton size="sm" href={`/event/?id=${d.main_event}`}>Open the main event</LinkButton> : undefined}>
          {d.message && <div className="mb-3"><Note tone="warn">{d.message}{d.suggestion?.action === "analyse" && <> Choose the area on the <Link href="/">map</Link> and press “Scan the whole area”{d.suggestion.kinds.length ? ` with ${d.suggestion.kinds.join(" and ")} chosen under Options` : ""}. Then ask again.</>}</Note></div>}
          {d.enough !== false && <><div className="mb-3"><Uncertainty level={d.uncertainty || "high"} reasons={d.reasons || []} /></div>
          <Claims data={d as ClaimSet} /></>}
          {!!d.not_available?.length && <div className="mt-3"><Note tone="warn">Not available for this report: {d.not_available.join("; ")}.</Note></div>}
          {d.limits?.map((l) => <p key={l} className="caption mt-2">{l}</p>)}
        </Section>
        <Section title="What the agent did" description="Every step, in order. The agent can only use these built-in actions.">
          <table className="data"><thead><tr><th>#</th><th>Action</th><th>Why</th><th>Chosen by</th><th>Result</th><th className="text-right">Seconds</th></tr></thead><tbody>
            {d.steps?.map((s) => <tr key={s.n}><td className="num">{s.n}</td><td>{humanize(s.action)}<div className="caption font-mono">{Object.values(s.arguments).join(" ")}</div></td><td>{s.reason}</td><td>{s.planned_by}</td><td><Status value={s.status === "ok" ? "ok" : s.status === "failed" ? "failed" : "pending"} label={s.result} /></td><td className="num text-right">{s.seconds ?? "—"}</td></tr>)}
          </tbody></table>
        </Section>
      </>}
      {r.status !== "succeeded" && !isActive(r.status) && r.status !== "cancelled" && <LinkButton href="/agent/">Start again</LinkButton>}
    </div>
  );
}
