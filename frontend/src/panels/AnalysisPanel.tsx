import { useMutation } from "@tanstack/react-query";
import { api } from "@/api/client";
import { useIndices, useLegends, useRunJob, useSensors } from "@/api/hooks";
import type { Job } from "@/api/types";
import { Button } from "@/components/ui/button";
import { Field, Select } from "@/components/ui/field";
import { Empty, ErrorNote, KV, Section } from "@/components/ui/section";
import { TERMS } from "@/lib/terms";
import { fmtDate } from "@/lib/utils";
import { MultiDateView, PairsView } from "./CompareExtras";
import { searchInputsKey, type State, useStore } from "@/state/store";

export function AnalysisPanel() {
  const { s, d } = useStore();
  const indices = useIndices();
  const sensors = useSensors();
  const legends = useLegends();
  const job = useRunJob(s.runId);
  const supported = sensors.data?.find((x) => x.key === s.search?.sensor)?.supported_indices ?? indices.data?.map((i) => i.key) ?? [];
  const idxOpts = (indices.data ?? []).filter((i) => supported.includes(i.key)).map((i) => ({ value: i.key, label: i.label }));
  const stale = !!s.search && s.searchKey !== searchInputsKey(s);
  const start = useMutation({
    mutationFn: (force: boolean) => api.post<Job>("/runs", {
      search_id: s.search!.search_id, selected_ids: s.selectedIds, index: s.index, extra_indices: s.extraIndices, threshold: s.threshold,
      pair_mode: s.pairMode, resolution_m: s.resolution, min_pixels: s.minPixels, min_clear_fraction: s.minClear,
      strategy: s.strategy, max_observations: s.maxObs, season_months: s.season, force }),
    onSuccess: (j) => d({ type: "runStarted", runId: j.run_id ?? j.job_id }),
  });
  const j = job.data;
  const dates = j?.summary?.dates ?? [];
  const running = j && (j.status === "queued" || j.status === "running");
  const set = (patch: Partial<State>) => d({ type: "set", patch });

  return (
    <div>
      <Section title="Analysis settings">
        {!s.search && <Empty>Search satellite images first.</Empty>}
        <div className="grid grid-cols-2 gap-2">
          <Field label="Main measure" className="col-span-2" tip={indices.data?.find((i) => i.key === s.index)?.help_text}>
            <Select value={s.index} onChange={(v) => set({ index: v, extraIndices: s.extraIndices.filter((x) => x !== v) })} options={idxOpts.length ? idxOpts : [{ value: s.index, label: s.index }]} />
          </Field>
          <Field label="Also calculate" className="col-span-2">
            <div className="flex flex-wrap gap-1">{idxOpts.filter((o) => o.value !== s.index).map((o) => (
              <label key={o.value} className="flex items-center gap-1 rounded-sm border border-line px-1.5 py-0.5 text-[11px]">
                <input type="checkbox" checked={s.extraIndices.includes(o.value)} onChange={() => set({ extraIndices: s.extraIndices.includes(o.value) ? s.extraIndices.filter((x) => x !== o.value) : [...s.extraIndices, o.value] })} />{o.label}
              </label>))}</div>
          </Field>
          <Field label={`${TERMS.threshold.label}: ${s.threshold}`} className="col-span-2" tip={TERMS.threshold.tech}>
            <input type="range" min={0.05} max={0.6} step={0.01} value={s.threshold} onChange={(e) => set({ threshold: Number(e.target.value) })} />
          </Field>
          <Field label="Compare images" tip="Which image pairs the event detection uses">
            <Select value={s.pairMode} onChange={(v) => set({ pairMode: v })} options={[{ value: "consecutive", label: "Each with previous" }, { value: "baseline", label: "Each with first" }, { value: "first_last", label: "First with last" }]} />
          </Field>
          <Field label="Resolution (m)" tip="Analysis grid cell size; empty = sensor native resolution">
            <input type="number" min={5} max={120} className="tm-field" value={s.resolution ?? ""} placeholder="native" onChange={(e) => set({ resolution: e.target.value ? Number(e.target.value) : null })} />
          </Field>
          <Field label="Min patch (pixels)" tip="Smallest connected change area kept as a detection"><input type="number" min={1} max={500} className="tm-field" value={s.minPixels} onChange={(e) => set({ minPixels: Number(e.target.value) })} /></Field>
          <Field label="Min clear fraction" tip="Images with a smaller cloud-free share of the area are skipped"><input type="number" min={0.05} max={1} step={0.05} className="tm-field" value={s.minClear} onChange={(e) => set({ minClear: Number(e.target.value) })} /></Field>
        </div>
        <div className="mt-2.5 flex gap-1.5">
          <Button variant="primary" className="flex-1" data-testid="run-btn" disabled={!s.search || stale || s.selectedIds.length < 2 || start.isPending || !!running} onClick={() => start.mutate(false)}>
            {running ? "Analysing…" : `Analyse ${s.selectedIds.length} images`}
          </Button>
          {j?.status === "completed" && <Button onClick={() => start.mutate(true)} disabled={start.isPending}>Run again</Button>}
        </div>
        {stale && <p className="mt-1 text-[11px] text-warn">Search settings changed; search again first.</p>}
        {start.error && <div className="mt-1.5"><ErrorNote error={start.error} /></div>}
        {j && <RunStatus job={j} />}
        {job.error && <ErrorNote error={job.error} />}
      </Section>

      {j?.status === "completed" && dates.length >= 2 && (
        <Section title={TERMS.compare.label}>
          <div className="grid grid-cols-2 gap-2">
            <Field label="Earlier date"><Select value={s.cmpA ?? ""} onChange={(v) => set({ cmpA: v })} options={dates.slice(0, -1).map((x) => ({ value: x, label: fmtDate(x) }))} /></Field>
            <Field label="Later date"><Select value={s.cmpB ?? ""} onChange={(v) => set({ cmpB: v })} options={dates.slice(1).map((x) => ({ value: x, label: fmtDate(x) }))} /></Field>
            {s.cmpA && s.cmpB && s.cmpA >= s.cmpB && <p className="col-span-2 text-[11px] text-warn">The later date must be after the earlier date.</p>}
            <Field label="Measure"><Select value={s.cmpIndex ?? s.index} onChange={(v) => set({ cmpIndex: v })} options={idxOpts.filter((o) => o.value === s.index || s.extraIndices.includes(o.value))} /></Field>
            <Field label="Regions grid"><Select value={s.grid} onChange={(v) => set({ grid: v })} options={[{ value: "3x3", label: "3 × 3" }, { value: "5x5", label: "5 × 5" }]} /></Field>
            <Field label={`${TERMS.threshold.label}: ${s.cmpThreshold ?? s.threshold}`} className="col-span-2" tip={TERMS.threshold.tech}>
              <input type="range" min={0.05} max={0.6} step={0.01} value={s.cmpThreshold ?? s.threshold} onChange={(e) => set({ cmpThreshold: Number(e.target.value) })} />
            </Field>
            <Field label={<span className="flex items-center gap-1"><input type="checkbox" checked={s.moderateOn} onChange={(e) => set({ moderateOn: e.target.checked })} />{TERMS.moderate.label}: {s.moderate}</span>} className="col-span-2" tip={TERMS.moderate.tech}>
              <input type="range" min={0.02} max={0.5} step={0.01} value={s.moderate} disabled={!s.moderateOn} onChange={(e) => set({ moderate: Number(e.target.value) })} />
            </Field>
            {s.moderateOn && s.cmpThreshold !== null && s.moderate >= s.cmpThreshold && <p className="col-span-2 text-[11px] text-warn">Moderate level must be below the significant level; moderate class is off.</p>}
            <Field label="Colours" className="col-span-2"><Select value={s.palette} onChange={(v) => set({ palette: v })} options={Object.keys(legends.data?.palettes ?? { [s.palette]: 1 }).map((p) => ({ value: p, label: p }))} /></Field>
            <label className="flex items-center gap-1.5 text-[11.5px]"><input type="checkbox" checked={s.showUnchanged} onChange={(e) => set({ showUnchanged: e.target.checked })} />Show unchanged</label>
            <Field label="Outline min patch"><input type="number" min={1} max={500} className="tm-field" value={s.minPatch} onChange={(e) => set({ minPatch: Number(e.target.value) })} /></Field>
          </div>
          <div className="mt-2.5">
            <span className="tm-label">Map view</span>
            <div className="mt-1 grid grid-cols-3 gap-1">
              {([["map", "Overlay"], ["swipe", "Swipe"], ["side", "Side by side"]] as const).map(([v, l]) => (
                <Button key={v} size="sm" variant={s.compareView === v ? "primary" : "default"} onClick={() => set({ compareView: v, overlay: v === "map" ? "classes" : s.overlay })}>{l}</Button>
              ))}
            </div>
          </div>
        </Section>
      )}
      {j?.status === "completed" && dates.length >= 2 && <MultiDateView dates={dates} />}
      {j?.status === "completed" && <PairsView />}
    </div>
  );
}

