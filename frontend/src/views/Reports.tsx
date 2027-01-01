"use client";
import Link from "@/components/Link";
import { useState } from "react";
import AreaChooser, { Area } from "@/components/AreaChooser";
import JobProgress, { isActive } from "@/components/JobProgress";
import { Button, Empty, ErrorPanel, Field, LinkButton, Loading, PageHeader, Section, Status } from "@/components/ui";
import { api, ApiError, apiUrl } from "@/lib/api";
import { useCanEdit } from "@/lib/auth";
import { FAMILIES, Family } from "@/lib/explore";
import { EXPORT_INFO } from "@/lib/exports";
import { fmtDate, fmtDateTime } from "@/lib/format";
import { useApi } from "@/lib/hooks";
import type { Job, Page } from "@/lib/types";

type AreaReport = { report_id: string; title: string; status: string; job_id: string | null; created_by: string | null; created_at: string; summary?: string[]; files?: string[]; error?: { message?: string } | string };
type Inquiry = { report_id: string; kind: string; title: string; status: string; created_at: string };
const DATA: [string, string][] = [["events.csv", "Table"], ["events.geojson", "Map data"], ["time_series.csv", "Curve"], ["change_classes.tif", "Raster"]];

/** Everything that can be read, shared or taken into another program. */
export default function Reports() {
  const canEdit = useCanEdit();
  const areas = useApi<AreaReport[]>("/api/area-reports");
  const agent = useApi<Inquiry[]>("/api/agent/investigations");
  const { data, error, reload } = useApi<Page<Job>>("/api/investigations?page_size=50");
  const [adding, setAdding] = useState(false);
  const done = data?.items.filter((j) => j.status === "succeeded" && j.results_available) || [];
  const inquiries = agent.data?.filter((r) => r.kind === "agent" && r.status === "succeeded") || [];
  return (
    <div>
      <PageHeader title="Reports" description="A report sums up one area: the main findings, maps and pictures, the evidence, the trend, and what the data cannot say." actions={canEdit && !adding && !!areas.data?.length ? <Button variant="primary" onClick={() => setAdding(true)}>New report</Button> : undefined} />
      <div className="space-y-4">
        {canEdit && adding && <NewReport onClose={() => setAdding(false)} onDone={() => { setAdding(false); areas.reload(); }} />}
        <ErrorPanel error={areas.error} onRetry={areas.reload} compact />
        {!areas.data && !areas.error && <Loading />}
        {areas.data?.length === 0 && !adding && <Empty title="No area report yet" action={canEdit ? <Button variant="primary" onClick={() => setAdding(true)}>Make the first report</Button> : undefined}>Choose an area. GeoPulse writes the report from the stored changes and real satellite pictures.</Empty>}
        {areas.data?.map((r) => <AreaCard key={r.report_id} r={r} reload={areas.reload} />)}

        {/* The rest waits for the first lists, so that nothing jumps while somebody reads. */}
        {(areas.data || areas.error) && (agent.data || agent.error) && (data || error) && <>
        {!!inquiries.length && <Section title="Investigations" description="Evidence that was collected about one place or one change, with its sources.">
          <ul className="divide-y divide-line text-[13.5px]">{inquiries.slice(0, 8).map((r) => <li key={r.report_id} className="flex flex-wrap items-baseline justify-between gap-x-4 py-2"><Link href={`/agent/?id=${r.report_id}`}>{r.title}</Link><span className="caption">{fmtDate(r.created_at)}</span></li>)}</ul>
          {inquiries.length > 8 && <p className="mt-2 text-[13px]"><Link href="/agent/">All investigations</Link></p>}
        </Section>}

        <Section title="Results of single analyses" description="The full protocol of each analysis, and its data for a spreadsheet or a map program.">
          <ErrorPanel error={error} onRetry={reload} compact />
          {data && !done.length && <p className="caption">No analysis has finished yet.</p>}
          {!!done.length && <ul className="divide-y divide-line">{done.slice(0, 12).map((j) => (
            <li key={j.investigation_id} className="flex flex-wrap items-baseline justify-between gap-x-6 gap-y-1 py-2.5 text-[13.5px]">
              <div><Link href={`/investigation/?id=${j.investigation_id}`} className="font-medium">{j.roi_name}</Link><p className="caption">{fmtDate(String(j.params.start))} to {fmtDate(String(j.params.end))}, {j.investigation_id}</p></div>
              <p className="flex flex-wrap gap-x-4 gap-y-1 text-[13px]"><a href={apiUrl(`/api/reports/${j.investigation_id}`)} target="_blank" rel="noreferrer" className="font-medium">Read</a>{DATA.map(([f, l]) => <a key={f} title={EXPORT_INFO[f].format} href={apiUrl(`/api/investigations/${j.investigation_id}/exports/${f}`)}>{l}</a>)}<Link href={`/investigation/?id=${j.investigation_id}&tab=report`}>All files</Link></p>
            </li>))}</ul>}
          {done.length > 12 && <p className="mt-2 text-[13px]"><Link href="/investigations/?state=finished">All finished analyses</Link></p>}
        </Section>

        <Section title="All stored changes" description="Every change of this project in one file. To download a part of them, filter the list of changes first.">
          <div className="flex flex-wrap gap-2"><LinkButton href={apiUrl("/api/events/export/csv")}>Table (CSV)</LinkButton><LinkButton href={apiUrl("/api/events/export/geojson")}>Map data (GeoJSON)</LinkButton><LinkButton href={apiUrl("/api/events/export/json")}>With history (JSON)</LinkButton><LinkButton href="/events/" variant="ghost">Filter first</LinkButton></div>
        </Section>
        <details className="panel p-4"><summary className="text-[14px] font-semibold">What each file contains</summary>
          <div className="mt-3 overflow-x-auto"><table className="data"><thead><tr><th>File</th><th>Format</th><th>Contains</th></tr></thead>
            <tbody>{Object.entries(EXPORT_INFO).map(([f, i]) => <tr key={f}><td className="font-medium">{i.label}<div className="caption font-mono">{f}</div></td><td className="whitespace-nowrap">{i.format}</td><td className="text-ink-2">{i.contains}</td></tr>)}</tbody></table></div></details>
        </>}
      </div>
    </div>
  );
}

