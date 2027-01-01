"use client";
import { useRouter, useSearchParams } from "next/navigation";
import { useState } from "react";
import AreaChooser, { Area } from "@/components/AreaChooser";
import Suggestions from "@/components/Suggestions";
import DetectorChoice, { Detector } from "@/components/DetectorChoice";
import StaticMap from "@/components/StaticMap";
import { Button, Empty, ErrorPanel, Facts, Field, Loading, Note, PageHeader, Section, Status, Tabs } from "@/components/ui";
import { api, ApiError } from "@/lib/api";
import { useCanEdit } from "@/lib/auth";
import { waiting } from "@/lib/explore";
import { fmt, fmtDate, fmtDateTime, humanize } from "@/lib/format";
import { useApi, usePoll } from "@/lib/hooks";
import type { Bbox, Geometry } from "@/lib/types";
import { isActive } from "@/components/JobProgress";

type Params = { sensor: string; index: string; threshold: number; max_cloud: number; min_pixels: number; detectors: Detector[] } & Record<string, unknown>;
type Monitor = { monitor_id: string; name: string; geometry: Geometry; params: Params; interval_minutes: number; enabled: boolean; notify: { email?: string; webhook?: string }; next_run_at: string | null; last_run_at: string | null; last_status: string | null; last_acquisition: string | null; consecutive_failures: number; created_by: string | null; runs: number; area_km2: number; bbox: Bbox };
type Run = { run_id: string; monitor_id: string; monitor_name: string; trigger: string; scheduled_for: string; started_at: string | null; finished_at: string | null; status: string; message: string | null; new_observations: number | null; detections: number | null; events_created: number | null; events_updated: number | null; investigation_id: string | null; log: { at: string; message: string }[] };
type Notice = { id: number; kind: string; title: string; body: string; link: string | null; created_at: string; read_at: string | null; delivery: Record<string, string> };
type Scheduler = { last_heartbeat: string | null; alive: boolean; next_check_at: string | null };
type TabKey = "areas" | "suggestions" | "history" | "alerts";
type Rules = { min_priority: number; investigate_from: number | null; report: boolean };
const RULES: Rules = { min_priority: 20, investigate_from: null, report: false };

const EVERY = [[60, "Every hour"], [360, "Every 6 hours"], [1440, "Every day"], [7200, "Every 5 days"], [10080, "Every week"], [43200, "Every 30 days"]] as const;
const LOOKS: Record<string, string> = { ndvi: "changes of plants", ndbi: "new building", mndwi: "changes of water" };
const DONE: Record<string, string> = { succeeded: "Finished", no_new_images: "No new image", no_new_observations: "No new image" };
const every = (m: number) => EVERY.find(([v]) => v === m)?.[1] || (m % 1440 === 0 ? `Every ${m / 1440} days` : `Every ${m} minutes`);

export default function Monitoring() {
  const router = useRouter();
  const tab = (useSearchParams().get("tab") as TabKey) || "areas";
  const [adding, setAdding] = useState(waiting);      // an area chosen on the map opens the form
  const canEdit = useCanEdit();
  const list = usePoll<{ items: Monitor[]; scheduler: Scheduler }>("/api/monitors", () => true, 10000);
  const s = list.data?.scheduler;
  return (
    <div className="space-y-4">
      <PageHeader title="Monitoring" description="GeoPulse looks for new satellite images of these areas by itself, compares them with the earlier ones and sends an alert when something changed."
        actions={canEdit ? <Button variant="primary" onClick={() => setAdding(!adding)}>{adding ? "Close" : "Monitor a new area"}</Button> : undefined} />
      {s && !s.alive && <Note tone="warn">The part of GeoPulse that starts the checks is not running, so nothing is checked by itself. An administrator can start the worker.</Note>}
      {adding && <NewMonitor onDone={() => { setAdding(false); list.reload(); }} />}
      <Tabs<TabKey> label="Monitoring sections" value={tab} onChange={(t) => router.replace(`/monitoring/?tab=${t}`, { scroll: false })} tabs={[{ key: "areas", label: "Areas" }, { key: "suggestions", label: "Suggestions" }, { key: "history", label: "Checks" }, { key: "alerts", label: "Alerts" }]} />
      <ErrorPanel error={list.error} onRetry={list.reload} compact />
      {tab === "areas" && (!list.data ? <Loading /> : (
        list.data.items.length === 0 ? <Empty title="No area is checked regularly yet" action={canEdit && !adding ? <Button variant="primary" onClick={() => setAdding(true)}>Choose an area</Button> : undefined}>Choose an area once. GeoPulse then looks for new images by itself and tells you only when something changed.</Empty>
          : <div className="space-y-3">{s?.alive && s.next_check_at && <p className="text-[13.5px] text-ink-2">The next check starts {fmtDateTime(s.next_check_at)}.</p>}{list.data.items.map((m) => <MonitorRow key={m.monitor_id} m={m} canEdit={canEdit} onChange={list.reload} />)}</div>
      ))}
      {tab === "suggestions" && <Section title="Worth a look" description="GeoPulse compares the stored numbers of all analysed areas and lists what stands out. Nothing starts by itself."><Suggestions limit={30} /></Section>}
      {tab === "history" && <History />}
      {tab === "alerts" && <Alerts />}
    </div>
  );
}

