"use client";
import { useState } from "react";
import { api, ApiError } from "@/lib/api";
import { fmtDateTime } from "@/lib/format";
import { Button, ErrorPanel } from "./ui";

export type Scan = {
  total: number; completed: number; running: number; waiting: number; failed: number; cancelled: number; retrying: number; percent: number;
  stages: { part: number; stage: string | null; percent: number; started_at: string | null }[];
  updated_at: string; elapsed_s: number; seconds_left: number | null; estimate_from: "this scan" | "earlier scans" | null; seconds_per_part: number | null;
};

export const about = (s: number) => (s < 60 ? "less than a minute" : s < 5400 ? `about ${Math.round(s / 60)} min` : `about ${(s / 3600).toFixed(1)} hours`);
const exact = (s: number) => (s < 90 ? `${Math.round(s)} s` : s < 5400 ? `${Math.round(s / 60)} min` : `${(s / 3600).toFixed(1)} h`);

/** Where a scan stands, counted from the stored parts. It reads the same after a restart of the server or a reload of the page. */
export default function ScanProgress({ id, scan, active, canRetry, onRetry }: { id: string; scan: Scan; active: boolean; canRetry?: boolean; onRetry?: () => void }) {
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<ApiError | null>(null);
  const lost = scan.failed + scan.cancelled;
  const seg = (n: number, c: string) => (n > 0 ? <span className={c} style={{ width: `${(100 * n) / scan.total}%` }} /> : null);
  const count = (label: string, n: number, dot: string) => <div className="min-w-[78px]"><div className="num text-[18px] font-semibold leading-6">{n}</div><div className="caption flex items-center gap-1.5"><span className={`h-2 w-2 rounded-full ${dot}`} />{label}</div></div>;
  return (
    <div className="max-w-3xl" role="status">
      <div className="mb-1.5 flex items-baseline justify-between gap-3">
        <span className="text-[14px]">{active ? (scan.seconds_left != null ? <>Time left: <b>{about(scan.seconds_left)}</b></> : "The time left is known after the first part") : lost ? `${scan.completed} of ${scan.total} parts have a result` : "Every part has a result"}</span>
        <span className="num text-[18px] font-semibold">{Math.round(scan.percent)} %</span>
      </div>
      <div className="flex h-2.5 overflow-hidden rounded-full bg-line" aria-hidden>{seg(scan.completed, "bg-ok")}{seg(scan.running, "animate-pulse bg-accent")}{seg(lost, "bg-bad")}</div>
      <div className="mt-3 flex flex-wrap gap-x-5 gap-y-2">{count("parts", scan.total, "bg-ink")}{count("done", scan.completed, "bg-ok")}{count("running", scan.running, "bg-accent")}{count("waiting", scan.waiting, "bg-line")}{count("without result", lost, "bg-bad")}</div>
      {scan.stages.length > 0 && <ul className="mt-3 space-y-1 border-l-2 border-accent pl-3 text-[14px]">{scan.stages.map((s) => <li key={s.part}>Part {s.part}: {s.stage || "Starting"} <span className="num text-muted">({s.percent} %)</span></li>)}</ul>}
      <p className="caption mt-2">
        Last update {fmtDateTime(scan.updated_at)}.{scan.seconds_per_part != null && ` One part takes ${exact(scan.seconds_per_part)} on average.`}
        {active && scan.estimate_from && ` The time left is calculated from ${scan.estimate_from === "this scan" ? "the finished parts of this scan" : "earlier scans on this server"}.`}
        {scan.retrying > 0 && ` ${scan.retrying} ${scan.retrying === 1 ? "part is" : "parts are"} tried again.`}
        {active && " Finished parts are stored, so the scan goes on where it was after a restart."}
      </p>
      {!active && lost > 0 && canRetry && <div className="mt-3"><Button size="sm" disabled={busy} onClick={() => { setBusy(true); setErr(null); api(`/api/large-areas/${id}/retry`, { method: "POST" }).then(() => onRetry?.()).catch(setErr).finally(() => setBusy(false)); }}>{`Try the ${lost === 1 ? "missing part" : `${lost} missing parts`} again`}</Button></div>}
      <ErrorPanel error={err} compact />
    </div>
  );
}
