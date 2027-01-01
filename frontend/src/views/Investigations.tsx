"use client";
import Link from "@/components/Link";
import { useRouter, useSearchParams } from "next/navigation";
import { useState } from "react";
import { partsText } from "@/components/Topbar";
import { Bar, Button, Empty, ErrorPanel, LinkButton, Loading, PageHeader, Pager, Segmented, Status } from "@/components/ui";
import { api, ApiError } from "@/lib/api";
import { useCanEdit } from "@/lib/auth";
import { fmt, fmtDate, fmtDateTime, fmtDuration, fmtInt } from "@/lib/format";
import { usePoll } from "@/lib/hooks";
import type { Bbox } from "@/lib/types";

type Tiles = { total: number; done: number; failed: number; waiting: number; running: number };
type Row = { job_id: string; kind: "investigation" | "large_area"; status: string; progress: number; message: string | null; run_id: string | null; created_by: string | null; created_at: string; started_at: string | null; finished_at: string | null; start: string | null; end: string | null; methods: string[]; name: string | null; area_km2: number | null; bbox: Bbox | null; error: { message?: string; hint?: string } | null; link: string; changes: number; changes_ha: number; tiles: Tiles | null };
type State = "active" | "finished" | "stopped";
type Data = { items: Row[]; total: number; page: number; page_size: number; counts: Record<State, number> };
const WORD: Record<string, string> = { succeeded: "Finished", running: "Running", queued: "Waiting", failed: "Failed", cancelled: "Cancelled", interrupted: "Interrupted" };

/** Every analysis and every scan of the project: where, when, how, how long it took and what came out. */
export default function Analyses() {
  const router = useRouter(), params = useSearchParams(), canEdit = useCanEdit();
  const state = (params.get("state") as State | null) || null, q = params.get("q") || "", page = +(params.get("page") || 1);
  const [typed, setTyped] = useState(q);
  const [err, setErr] = useState<ApiError | null>(null);
  const go = (v: Record<string, string | number | null>) => { const p = new URLSearchParams(); for (const [k, x] of Object.entries({ state, q, page: 1, ...v })) if (x && !(k === "page" && x === 1)) p.set(k, String(x)); router.replace(`/investigations/${p.size ? `?${p}` : ""}`, { scroll: false }); };
  const qs = new URLSearchParams({ page: String(page), page_size: "20", ...(state && { state }), ...(q && { q }) });
  const { data, error, loading, reload } = usePoll<Data>(`/api/analyses?${qs}`, (d) => !!d && d.counts.active > 0, 5000);
  const c = data?.counts, all = c ? c.active + c.finished + c.stopped : 0;
  return (
    <div>
      <PageHeader title="Analyses" description="Each analysis compares satellite images of one area over time and stores the changes it finds." actions={canEdit ? <><LinkButton href="/large-areas/">Scan a large area</LinkButton><LinkButton href="/new/" variant="primary">New analysis</LinkButton></> : undefined} />
      <ErrorPanel error={error || err} onRetry={reload} />
      {!data && loading && <Loading />}
      {c && !all && !q && <Empty title="No analysis was started yet" action={canEdit ? <LinkButton href="/new/" variant="primary">Start the first one</LinkButton> : undefined}>Choose an area and a period. GeoPulse finds the images, compares them and lists what changed.</Empty>}
      {data && c && (all > 0 || q) && <>
        <div className="mb-3 flex flex-wrap items-center gap-3">
          <div className="max-w-full overflow-x-auto"><Segmented label="Which analyses" value={state || "all"} onChange={(v) => go({ state: v === "all" ? null : v })} options={[{ key: "all", label: `All ${fmtInt(all)}` }, { key: "active", label: `In progress ${fmtInt(c.active)}` }, { key: "finished", label: `Finished ${fmtInt(c.finished)}` }, { key: "stopped", label: `Not finished ${fmtInt(c.stopped)}` }]} /></div>
          <form className="flex gap-2" onSubmit={(e) => { e.preventDefault(); go({ q: typed.trim() || null }); }}><input className="input !w-52" type="search" aria-label="Search by area or number" placeholder="Area or number" value={typed} onChange={(e) => { setTyped(e.target.value); if (!e.target.value && q) go({ q: null }); }} /><Button type="submit">Search</Button></form>
        </div>
        {!data.items.length ? <p className="panel p-4 text-[13.5px] text-ink-2">{state === "active" ? "Nothing is running at the moment." : "No analysis matches this choice."}</p> : <ul className="panel divide-y divide-line">{data.items.map((r) => <Item key={r.job_id} r={r} canEdit={canEdit} onChange={reload} onError={setErr} />)}</ul>}
        <Pager page={page} size={data.page_size} total={data.total} onChange={(p) => go({ page: p })} />
      </>}
    </div>
  );
}

