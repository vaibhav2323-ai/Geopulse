"use client";
import { useState } from "react";
import { BgJob, isActive } from "@/components/JobProgress";
import { Button, ErrorPanel, Facts, Loading, PageHeader, Section, Status } from "@/components/ui";
import { api, ApiError } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { fmt, fmtBytes, fmtDateTime, fmtInt, humanize } from "@/lib/format";
import { useApi, usePoll } from "@/lib/hooks";
import type { Page } from "@/lib/types";

type Sys = {
  version: string; uptime_s: number; database: { ok: boolean; schema_version: number; events: number; check_ms: number }; disk: { free_gb: number; used_pct: number }; jobs: Record<string, number>;
  job_times_7d: { kind: string; finished: number; failed: number; mean_seconds: number }[]; workers: { name: string; heartbeat_at: string; running: number }[]; embedded_worker: boolean;
  scheduler: { last_heartbeat: string | null; alive: boolean; next_check_at: string | null }; ai_models: Record<string, { ready: boolean; model: string | null; local?: { ready: boolean; model: string | null }; hosted?: { provider: string; ready: boolean; problem: string | null; models?: string[]; used_today?: { requests: number; tokens?: number }; limits?: { requests_per_day: number }; may_learn_from_data?: boolean } }>; cnn_weights: string[];
  search_index: { documents: Record<string, number>; without_vector: number }; requests: { total: number; server_errors: number; median_ms: number | null; p95_ms: number | null };
};

type Machine = { name: string; role: "server" | "worker" | "both"; host: string; version: string; alive: boolean; heartbeat_at: string; cores: number; cpu_pct: number | null; own_cpu_pct: number; total_mb: number | null; free_mb: number | null; own_mb: number | null; disk_free_gb: number; disk_used_pct: number; running: number };
type Hour = { hour: string; n: number; errors: number; mean_ms: number; worst_p95_ms: number };
type Health = {
  problems: { level: "bad" | "warn"; source: string; text: string }[]; machines: Machine[]; kinds: Record<string, string>; load: Record<string, Hour[]>; waiting: { count: number; oldest_minutes: number }; connections: { open: number; most: number; pool_open: number; pool_most: number; waiting: number } | null;
  failures: { days: number; sources: { key: string; label: string; advice: string; count: number }[]; latest: { at: string; source: string; what: string; reference: string; message: string; private: boolean }[] };
};
type Services = { at: string; items: { name: string; ok: boolean; ms: number; text: string | null }[] };
type StorageCheck = { keep_days: number; items: { what: string; path: string; bytes: number; movable: boolean }[] };

const ROLE = { server: "Server", worker: "Worker", both: "Server and worker" };
const took = (ms: number) => (ms < 950 ? `${fmt(ms, 0)} ms` : `${fmt(ms / 1000, 1)} s`);

