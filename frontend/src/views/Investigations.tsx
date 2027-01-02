"use client";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { Button, Empty, ErrorPanel, LinkButton, Loading, PageHeader, Section, Status } from "@/components/ui";
import { fmtDate, fmtDateTime } from "@/lib/format";
import { useApi } from "@/lib/hooks";
import type { Job, Page } from "@/lib/types";

export default function Investigations() {
  const [page, setPage] = useState(1);
  const router = useRouter();
  const { data, error, loading, reload } = useApi<Page<Job>>(`/api/investigations?page=${page}&page_size=25`);
  return (
    <div>
      <PageHeader title="Analyses" description="Every analysis of this project, newest first. Open one for its images, maps and numbers." actions={<LinkButton href="/new/" variant="primary">New analysis</LinkButton>} />
      <ErrorPanel error={error} onRetry={reload} />
      {loading && <Loading />}
      {data && data.items.length === 0 && <Empty title="No analysis yet" action={<LinkButton href="/new/" variant="primary">Start one</LinkButton>} />}
      {data && data.items.length > 0 && (
        <Section>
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