function Item({ r, canEdit, onChange, onError }: { r: Row; canEdit: boolean; onChange: () => void; onError: (e: ApiError) => void }) {
  const on = r.status === "queued" || r.status === "running", t = r.tiles;
  return (
    <li className="grid gap-x-6 gap-y-1.5 px-4 py-3 md:grid-cols-[minmax(0,1.5fr)_minmax(0,1.2fr)_minmax(0,1.2fr)]">
      <div className="min-w-0">
        <h2 className="text-[14.5px] font-semibold"><Link href={r.link} className="text-ink no-underline hover:text-accent">{r.name || r.job_id}</Link></h2>
        <p className="text-[13px] text-ink-2">{r.kind === "large_area" ? "Scan in parts" : "One area"}{r.area_km2 != null && `, ${fmt(r.area_km2, r.area_km2 < 10 ? 1 : 0)} km²`}</p>
        <p className="caption">{r.job_id}{r.created_by && r.created_by !== "local" ? `, started by ${r.created_by}` : ""}</p>
      </div>
      <dl className="text-[13px] [&_dt]:sr-only">
        <dt>Period</dt><dd className="num">{fmtDate(r.start)} to {fmtDate(r.end)}</dd>
        <dt>Methods</dt><dd className="text-ink-2">{r.methods.join(", ")}</dd>
        <dt>Time</dt><dd className="caption">{r.finished_at ? `${fmtDateTime(r.finished_at)}, took ${fmtDuration(r.started_at || r.created_at, r.finished_at)}` : `Started ${fmtDateTime(r.started_at || r.created_at)}`}</dd>
      </dl>
      <div className="min-w-0 text-[13px]">
        <p className="flex flex-wrap items-baseline justify-between gap-x-3"><Status value={r.status} label={WORD[r.status] || r.status} />{on && <span className="num text-ink-2">{Math.round(r.progress * 100)} %</span>}</p>
        {on && <div className="mt-1.5"><Bar share={r.progress} failed={t ? t.failed / t.total : 0} /><p className="caption mt-1 line-clamp-2">{t ? partsText(t) : r.message}</p></div>}
        {r.status === "succeeded" && (r.changes ? <p className="mt-0.5"><Link href={r.run_id ? `/events/?run=${r.run_id}` : r.link}>{fmtInt(r.changes)} {r.changes === 1 ? "change" : "changes"}</Link><span className="text-ink-2">, {fmt(r.changes_ha, 1)} ha added up</span></p> : <p className="mt-0.5 text-ink-2">{r.methods[0]?.startsWith("Yearly") ? "Land-cover comparison, no single changes" : "No change found"}</p>)}
        {r.status === "succeeded" && !!t?.failed && <p className="text-warn">{t.failed} of {t.total} parts failed, so the area is not complete.</p>}
        {!on && r.status !== "succeeded" && <p className="mt-0.5 text-ink-2">{r.error?.message || r.message}{r.error?.hint ? ` ${r.error.hint}` : ""}</p>}
        {on && canEdit && <button className="mt-1 text-[12.5px] text-accent" aria-label={`Cancel the analysis of ${r.name}`} onClick={() => api(`/api/jobs/${r.job_id}/cancel`, { method: "POST" }).then(onChange).catch(onError)}>Cancel</button>}
      </div>
    </li>
  );
}