/** For administrators: what needs attention, each process, the work of the last day, and where failures come from. */
function ForAdmin({ h }: { h: Health }) {
  const conn = h.connections;
  const [source, setSource] = useState("");
  const rows = Object.entries(h.kinds).map(([k, label]) => { const all = h.load[k] || [], n = all.reduce((t, x) => t + x.n, 0), last = all[all.length - 1]; return { k, label, n, errors: all.reduce((t, x) => t + x.errors, 0), mean: n ? all.reduce((t, x) => t + x.n * x.mean_ms, 0) / n : 0, last }; }).filter((r) => r.n > 0);
  const shown = h.failures.latest.filter((f) => !source || f.source === source);
  return (
    <>
      <Section title={h.problems.length ? "Needs attention" : "Nothing needs attention"}>
        {h.problems.length === 0 ? <p className="text-[14.5px]">All parts answer, and no kind of work fails more often than usual.</p>
          : <ul className="space-y-1.5">{h.problems.map((p) => <li key={p.text} className="flex gap-2 text-[14.5px]"><Status value={p.level === "bad" ? "failed" : "limited"} label={p.level === "bad" ? "Urgent" : "Look at it"} /><span>{p.text}</span></li>)}</ul>}
      </Section>
      <Section title="Servers and workers" description="Each process reports every 30 seconds.">
        <div className="overflow-x-auto"><table className="data"><thead><tr><th>Process</th><th>State</th><th className="!text-right">Processors in use</th><th className="!text-right">Memory free</th><th className="!text-right">Own memory</th><th className="!text-right">Storage free</th><th className="!text-right">Jobs</th></tr></thead><tbody>
          {h.machines.map((m) => <tr key={m.name}><td>{ROLE[m.role]}<span className="caption block font-mono">{m.host} · {m.version}</span></td><td>{m.alive ? <Status value="ready" label="Running" /> : <Status value="failed" label={`Silent since ${fmtDateTime(m.heartbeat_at)}`} />}</td>
            <td className="num text-right">{m.cpu_pct === null ? "—" : `${fmt(m.cpu_pct, 0)} % of ${m.cores}`}</td><td className="num text-right">{m.free_mb === null ? "—" : `${fmt(m.free_mb / 1024, 1)} of ${fmt((m.total_mb || 0) / 1024, 1)} GB`}</td><td className="num text-right">{m.own_mb === null ? "—" : `${fmtInt(m.own_mb)} MB`}</td><td className="num text-right">{fmt(m.disk_free_gb, 0)} GB</td><td className="num text-right">{m.running}</td></tr>)}
        </tbody></table></div>
      </Section>
      {conn && <Section title="Database connections"><Facts cols={1} rows={[
        { label: "Open on the PostgreSQL server", value: `${conn.open} of ${conn.most}` }, { label: "This server", value: `${conn.pool_open} of ${conn.pool_most}`, hint: conn.waiting ? `${conn.waiting} request(s) wait for one` : "no request waits for one" }]} /></Section>}
      <Section title="Work in the last 24 hours" description="Counted by every process and kept for 30 days.">{rows.length === 0 ? <p className="caption">Nothing was counted yet. The first numbers come after a minute.</p> : <div className="overflow-x-auto"><table className="data"><thead><tr><th>Kind</th><th className="!text-right">Number</th><th className="!text-right">Failed</th><th className="!text-right">Mean time</th><th className="!text-right">Latest hour: number, failed, mean time</th></tr></thead><tbody>
        {rows.map((r) => <tr key={r.k}><td>{r.label}</td><td className="num text-right">{fmtInt(r.n)}</td><td className="num text-right">{fmtInt(r.errors)}</td><td className="num text-right">{took(r.mean)}</td><td className="num text-right">{fmtInt(r.last.n)}, {fmtInt(r.last.errors)}, {took(r.last.mean_ms)}</td></tr>)}</tbody></table></div>}</Section>
      <Section title={`Failures in the last ${h.failures.days} days, by where they come from`}>
        <ul className="mb-3 divide-y divide-line">{h.failures.sources.map((x) => <li key={x.key}><button className="flex w-full items-baseline justify-between gap-4 py-2 text-left text-[14.5px] disabled:cursor-default" disabled={!x.count} aria-pressed={source === x.key} onClick={() => setSource(source === x.key ? "" : x.key)}><span><span className={`font-medium ${source === x.key ? "text-accent-strong" : ""}`}>{x.label}</span><span className="caption block">{x.advice}</span></span><span className="num font-semibold">{x.count}</span></button></li>)}</ul>
        {shown.length > 0 && <div className="overflow-x-auto"><table className="data"><thead><tr><th>Time</th><th>What</th><th>Reason</th><th>Reference</th></tr></thead><tbody>{shown.slice(0, 20).map((f) => <tr key={f.reference + f.at}><td className="whitespace-nowrap">{fmtDateTime(f.at)}</td><td>{humanize(f.what)}{f.private && <span className="caption block">in a private project</span>}</td><td className="max-w-md">{f.message}</td><td className="font-mono text-[13px]">{f.reference}</td></tr>)}</tbody></table></div>}
      </Section>
      <Outside />
      <Leftovers />
    </>
  );
}

/** One small request to each satellite archive, sent from the server. */
function Outside() {
  const { data, error, loading, reload } = useApi<Services>("/api/admin/services");
  return (
    <Section title="Satellite archives" description="Whether this server reaches the sources of its images now." actions={<Button size="sm" disabled={loading} onClick={() => reload()}>{loading ? "Asking…" : "Ask again"}</Button>}>
      <ErrorPanel error={error} compact />{!data && !error && <Loading label="Asking each archive…" />}
      {data && <ul className="divide-y divide-line">{data.items.map((x) => <li key={x.name} className="flex flex-wrap items-baseline justify-between gap-x-4 py-1.5 text-[14.5px]"><span>{x.name}</span><span className="flex items-baseline gap-2"><Status value={x.ok ? "ready" : "failed"} label={x.ok ? "Answers" : "No answer"} /><span className="caption">{x.ok ? took(x.ms) : x.text}</span></span></li>)}</ul>}
      {data && <p className="caption mt-2">Asked {fmtDateTime(data.at)}. New problems of the server also appear under the bell for every administrator.</p>}
    </Section>
  );
}

