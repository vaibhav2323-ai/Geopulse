"use client";
import { useState } from "react";
import AreaChooser, { Area } from "@/components/AreaChooser";
import ReportMaker from "@/components/ReportMaker";
import { useCanEdit } from "@/lib/auth";
import { Empty, ErrorPanel, LinkButton, Loading, PageHeader, Section, Status } from "@/components/ui";
import { apiUrl } from "@/lib/api";
import { EXPORT_INFO } from "@/lib/exports";
import { fmtDate } from "@/lib/format";
import { useApi } from "@/lib/hooks";
import type { Job, Page } from "@/lib/types";

type AreaReport = { report_id: string; title: string; status: string; created_by: string | null; created_at: string; summary?: string[]; files?: string[]; error?: { message?: string } | string };

export default function Reports() {
  const canEdit = useCanEdit();
  const [area, setArea] = useState<Area | null>(null);
  const areas = useApi<AreaReport[]>("/api/area-reports");
  const { data, error, loading, reload } = useApi<Page<Job>>("/api/investigations?page_size=50");
  const done = data?.items.filter((j) => j.status === "succeeded" && j.results_available) || [];
  return (
    <div>
      <PageHeader title="Reports" description="Reports on an area, full results of single analyses, and exports of all stored changes." />
      {canEdit && <div className="mb-4"><Section title="New report" description="A report on a scanned area, as a web page and a PDF. For one change, open it on the map and make the report there.">
        <AreaChooser value={area} onChange={setArea} height={300} scanned />
        <div className="mt-4"><ReportMaker name={area?.name} geometry={area?.geometry} onDone={areas.reload} /></div></Section></div>}
      <ErrorPanel error={error} onRetry={reload} />
      {loading && <Loading />}
      <div className="space-y-4">
        <Section title="Your reports" description="Each one is kept as a web page, a PDF and a data file with every number.">
          <ErrorPanel error={areas.error} onRetry={areas.reload} compact />
          {areas.data?.length === 0 && <Empty title="No reports yet">Choose an area above, or ask the assistant on the map for a report.</Empty>}
          {!!areas.data?.length && <ul>{areas.data.map((r) => (
            <li key={r.report_id} className="flex flex-wrap items-start justify-between gap-x-6 gap-y-1 border-b border-line py-2.5 last:border-0">
              <div className="min-w-0 max-w-[620px]"><p className="font-medium">{r.title}</p><p className="text-[14px] text-ink-2">{r.summary?.[0]}</p><p className="caption">{fmtDate(r.created_at)}{r.created_by ? `, ${r.created_by}` : ""}</p></div>
              {r.files?.includes("report.pdf") ? <p className="flex gap-4 text-[14.5px]"><a href={apiUrl(`/api/area-reports/${r.report_id}/report.html`)} target="_blank" rel="noreferrer">Open</a><a href={apiUrl(`/api/area-reports/${r.report_id}/report.pdf?download=true`)}>PDF</a><a href={apiUrl(`/api/area-reports/${r.report_id}/report.json?download=true`)}>Data</a></p> : <Status value={r.status} />}
            </li>))}</ul>}
        </Section>
        <Section title="Results of single analyses">
          {data && done.length === 0 && <Empty title="No finished investigations yet">Reports appear here once an analysis completes.</Empty>}
          {done.length > 0 && (
            <table className="data">
              <thead><tr><th>Area</th><th>Period</th><th>Index</th><th>Status</th><th>Report</th><th>Data</th></tr></thead>
              <tbody>{done.map((j) => (
                <tr key={j.investigation_id}>
                  <td className="font-medium">{j.roi_name}<div className="caption font-mono">{j.investigation_id}</div></td>
                  <td className="whitespace-nowrap">{fmtDate(String(j.params.start))} – {fmtDate(String(j.params.end))}</td>
                  <td>{String(j.params.index).toUpperCase()}</td>
                  <td><Status value={j.status} /></td>
                  <td><a href={apiUrl(`/api/reports/${j.investigation_id}`)} target="_blank" rel="noreferrer">Open HTML</a></td>
                  <td className="whitespace-nowrap">
                    {["run.json", "events.geojson", "time_series.csv", "change_classes.tif"].map((f) => <a key={f} className="mr-3" href={apiUrl(`/api/investigations/${j.investigation_id}/exports/${f}`)}>{EXPORT_INFO[f].format.split(" ")[0]}</a>)}
                    <a href={`/investigation/?id=${j.investigation_id}&tab=report`}>All…</a>
                  </td>
                </tr>
              ))}</tbody>
            </table>
          )}
        </Section>
        <Section title="Event register" description="All Change Events from every investigation, including older ones created by the Streamlit dashboard.">
          <div className="flex flex-wrap gap-2">
            <LinkButton href={apiUrl("/api/events/export/geojson")}>All events (GeoJSON)</LinkButton>
            <LinkButton href={apiUrl("/api/events/export/json")}>All events with history (JSON)</LinkButton>
          </div>
        </Section>
        <Section title="What each file contains">
          <table className="data"><thead><tr><th>File</th><th>Format</th><th>Contains</th></tr></thead>
            <tbody>{Object.entries(EXPORT_INFO).map(([f, i]) => <tr key={f}><td className="font-medium">{i.label}<div className="caption font-mono">{f}</div></td><td className="whitespace-nowrap">{i.format}</td><td className="text-ink-2">{i.contains}</td></tr>)}</tbody></table>
        </Section>
      </div>
    </div>
  );
}
