import { useEffect, useRef } from "react";
import { useRunJob } from "@/api/hooks";
import { useStore } from "./store";

/** When the current run completes, initialise map date, comparison dates and default overlay from the run's own dates. */
export function useRunSync() {
  const { s, d } = useStore();
  const job = useRunJob(s.runId);
  const done = useRef<string | null>(null);
  useEffect(() => {
    const j = job.data;
    if (!j || j.status !== "completed" || !j.summary || done.current === j.job_id) return;
    done.current = j.job_id;
    d({ type: "runReady", dates: j.summary.dates, index: s.index, threshold: s.threshold });
  }, [job.data, d, s.index, s.threshold]);
}