/** Looks for files that belong to nothing. They go to a trash folder, not away. */
function Leftovers() {
  const [look, setLook] = useState(false);
  const { data, error, loading, reload } = useApi<StorageCheck>(look ? "/api/admin/storage" : null);
  const [msg, setMsg] = useState("");
  const [err, setErr] = useState<ApiError | null>(null);
  const movable = data?.items.filter((i) => i.movable) || [];
  return (
    <Section title="Storage check" description="Finds files that belong to no record, and analyses whose files are missing. Looking changes nothing." actions={<Button size="sm" disabled={loading} onClick={() => { setMsg(""); if (look) reload(); else setLook(true); }}>{loading ? "Looking…" : "Check now"}</Button>}>
      <ErrorPanel error={error || err} compact />
      {data && (data.items.length === 0 ? <p className="text-[14.5px]">Every file belongs to a record, and no finished analysis misses its files.</p> : <>
        <table className="data"><thead><tr><th>Found</th><th>Where</th><th className="!text-right">Size</th></tr></thead><tbody>{data.items.slice(0, 50).map((i) => <tr key={i.path}><td>{i.what}</td><td className="font-mono text-[13px]">{i.path}</td><td className="num text-right">{fmtBytes(i.bytes)}</td></tr>)}</tbody></table>
        {movable.length > 0 && <div className="mt-3 flex items-center gap-3"><Button size="sm" onClick={() => { setErr(null); api<{ moved: number; bytes: number }>("/api/admin/storage/clean", { method: "POST" }).then((r) => { setMsg(`${r.moved} item(s), ${fmtBytes(r.bytes)}, moved to the trash folder.`); reload(); }).catch(setErr); }}>Move {movable.length} to the trash folder</Button><span className="caption">They stay there for {data.keep_days} days.</span></div>}</>)}
      {msg && <p role="status" className="mt-2 text-[14px] text-ok">{msg}</p>}
    </Section>
  );
}

