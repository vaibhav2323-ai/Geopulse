"use client";
import { useEffect, useRef } from "react";
import { usePoll } from "@/lib/hooks";
import ScanProgress, { Scan } from "./ScanProgress";
import { Button, ErrorPanel } from "./ui";
import { api, ApiError } from "@/lib/api";

export type BgJob = { job_id: string; kind: string; status: string; progress: number; message: string | null; error: { message: string; hint?: string; detail?: string } | null; created_at: string; finished_at: string | null; name: string | null; created_by: string | null; scan?: Scan | null };
export const isActive = (s?: string) => s === "queued" || s === "running";

/** Live progress of one background job; `onDone` fires once when it ends. */
export default function JobProgress({ id, onDone, onStep, canCancel = true }: { id: string; onDone: (j: BgJob) => void; /** Called when one more part of the work is ready. */ onStep?: () => void; canCancel?: boolean }) {
  const { data: j, error, reload } = usePoll<BgJob>(`/api/jobs/${id}`, (d) => !d || isActive(d.status), 1500);
  const ended = j && !isActive(j.status) ? j.status : null;
  useEffect(() => {
    if (ended && j) onDone(j);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [ended]);
  const text = j?.message, last = useRef<string | null | undefined>(undefined);
  useEffect(() => {
    if (text && last.current && last.current !== text && onStep) onStep();
    last.current = text;
  }, [text, onStep]);
  if (error) return <ErrorPanel error={error} onRetry={reload} compact />;
  if (!j) return null;
  if (j.status === "failed" || j.status === "interrupted") return <ErrorPanel compact error={new ApiError(500, { code: j.status, message: j.error?.message || j.message || "The job did not finish.", hint: j.error?.hint, detail: j.error?.detail })} />;
  if (!isActive(j.status)) return null;
  return (
    <div className="max-w-2xl" role="status">
      {j.scan ? <ScanProgress id={id} scan={j.scan} active /> : <><div className="mb-1 flex justify-between gap-3 text-[14px]"><span>{j.status === "queued" ? "Waiting for a free worker" : j.message}</span><span className="num text-muted">{Math.round(j.progress * 100)} %</span></div>
      <div className="h-2 overflow-hidden rounded-full bg-line"><div className="h-full bg-accent transition-all" style={{ width: `${Math.max(3, j.progress * 100)}%` }} /></div></>}
      <div className="mt-2 flex items-center justify-between">
        <span className="caption">You can leave this page. The work goes on in the background.</span>
        {canCancel && <Button size="sm" variant="ghost" onClick={() => api(`/api/jobs/${id}/cancel`, { method: "POST" }).then(reload)}>Cancel</Button>}
      </div>
    </div>
  );
}