function NewMonitor({ onDone }: { onDone: () => void }) {
  const [area, setArea] = useState<Area | null>(null);
  const [interval, setInterval_] = useState(1440);
  const [index, setIndex] = useState("ndvi");
  const [threshold, setThreshold] = useState(0.2);
  const [cloud, setCloud] = useState(40);
  const [det, setDet] = useState<Detector[]>(["index"]);
  const [email, setEmail] = useState("");
  const [hook, setHook] = useState("");
  const [rules, setRules] = useState<Rules>(RULES);
  const [err, setErr] = useState<ApiError | null>(null);
  const [busy, setBusy] = useState(false);
  const save = async () => {
    if (!area) return;
    setBusy(true); setErr(null);
    try {
      await api("/api/monitors", { method: "POST", json: { name: area.name, geometry: area.geometry, interval_minutes: interval, params: { index, threshold, max_cloud: cloud, detectors: det, rules }, notify: { email: email || null, webhook: hook || null } } });
      onDone();
    } catch (e) { setErr(e as ApiError); } finally { setBusy(false); }
  };
  return (
    <Section title="Monitor a new area">
      <div className="space-y-4">
        <AreaChooser value={area} onChange={setArea} maxKm2={2500} height={320} />
        <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-4">
          <Field label="How often to check" help="Sentinel-2 passes about every 5 days, so checking more often than daily rarely helps.">
            <select className="input" value={interval} onChange={(e) => setInterval_(+e.target.value)}>{EVERY.map(([v, l]) => <option key={v} value={v}>{l}</option>)}</select></Field>
          <Field label="What to look for"><select className="input" value={index} onChange={(e) => setIndex(e.target.value)}><option value="ndvi">Vegetation change (NDVI)</option><option value="ndbi">Built-up signal (NDBI)</option><option value="mndwi">Water change (MNDWI)</option></select></Field>
          <Field label="Change threshold" help="Higher values report only stronger change."><input type="number" className="input num" min={0.05} max={1} step={0.05} value={threshold} onChange={(e) => setThreshold(+e.target.value)} /></Field>
          <Field label="Cloud limit (%)"><input type="number" className="input num" min={0} max={100} step={5} value={cloud} onChange={(e) => setCloud(+e.target.value)} /></Field>
          <Field label="Send alerts by email (optional)" help="Works when the server has a mail account set up. Alerts always show in the app."><input className="input" type="email" value={email} onChange={(e) => setEmail(e.target.value)} /></Field>
          <Field label="Send alerts to a webhook (optional)"><input className="input" type="url" value={hook} placeholder="https://" onChange={(e) => setHook(e.target.value)} /></Field>
        </div>
        <DetectorChoice value={det} onChange={setDet} />
        <RuleFields rules={rules} onChange={setRules} />
        <Button variant="primary" onClick={save} disabled={busy || !area || area.info.area_km2 > 2500}>{busy ? "Saving…" : "Start monitoring"}</Button>
        <ErrorPanel error={err} compact />
      </div>
    </Section>
  );
}