export default function SystemHealth() {
  const { state } = useAuth();
  const admin = !state?.auth_enabled || state.user?.role === "admin";
  const { data: s, error } = usePoll<Sys>("/api/system/status", () => true, 10000);
  const health = usePoll<Health>(admin ? "/api/admin/health" : null, () => true, 15000);
  const jobs = usePoll<Page<BgJob>>("/api/jobs?limit=30", () => true, 5000);
  const [msg, setMsg] = useState("");
  const [err, setErr] = useState<ApiError | null>(null);
  if (error && !s) return <ErrorPanel error={error} />;
  if (!s) return <Loading label="Measuring…" />;
  const up = s.uptime_s > 86400 ? `${Math.floor(s.uptime_s / 86400)} days` : s.uptime_s > 3600 ? `${Math.floor(s.uptime_s / 3600)} hours` : `${Math.floor(s.uptime_s / 60)} minutes`;
  const { hosted, local = s.ai_models.language } = s.ai_models.language || { hosted: undefined };
  const ok = (b: boolean, yes: string, no: string) => <Status value={b ? "ready" : "failed"} label={b ? yes : no} />;
  return (
    <div className="space-y-4">
      <PageHeader title="System health" description={`GeoPulse ${s.version}, running for ${up}. Every value is measured now and refreshes by itself.`} />
      <ErrorPanel error={health.error} compact />
      {health.data && <ForAdmin h={health.data} />}
      <div className="grid gap-4 xl:grid-cols-2">
        <Section title="Parts"><Facts cols={1} rows={[
          { label: "Database", value: s.database.ok === null ? "Being checked" : ok(s.database.ok, "Healthy", "Damaged"), hint: `schema ${s.database.schema_version}, ${fmtInt(s.database.events)} events, checked in ${s.database.check_ms} ms` },
          { label: "Scheduler", value: ok(s.scheduler.alive, "Running", "Not running"), hint: s.scheduler.next_check_at ? `next check ${fmtDateTime(s.scheduler.next_check_at)}` : "no area is monitored" },
          ...(hosted ? [{ label: "AI service", value: ok(hosted.ready, `${hosted.provider} ready`, `${hosted.provider} paused`), hint: [hosted.problem, hosted.used_today && hosted.limits && `${fmtInt(hosted.used_today.requests)} of ${fmtInt(hosted.limits.requests_per_day)} requests used today`, hosted.models?.[0], hosted.may_learn_from_data && "may learn from what is sent"].filter(Boolean).join(", ") }] : []),
          { label: hosted ? "AI on this server" : "Language model", value: ok(local?.ready, "Ready", "Not reachable"), hint: local?.model || (hosted ? "takes over only when it runs" : "") || "explanations, questions and the agent are off" },
          { label: "Search model", value: ok(s.ai_models.embedding?.ready, "Ready", "Not reachable"), hint: s.ai_models.embedding?.model || "search uses keywords only" },
          { label: "Change network", value: ok(s.cnn_weights.length > 0, `${s.cnn_weights.length} networks installed`, "Not installed") },
          { label: "Disk", value: `${fmt(s.disk.free_gb, 0)} GB free (${fmt(s.disk.used_pct, 0)} % used)` },
        ]} /></Section>
        <Section title="This server since its start"><Facts cols={1} rows={[
          { label: "Requests since start", value: fmtInt(s.requests.total), hint: `${s.requests.server_errors} server errors` },
          { label: "Response time, median and 95 %", value: `${fmt(s.requests.median_ms, 0)} and ${fmt(s.requests.p95_ms, 0)} ms` },
          { label: "Jobs waiting and running", value: `${s.jobs.queued || 0} and ${s.jobs.running || 0}` },
          { label: "Workers busy now", value: s.workers.length || "none", hint: s.embedded_worker ? "one worker runs inside the server" : "separate worker processes" },
          { label: "Search index", value: `${fmtInt(Object.values(s.search_index.documents).reduce((a, b) => a + b, 0))} records`, hint: s.search_index.without_vector ? `${s.search_index.without_vector} still without a meaning vector` : undefined },
        ]} />
          {admin && <div className="mt-3 flex items-center gap-3"><Button size="sm" onClick={() => { setErr(null); api("/api/admin/index", { method: "POST" }).then(() => { setMsg("Started. It appears in the job list."); jobs.reload(); }).catch(setErr); }}>Rebuild the search index</Button>{msg && <span className="text-[14px] text-ok" role="status">{msg}</span>}</div>}
          <ErrorPanel error={err} compact />
        </Section>
      </div>
      <Section title="Job times in the last 7 days">{s.job_times_7d.length === 0 ? <p className="caption">No finished job yet.</p> : <div className="overflow-x-auto"><table className="data"><thead><tr><th>Kind</th><th className="text-right">Finished</th><th className="text-right">Failed</th><th className="text-right">Mean time including waiting (s)</th></tr></thead><tbody>{s.job_times_7d.map((k) => <tr key={k.kind}><td>{humanize(k.kind)}</td><td className="num text-right">{k.finished}</td><td className="num text-right">{k.failed}</td><td className="num text-right">{fmt(k.mean_seconds, 1)}</td></tr>)}</tbody></table></div>}</Section>
      <Section title="Latest jobs"><ErrorPanel error={jobs.error} compact /><div className="overflow-x-auto"><table className="data"><thead><tr><th>Job</th><th>Kind</th><th>Name</th><th>Status</th><th>Message</th><th>Created</th><th /></tr></thead><tbody>
        {jobs.data?.items.map((j) => <tr key={j.job_id}><td className="font-mono text-[13px]">{j.job_id}</td><td>{humanize(j.kind)}</td><td>{j.name || "—"}</td><td><Status value={j.status} /></td><td className="max-w-sm">{j.error?.message || j.message}</td><td className="whitespace-nowrap">{fmtDateTime(j.created_at)}</td><td>{isActive(j.status) && <Button size="sm" variant="ghost" onClick={() => api(`/api/jobs/${j.job_id}/cancel`, { method: "POST" }).then(jobs.reload).catch(setErr)}>Cancel</Button>}</td></tr>)}
      </tbody></table></div></Section>
    </div>
  );
}