function RunStatus({ job }: { job: Job }) {
  const pct = job.progress !== null ? Math.round(job.progress * 100) : null;
  return (
    <div className="mt-2 rounded-sm border border-line bg-surface-2 p-2" data-testid="run-status">
      <div className="flex items-center justify-between text-[11.5px]">
        <span className={job.status === "failed" ? "text-danger" : job.status === "completed" ? "text-ok" : "text-fg"}>{{ queued: "Queued", running: "Running", completed: "Completed", failed: "Failed", evicted: "No longer in memory" }[job.status]}</span>
        {pct !== null && job.status === "running" && <span className="tm-num text-fg-muted">{pct}%</span>}
      </div>
      {(job.status === "running" || job.status === "queued") && (
        <div className="mt-1 h-1 rounded-full bg-surface-3"><div className="h-1 rounded-full bg-accent transition-[width]" style={{ width: `${pct ?? 0}%` }} /></div>
      )}
      <div className="mt-1 text-[11px] text-fg-muted">{job.error ?? job.message}</div>
      {job.status === "evicted" && <div className="mt-1 text-[11px] text-warn">This run was removed from memory (cache full or API restarted). Run it again.</div>}
      {job.summary && (
        <div className="mt-1.5">
          <KV k="Images analysed" v={`${job.summary.processed} of ${job.summary.chosen}`} />
          <KV k="Dates" v={job.summary.dates.map(fmtDate).join(" · ")} />
          <KV k="Comparisons" v={job.summary.pairs} />
          <KV k="Change detections" v={job.summary.detections} />
          <KV k="Events created / updated" v={`${job.summary.events_created} / ${job.summary.events_updated}`} />
        </div>
      )}
    </div>
  );
}