function AreaCard({ r, reload }: { r: AreaReport; reload: () => void }) {
  const ready = r.files?.includes("report.pdf"), file = (f: string, dl = true) => apiUrl(`/api/area-reports/${r.report_id}/${f}${dl ? "?download=true" : ""}`);
  return (
    <article className="panel p-4">
      <div className="flex flex-wrap items-start justify-between gap-x-6 gap-y-2">
        <div><h2 className="text-[15px] font-semibold">{r.title}</h2><p className="caption">{fmtDateTime(r.created_at)}{r.created_by && r.created_by !== "local" ? `, ${r.created_by}` : ""}</p></div>
        {ready ? <div className="flex flex-wrap gap-2"><a href={file("report.html", false)} target="_blank" rel="noreferrer" className="inline-flex items-center rounded-[4px] bg-accent px-3 py-1 text-[13px] font-medium text-on-accent no-underline hover:bg-accent-strong">Read</a><LinkButton size="sm" href={file("report.pdf")}>PDF</LinkButton><LinkButton size="sm" href={file("report.json")}>Data (JSON)</LinkButton></div> : !isActive(r.status) && <Status value={r.status} />}
      </div>
      {!!r.summary?.length && <ul className="mt-2.5 max-w-3xl list-disc space-y-1 pl-5 text-[13.5px] text-ink-2">{r.summary.map((x) => <li key={x}>{x}</li>)}</ul>}
      {isActive(r.status) && r.job_id && <div className="mt-2"><JobProgress id={r.job_id} onDone={reload} /></div>}
      {r.error && <p className="mt-2 text-[13.5px] text-bad">{typeof r.error === "string" ? r.error : r.error.message}</p>}
    </article>
  );
}

function NewReport({ onDone, onClose }: { onDone: () => void; onClose: () => void }) {
  const [area, setArea] = useState<Area | null>(null);
  const [start, setStart] = useState("");
  const [end, setEnd] = useState("");
  const [kinds, setKinds] = useState<Family[]>([]);
  const [err, setErr] = useState<ApiError | null>(null);
  const [busy, setBusy] = useState(false);
  const make = async () => {
    if (!area) return;
    setBusy(true); setErr(null);
    try { await api("/api/actions/report", { method: "POST", json: { name: area.name, geometry: area.geometry, start: start || null, end: end || null, kinds } }); onDone(); } catch (e) { setErr(e as ApiError); setBusy(false); }
  };
  return (
    <Section title="New report" actions={<Button size="sm" variant="ghost" onClick={onClose}>Close</Button>}>
      <div className="space-y-4">
        <AreaChooser value={area} onChange={setArea} height={300} />
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          <Field label="Changes seen from (optional)"><input type="date" className="input" value={start} max={end || undefined} onChange={(e) => setStart(e.target.value)} /></Field>
          <Field label="Until (optional)"><input type="date" className="input" value={end} min={start || undefined} onChange={(e) => setEnd(e.target.value)} /></Field>
          <fieldset className="sm:col-span-2"><legend className="label mb-1.5">Kinds of change, all when none is marked</legend><div className="flex flex-wrap gap-x-4 gap-y-1 text-[13.5px]">{FAMILIES.map((f) => <label key={f.key} className="inline-flex items-center gap-1.5"><input type="checkbox" checked={kinds.includes(f.key)} onChange={(e) => setKinds(e.target.checked ? [...kinds, f.key] : kinds.filter((k) => k !== f.key))} />{f.label}</label>)}</div></fieldset>
        </div>
        <Button variant="primary" disabled={!area || busy} onClick={make}>{busy ? "Starting…" : "Make the report"}</Button>
        <ErrorPanel error={err} compact />
      </div>
    </Section>
  );
}
