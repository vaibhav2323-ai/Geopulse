"use client";
import { useRouter, useSearchParams } from "next/navigation";
import { useState } from "react";
import { EventTable } from "./Investigation";
import { Button, Empty, ErrorPanel, Explain, LinkButton, Loading, PageHeader, Section } from "@/components/ui";
import { apiUrl } from "@/lib/api";
import { humanize } from "@/lib/format";
import { useApi } from "@/lib/hooks";
import type { EventSummary, Meta, Page } from "@/lib/types";

export default function Events({ advanced = false }: { advanced?: boolean }) {
  const router = useRouter();
  const meta = useApi<Meta>("/api/meta");
  const roi = useSearchParams().get("roi") || "";
  const [state, setState] = useState("");
  const [review, setReview] = useState("");
  const [category, setCategory] = useState("");
  const [page, setPage] = useState(1);
  const qs = new URLSearchParams({ page: String(page), page_size: "25", ...(state && { state }), ...(review && { review_status: review }), ...(category && { category }), ...(roi && { roi_id: roi }) });
  const { data, error, loading, reload } = useApi<Page<EventSummary>>(`/api/events?${qs}`);
  return (
    <div>
      <PageHeader
        kicker={advanced ? "Advanced Workspace" : undefined}
        title={advanced ? "Event management" : "Change events"}
        description="The persistent register of detected changes across all investigations. Open an event to see its history, evidence and review status."
        actions={<><LinkButton size="sm" href={apiUrl("/api/events/export/geojson")}>Export GeoJSON</LinkButton>{advanced && <LinkButton size="sm" href={apiUrl("/api/events/export/json")}>Export JSON with history</LinkButton>}</>}
      />
      <div className="mb-3 flex flex-wrap items-end gap-3">
        <label className="text-[13px]"><span className="label block">Lifecycle</span>
          <select className="input !w-44" value={state} onChange={(e) => { setState(e.target.value); setPage(1); }}><option value="">All</option>{meta.data?.lifecycle_states.map((s) => <option key={s} value={s}>{humanize(s)}</option>)}</select></label>
        <label className="text-[13px]"><span className="label block">Review</span>
          <select className="input !w-44" value={review} onChange={(e) => { setReview(e.target.value); setPage(1); }}><option value="">All</option>{meta.data?.review_statuses.map((s) => <option key={s} value={s}>{humanize(s)}</option>)}</select></label>
        <label className="text-[13px]"><span className="label block">Signal</span>
          <select className="input !w-72" value={category} onChange={(e) => { setCategory(e.target.value); setPage(1); }}><option value="">All</option>{meta.data && Object.entries(meta.data.signal_labels).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select></label>
      </div>
      {roi && <p className="caption mb-2">Showing events of saved area <code>{roi}</code>. <a href={advanced ? "/advanced/events/" : "/events/"}>Show all areas</a></p>}
      <ErrorPanel error={error} onRetry={reload} />
      {loading && <Loading />}
      {data && data.total === 0 && <Empty title={state || review || category ? "No events match these filters" : "The event register is empty"} action={!state && !review && !category ? <LinkButton href="/new/" variant="primary">Run an investigation</LinkButton> : undefined}>Events are created automatically when an analysis finds changed patches.</Empty>}
      {data && data.total > 0 && (
        <Section>
          <EventTable events={data.items} onOpen={(id) => router.push(advanced ? `/advanced/event/?id=${id}` : `/event/?id=${id}`)} />
          <div className="mt-3 flex items-center gap-2 text-[13px]">
            <Button size="sm" disabled={page <= 1} onClick={() => setPage(page - 1)}>Previous</Button>
            <span className="text-muted">Page {page} of {Math.max(1, Math.ceil(data.total / data.page_size))} · {data.total} events</span>
            <Button size="sm" disabled={page * data.page_size >= data.total} onClick={() => setPage(page + 1)}>Next</Button>
          </div>
          <Explain title="How to read this table">
            <p><strong>Signal</strong> is the spectral change (e.g. vegetation-loss signal), not a verified land-use class. <strong>First / last observed</strong> are the later image dates of the earliest and latest detections. <strong>Dates</strong> is the number of distinct image dates that support the event; one date means single-pair support.</p>
          </Explain>
        </Section>
      )}
    </div>
  );
}
