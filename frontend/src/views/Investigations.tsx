"use client";
import Link from "@/components/Link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { Button, Empty, ErrorPanel, LinkButton, Loading, PageHeader, Section, Status } from "@/components/ui";
import { fmtDate, fmtDateTime } from "@/lib/format";
import { useApi, usePoll } from "@/lib/hooks";
import type { Job, Page } from "@/lib/types";

type AreaScan = { job_id: string; name: string | null; status: string; progress: number; message: string | null; created_at: string };

export default function Investigations() {
  const [page, setPage] = useState(1);
  const router = useRouter();
  const { data, error, loading, reload } = useApi<Page<Job>>(`/api/investigations?page=${page}&page_size=25`);
  const asked = usePoll<AreaScan[]>("/api/large-areas?limit=20", (d) => !!d?.some((x) => x.status === "running" || x.status === "queued"), 5000);
  const scans = asked.data || [], ready = !!asked.data || !!asked.error;       // both lists come together, so nothing jumps
  return (
    <div>
      <PageHeader title="Analyses" description="Every analysis of this project, newest first. Open one for its images, maps and numbers." actions={<LinkButton href="/new/" variant="primary">New analysis</LinkButton>} />
      <ErrorPanel error={error} onRetry={reload} />
      {(loading || !ready) && <Loading />}
      {ready && data && data.items.length === 0 && <Empty title="No analysis yet" action={<LinkButton href="/new/" variant="primary">Start one</LinkButton>} />}
      {data && scans.length > 0 && <div className="mb-4"><Section title="Area scans" description="A scan looks at a whole area in parts. Open one for its progress, the time left and parts without a result.">
        <table className="data">
          <thead><tr><th>Area</th><th>Status</th><th className="w-[28%]">Progress</th><th>Started</th></tr></thead>
          <tbody>{scans.map((j) => <tr key={j.job_id} className="clickable" onClick={() => router.push(`/large-areas/?id=${j.job_id}`)}>
            <td className="font-medium"><Link href={`/large-areas/?id=${j.job_id}`} onClick={(x) => x.stopPropagation()}>{j.name}</Link></td><td><Status value={j.status} /></td>
            <td><span className="flex items-center gap-2"><span aria-hidden className="h-1.5 w-full max-w-[160px] overflow-hidden rounded-full bg-line"><span className="block h-full bg-accent" style={{ width: `${Math.round(100 * (j.status === "succeeded" ? 1 : j.progress))}%` }} /></span><span className="caption">{j.message}</span></span></td>
            <td className="caption whitespace-nowrap">{fmtDateTime(j.created_at)}</td></tr>)}</tbody>
        </table>
      </Section></div>}
      {ready && data && data.items.length > 0 && (
        <Section title={scans.length > 0 ? "Single analyses and parts of scans" : undefined}>
          <table className="data">
            <thead><tr><th>Area</th><th>Search period</th><th>Source</th><th>Index</th><th>Status</th><th>Started</th><th>ID</th></tr></thead>
            <tbody>
              {data.items.map((j) => (
                <tr key={j.investigation_id} className="clickable" tabIndex={0} onClick={() => router.push(`/investigation/?id=${j.investigation_id}`)} onKeyDown={(k) => k.key === "Enter" && router.push(`/investigation/?id=${j.investigation_id}`)}>
                  <td className="font-medium">{j.roi_name}</td>
                  <td className="whitespace-nowrap">{fmtDate(String(j.params.start))} – {fmtDate(String(j.params.end))}</td>
                  <td>{/^sentinel-2/.test(String(j.params.sensor)) ? "Sentinel-2" : String(j.params.sensor)}</td>
                  <td>{String(j.params.index || "").toUpperCase()}</td>
                  <td><Status value={j.status} />{j.status === "failed" && <div className="caption max-w-xs">{j.error?.message}</div>}</td>
                  <td className="caption whitespace-nowrap">{fmtDateTime(j.created_at)}</td>
                  <td className="font-mono text-[13px] text-muted">{j.investigation_id}</td>
                </tr>
              ))}
            </tbody>
          </table>
          <div className="mt-3 flex items-center gap-2 text-[14px]">
            <Button size="sm" disabled={page <= 1} onClick={() => setPage(page - 1)}>Previous</Button>
            <span className="text-muted">Page {page} of {Math.max(1, Math.ceil(data.total / data.page_size))} · {data.total} total</span>
            <Button size="sm" disabled={page * data.page_size >= data.total} onClick={() => setPage(page + 1)}>Next</Button>
          </div>
        </Section>
      )}
    </div>
  );
}
