"use client";
import { useState } from "react";
import { BgJob, isActive } from "@/components/JobProgress";
import { Button, ErrorPanel, Facts, Loading, PageHeader, Section, Status } from "@/components/ui";
import { api, ApiError } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { fmt, fmtDateTime, fmtInt, humanize } from "@/lib/format";
import { usePoll } from "@/lib/hooks";
import type { Page } from "@/lib/types";

type Sys = {
  version: string; uptime_s: number; database: { ok: boolean; schema_version: number; events: number; check_ms: number }; disk: { free_gb: number; used_pct: number }; jobs: Record<string, number>;
  job_times_7d: { kind: string; finished: number; failed: number; mean_seconds: number }[]; workers: { name: string; heartbeat_at: string; running: number }[]; embedded_worker: boolean;
  scheduler: { last_heartbeat: string | null; alive: boolean; next_check_at: string | null }; ai_models: Record<string, { ready: boolean; model: string | null }>; cnn_weights: string[];
  search_index: { documents: Record<string, number>; without_vector: number }; requests: { total: number; server_errors: number; median_ms: number | null; p95_ms: number | null };
};

export default function SystemHealth() {
  const { state } = useAuth();
  const admin = !state?.auth_enabled || state.user?.role === "admin";
  const { data: s, error } = usePoll<Sys>("/api/system/status", () => true, 10000);
  const jobs = usePoll<Page<BgJob>>("/api/jobs?limit=30", () => true, 5000);
  const [msg, setMsg] = useState("");
  const [err, setErr] = useState<ApiError | null>(null);
  if (error && !s) return <ErrorPanel error={error} />;
  if (!s) return <Loading label="Measuring…" />;
  const up = s.uptime_s > 86400 ? `${Math.floor(s.uptime_s / 86400)} days` : s.uptime_s > 3600 ? `${Math.floor(s.uptime_s / 3600)} hours` : `${Math.floor(s.uptime_s / 60)} minutes`;
  const ok = (b: boolean, yes: string, no: string) => <Status value={b ? "ready" : "failed"} label={b ? yes : no} />;
  return (
    <div className="space-y-4">
      <PageHeader title="System health" description={`GeoPulse ${s.version}, running for ${up}. Every value is measured now and refreshes by itself.`} />
      <div className="grid gap-4 xl:grid-cols-2">
        <Section title="Parts"><Facts cols={1} rows={[
          { label: "Database", value: ok(s.database.ok, "Healthy", "Damaged"), hint: `schema ${s.database.schema_version}, ${fmtInt(s.database.events)} events, checked in ${s.database.check_ms} ms` },
          { label: "Scheduler", value: ok(s.scheduler.alive, "Running", "Not running"), hint: s.scheduler.next_check_at ? `next check ${fmtDateTime(s.scheduler.next_check_at)}` : "no area is monitored" },
          { label: "Language model", value: ok(s.ai_models.language?.ready, "Ready", "Not reachable"), hint: s.ai_models.language?.model || "explanations, questions and the agent are off" },
          { label: "Search model", value: ok(s.ai_models.embedding?.ready, "Ready", "Not reachable"), hint: s.ai_models.embedding?.model || "search uses keywords only" },
          { label: "Change network", value: ok(s.cnn_weights.length > 0, `${s.cnn_weights.length} networks installed`, "Not installed") },
          { label: "Disk", value: `${fmt(s.disk.free_gb, 0)} GB free (${fmt(s.disk.used_pct, 0)} % used)` },
        ]} /></Section>
        <Section title="Load"><Facts cols={1} rows={[
          { label: "Requests since start", value: fmtInt(s.requests.total), hint: `${s.requests.server_errors} server errors` },
          { label: "Response time, median and 95 %", value: `${fmt(s.requests.median_ms, 0)} and ${fmt(s.requests.p95_ms, 0)} ms` },
          { label: "Jobs waiting and running", value: `${s.jobs.queued || 0} and ${s.jobs.running || 0}` },
          { label: "Workers busy now", value: s.workers.length || "none", hint: s.embedded_worker ? "one worker runs inside the server" : "separate worker processes" },
          { label: "Search index", value: `${fmtInt(Object.values(s.search_index.documents).reduce((a, b) => a + b, 0))} records`, hint: s.search_index.without_vector ? `${s.search_index.without_vector} still without a meaning vector` : undefined },
        ]} />
          {admin && <div className="mt-3 flex items-center gap-3"><Button size="sm" onClick={() => { setErr(null); api("/api/admin/index", { method: "POST" }).then(() => { setMsg("Started. It appears in the job list."); jobs.reload(); }).catch(setErr); }}>Rebuild the search index</Button>{msg && <span className="text-[13px] text-ok" role="status">{msg}</span>}</div>}
          <ErrorPanel error={err} compact />
        </Section>
      </div>
      <Section title="Job times in the last 7 days">{s.job_times_7d.length === 0 ? <p className="caption">No finished job yet.</p> : <div className="overflow-x-auto"><table className="data"><thead><tr><th>Kind</th><th className="text-right">Finished</th><th className="text-right">Failed</th><th className="text-right">Mean time including waiting (s)</th></tr></thead><tbody>{s.job_times_7d.map((k) => <tr key={k.kind}><td>{humanize(k.kind)}</td><td className="num text-right">{k.finished}</td><td className="num text-right">{k.failed}</td><td className="num text-right">{fmt(k.mean_seconds, 1)}</td></tr>)}</tbody></table></div>}</Section>
      <Section title="Latest jobs"><ErrorPanel error={jobs.error} compact /><div className="overflow-x-auto"><table className="data"><thead><tr><th>Job</th><th>Kind</th><th>Name</th><th>Status</th><th>Message</th><th>Created</th><th /></tr></thead><tbody>
        {jobs.data?.items.map((j) => <tr key={j.job_id}><td className="font-mono text-[12px]">{j.job_id}</td><td>{humanize(j.kind)}</td><td>{j.name || "—"}</td><td><Status value={j.status} /></td><td className="max-w-sm">{j.error?.message || j.message}</td><td className="whitespace-nowrap">{fmtDateTime(j.created_at)}</td><td>{isActive(j.status) && <Button size="sm" variant="ghost" onClick={() => api(`/api/jobs/${j.job_id}/cancel`, { method: "POST" }).then(jobs.reload).catch(setErr)}>Cancel</Button>}</td></tr>)}
      </tbody></table></div></Section>
    </div>
  );
}