/** What a check does when it finds something. */
function RuleFields({ rules, onChange }: { rules: Rules; onChange: (r: Rules) => void }) {
  return (
    <fieldset className="grid gap-4 md:grid-cols-3">
      <legend className="mb-2 text-[13px] font-semibold">When a check finds something</legend>
      <Field label="Send an alert for" help="Priority counts size, repeated sightings, agreement of methods and signal strength."><select className="input" value={rules.min_priority} onChange={(e) => onChange({ ...rules, min_priority: +e.target.value })}><option value={0}>every change</option><option value={20}>changes of priority 20 and more</option><option value={40}>changes of priority 40 and more</option><option value={60}>only the most important (60 and more)</option></select></Field>
      <Field label="Investigate by itself" help="Collects the evidence about the most important change of the check."><select className="input" value={rules.investigate_from ?? ""} onChange={(e) => onChange({ ...rules, investigate_from: e.target.value ? +e.target.value : null })}><option value="">never</option><option value={40}>from priority 40</option><option value={60}>from priority 60</option><option value={80}>from priority 80</option></select></Field>
      <Field label="Report by itself"><label className="flex items-center gap-2 py-1.5 text-[13.5px]"><input type="checkbox" checked={rules.report} onChange={(e) => onChange({ ...rules, report: e.target.checked })} />Make an area report after a check with an alert</label></Field>
    </fieldset>
  );
}

function MonitorRow({ m, canEdit, onChange }: { m: Monitor; canEdit: boolean; onChange: () => void }) {
  const [err, setErr] = useState<ApiError | null>(null);
  const [msg, setMsg] = useState("");
  const [edit, setEdit] = useState<Rules | null>(null);
  const now = { ...RULES, ...(m.params.rules as Rules | undefined) };
  const act = (p: Promise<unknown>, done: string) => { setErr(null); setMsg(""); p.then(() => { setMsg(done); onChange(); }).catch(setErr); };
  const url = `/api/monitors/${m.monitor_id}`;
  return (
    <article className="panel grid overflow-hidden md:grid-cols-[230px_minmax(0,1fr)]">
      <StaticMap className="h-[150px] md:h-full md:min-h-[190px]" pad={18} bbox={m.bbox} shapes={[{ geometry: m.geometry, fill: true }]} label={`Outline of ${m.name}`} />
      <div className="p-4">
      <div className="mb-1 flex flex-wrap items-center justify-between gap-2">
        <h2 className="text-[15px] font-semibold">{m.name}</h2>
        <Status value={!m.enabled ? "planned" : m.consecutive_failures ? "failed" : "ready"} label={!m.enabled ? "Paused" : m.consecutive_failures ? `Last ${m.consecutive_failures === 1 ? "check" : `${m.consecutive_failures} checks`} failed` : "Active"} />
      </div>
      <p className="mb-2 text-[13px] text-ink-2">{fmt(m.area_km2, 1)} km², looks for {LOOKS[m.params.index] || m.params.index.toUpperCase()} with {m.params.detectors.map((d) => ({ index: "the image index", cnn: "the neural network", sar: "radar" })[d]).join(" and ")}</p>
      <Facts cols={2} rows={[
        { label: "How often", value: canEdit ? <select className="input !w-auto !py-0.5" aria-label={`How often ${m.name} is checked`} value={m.interval_minutes} onChange={(e) => act(api(url, { method: "PATCH", json: { interval_minutes: +e.target.value } }), "Saved.")}>{[...EVERY.map(([v]) => v as number), ...(EVERY.some(([v]) => v === m.interval_minutes) ? [] : [m.interval_minutes])].map((v) => <option key={v} value={v}>{every(v)}</option>)}</select> : every(m.interval_minutes) },
        { label: "Next check", value: m.enabled ? fmtDateTime(m.next_run_at) : "paused" },
        { label: "Last check", value: m.last_run_at ? `${fmtDateTime(m.last_run_at)} (${(DONE[m.last_status || ""] || humanize(m.last_status || "")).toLowerCase()})` : "not yet" },
        { label: "Newest image seen", value: m.last_acquisition ? fmtDate(m.last_acquisition.slice(0, 10)) : "none yet" },
        { label: "Sends an alert", value: now.min_priority ? `from priority ${now.min_priority}` : "for every change" },
        { label: "After an alert", value: [now.investigate_from != null && `investigates from priority ${now.investigate_from}`, now.report && "makes a report"].filter(Boolean).join(", ") || "nothing more" },
      ]} />
      {edit && <div className="mt-3 border-t border-line pt-3"><RuleFields rules={edit} onChange={setEdit} /><div className="mt-3 flex gap-2"><Button size="sm" variant="primary" onClick={() => { act(api(url, { method: "PATCH", json: { params: { ...m.params, rules: edit } } }), "Rules saved."); setEdit(null); }}>Save rules</Button><Button size="sm" onClick={() => setEdit(null)}>Cancel</Button></div></div>}
      {canEdit && <div className="mt-2 flex flex-wrap items-center gap-2">
        <Button size="sm" onClick={() => act(api(`${url}/run`, { method: "POST" }), "Check started. See Checks for its progress.")}>Check now</Button>
        <Button size="sm" onClick={() => act(api(url, { method: "PATCH", json: { enabled: !m.enabled } }), m.enabled ? "Paused." : "Switched on.")}>{m.enabled ? "Pause" : "Switch on"}</Button>
        <Button size="sm" onClick={() => setEdit(edit ? null : now)}>Alert rules</Button>
        <Button size="sm" variant="ghost" onClick={() => window.confirm(`Stop monitoring ${m.name} and delete the list of its checks? The changes it found are kept.`) && act(api(url, { method: "DELETE" }), "Deleted.")}>Delete</Button>
        {msg && <span className="text-[13px] text-ok" role="status">{msg}</span>}
      </div>}
      <ErrorPanel error={err} compact />
      </div>
    </article>
  );
}

function History() {
  const { data, error } = usePoll<Run[]>("/api/monitors/runs?limit=100", (d) => !d || d.some((r) => isActive(r.status)), 3000);
  const [open, setOpen] = useState<string | null>(null);
  if (error) return <ErrorPanel error={error} />;
  if (!data) return <Loading />;
  return (
    <Section title="Every check, newest first">
      {data.length === 0 ? <p className="caption">No check has run yet.</p> : (
        <div className="overflow-x-auto"><table className="data"><thead><tr><th>Area</th><th>Started</th><th>Started by</th><th>Status</th><th>Result</th><th /></tr></thead><tbody>
          {data.flatMap((r) => [
            <tr key={r.run_id}><td>{r.monitor_name}</td><td className="whitespace-nowrap">{fmtDateTime(r.started_at || r.scheduled_for)}</td><td>{r.trigger === "manual" ? "a person" : "schedule"}</td><td><Status value={r.status} /></td>
              <td>{r.message || "—"} {r.investigation_id && <a href={`/investigation/?id=${r.investigation_id}`}>Open the analysis</a>}</td>
              <td><button className="text-[12.5px] text-accent" aria-expanded={open === r.run_id} onClick={() => setOpen(open === r.run_id ? null : r.run_id)}>Log</button></td></tr>,
            ...(open === r.run_id ? [<tr key={`${r.run_id}-log`}><td colSpan={6}><ol className="space-y-0.5 text-[12.5px]">{r.log.map((l, i) => <li key={i}><span className="num text-muted">{fmtDateTime(l.at)}</span> {l.message}</li>)}</ol></td></tr>] : []),
          ])}
        </tbody></table></div>
      )}
    </Section>
  );
}

function Alerts() {
  const { data, error, reload } = useApi<{ items: Notice[]; unread: number }>("/api/notifications?limit=100");
  const read = (ids: number[] | null) => api("/api/notifications/read", { method: "POST", json: { ids } }).then(() => { reload(); window.dispatchEvent(new Event("geopulse:notifications")); });
  if (error) return <ErrorPanel error={error} />;
  if (!data) return <Loading />;
  return (
    <Section title="Alerts" actions={data.unread > 0 ? <Button size="sm" onClick={() => read(null)}>Mark all as read</Button> : undefined}>
      {data.items.length === 0 && <p className="caption">No alerts yet.</p>}
      <ul className="divide-y divide-line">
        {data.items.map((n) => (
          <li key={n.id} className="py-2.5 text-[13.5px]">
            <div className="flex items-start justify-between gap-3"><span className={n.read_at ? "" : "font-semibold"}>{n.title}</span><span className="caption whitespace-nowrap">{fmtDateTime(n.created_at)}</span></div>
            <p className="whitespace-pre-line text-ink-2">{n.body}</p>
            <div className="mt-1 flex gap-3">{n.link && <a href={n.link} onClick={() => read([n.id])}>Open</a>}{!n.read_at && <button className="text-accent" onClick={() => read([n.id])}>Mark as read</button>}{Object.entries(n.delivery).map(([k, v]) => <span key={k} className="caption">{k}: {v}</span>)}</div>
          </li>
        ))}
      </ul>
    </Section>
  );
}
