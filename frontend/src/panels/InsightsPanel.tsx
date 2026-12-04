import { useQuery } from "@tanstack/react-query";
import { api, qs } from "@/api/client";
import { useCompare, useIndices, useLegends, useRunJob, useRunResult, useTimeline } from "@/api/hooks";
import { ClassDonut, DeltaHistogram, PeriodChart, RegionBar, TimeSeriesChart } from "@/components/charts/charts";
import { MetaGrid } from "@/components/table/DataTable";
import { Empty, ErrorNote, KV, Section } from "@/components/ui/section";
import { TERMS } from "@/lib/terms";
import { fmtDate, fmtNum, fmtSigned } from "@/lib/utils";
import { compareParams, useStore } from "@/state/store";
import { useState } from "react";
import { Select } from "@/components/ui/field";
import { RegionDetail } from "./CompareExtras";
import { MethodsSection, StatisticsTables } from "./ResultDetails";

/** Right panel: Selected Area · Observations · Results · Key Findings · Advanced Details. All numbers come from the API. */
export function InsightsPanel() {
  const { s, d } = useStore();
  const job = useRunJob(s.runId);
  const ready = job.data?.status === "completed";
  const run = useRunResult(s.runId, ready);
  const p = ready ? compareParams(s) : null;
  const cmp = useCompare(s.runId, p);
  const tl = useTimeline(ready ? s.runId : null, p?.index ?? s.index, p?.threshold ?? s.threshold, s.grid);
  const legends = useLegends();
  const indices = useIndices();
  const info = useQuery({
    queryKey: ["area-info", s.area?.geometry], enabled: !!s.area && s.area.areaKm2 === undefined, staleTime: Infinity,
    queryFn: () => api.post<{ area_km2: number }>("/rois/area-info", { area: { name: s.area!.name, geometry: s.area!.geometry } }),
  });
  const pal = legends.data ? legends.data.palettes[s.palette] ?? legends.data.palettes[legends.data.default_palette] : {};
  const label = indices.data?.find((i) => i.key === p?.index)?.label ?? p?.index ?? "";
  const sm = cmp.data?.summary;
  const [metric, setMetric] = useState("changed_pct");

  return (
    <aside className="flex min-h-0 flex-col border-l border-line bg-surface max-[900px]:hidden" aria-label="Results">
      <div className="flex h-9 shrink-0 items-center border-b border-line px-3"><h2 className="text-[12.5px] font-semibold">Results</h2></div>
      <div className="min-h-0 flex-1 overflow-y-auto text-[12px]">
        <Section title={TERMS.roi.label}>
          {!s.area ? <Empty>No area selected.</Empty> : <>
            <KV k="Name" v={s.area.name} />
            <KV k="Size" v={`${fmtNum(s.area.areaKm2 ?? info.data?.area_km2, 2)} km²`} tip="Computed by the backend on the equal-area grid" />
            <KV k="Status" v={s.area.analysed ? "analysed study area" : "not analysed yet"} />
          </>}
        </Section>
        <Section title="Observations">
          {!s.search ? <Empty>No satellite image search yet.</Empty> : <>
            <KV k={TERMS.observations.label} v={s.search.unique} tip={TERMS.observations.tech} />
            <KV k="Selected for analysis" v={s.selectedIds.length} />
            <KV k="Period searched" v={`${fmtDate(s.search.request.start)} – ${fmtDate(s.search.request.end)}`} />
            {run.data && <KV k="Images analysed" v={`${run.data.processed} of ${run.data.search_summary.catalogue_count} available`} />}
          </>}
        </Section>
        {s.inspect && <InspectCard />}
        <Section title={p ? `Results · ${fmtDate(p.a)} → ${fmtDate(p.b)}` : "Results"}>
          {!ready && <Empty>{job.data?.status === "failed" ? `The analysis failed: ${job.data.error}` : "Run an analysis to see results."}</Empty>}
          {cmp.error && <ErrorNote error={cmp.error} />}
          {sm && (
            <div data-testid="results-summary">
              <KV k="Total area" v={`${fmtNum(sm.roi_area_ha as number, 1)} ha`} />
              <KV k="Area compared" v={`${fmtNum(sm.comparable_area_ha as number, 1)} ha (${fmtNum(sm.comparable_pct_of_roi as number, 0)}%)`} tip="Clear on both dates (no cloud, shadow or missing data)" />
              <KV k={TERMS.affected.label} v={`${fmtNum((sm.decrease_ha as number) + (sm.increase_ha as number), 1)} ha · ${fmtNum(sm.changed_pct as number, 1)}% of compared · ${fmtNum(sm.affected_pct_of_roi as number, 1)}% of area`} tip={TERMS.affected.tech} />
              <KV k={`${legends.data?.class_names.decrease ?? "Decrease"}`} v={`${fmtNum(sm.decrease_ha as number, 2)} ha`} />
              <KV k={`${legends.data?.class_names.increase ?? "Increase"}`} v={`${fmtNum(sm.increase_ha as number, 2)} ha`} />
              {sm.moderate_threshold !== null && <KV k={legends.data?.class_names.moderate ?? "Moderate"} v={`${fmtNum(sm.moderate_ha as number, 2)} ha`} />}
              <KV k="Net change" v={`${fmtNum(sm.net_change_ha as number, 2)} ha`} tip="Increase − decrease" />
              <KV k={legends.data?.class_names.unchanged ?? "Stable"} v={`${fmtNum(sm.unchanged_ha as number, 1)} ha`} />
              <KV k="No data" v={`${fmtNum(sm.not_comparable_ha as number, 1)} ha (${fmtNum(sm.not_comparable_pct_of_roi as number, 1)}%)`} tip="Cloud, shadow or missing data on either date" />
              <KV k={`Median ${label}`} v={`${fmtNum(sm.median_before as number, 3)} → ${fmtNum(sm.median_after as number, 3)} (${fmtSigned(sm.median_change as number)})`} />
              <KV k="Analysis cell" v={`${fmtNum(sm.cell_m as number, 1)} m`} />
              <div className="mt-2"><ClassDonut classes={cmp.data!.classes} palette={pal} names={legends.data?.class_names ?? {}} /></div>
              <DeltaHistogram cmp={cmp.data!} palette={pal} label={label} />
            </div>
          )}
        </Section>
        {cmp.data && (
          <Section title="Key Findings">
            <ul className="list-disc space-y-1 pl-4 text-[11.5px] leading-snug" data-testid="key-findings">
              {cmp.data.key_insights.map((t, i) => <li key={`k${i}`}>{t}</li>)}
              {cmp.data.findings.map((t, i) => <li key={`f${i}`} className="text-fg-muted">{t}</li>)}
            </ul>
          </Section>
        )}
        {cmp.data && (
          <Section title="Regions">
            <Select value={metric} onChange={setMetric} options={[{ value: "changed_pct", label: "Changed (% of compared)" }, { value: "decrease_pct", label: "Decreased (%)" }, { value: "increase_pct", label: "Increased (%)" }, ...(p?.moderate !== null ? [{ value: "moderate_pct", label: "Moderate (%)" }] : [])]} />
            <RegionBar sectors={cmp.data.sectors} metric={metric} selected={s.selectedRegion} onPick={(r) => d({ type: "set", patch: { selectedRegion: r === s.selectedRegion ? null : r, showRegions: true } })} />
            {s.selectedRegion && <RegionDetail cmp={cmp.data} region={s.selectedRegion} />}
          </Section>
        )}
        {run.data && (
          <Section title="Change over time">
            <TimeSeriesChart rows={run.data.time_series} indices={[run.data.params.index, ...run.data.params.extra_indices]} defs={indices.data ?? []} />
            {tl.data && tl.data.n_periods > 0 && <PeriodChart tl={tl.data} palette={pal} />}
          </Section>
        )}
        {cmp.data && <StatisticsTables cmp={cmp.data} tl={tl.data} names={legends.data?.class_names ?? {}} />}
        {cmp.data && <MethodsSection />}
        {run.data && (
          <Section title="Advanced Details" defaultOpen={false}>
            <div className="space-y-2">
              <div><div className="tm-label mb-0.5">Run</div><MetaGrid obj={{ run_id: run.data.run_id, workflow_run_id: run.data.workflow_run_id, sensor: run.data.sensor_name, provider: run.data.provider, ...run.data.grid }} /></div>
              <div><div className="tm-label mb-0.5">Parameters</div><MetaGrid obj={run.data.params} skip={["geometry"]} /></div>
              <div><div className="tm-label mb-0.5">Processing log</div>
                {run.data.processing_log.map((r, i) => <div key={i} className="border-b border-line/40 py-0.5"><MetaGrid obj={r} /></div>)}</div>
              {sm && <div><div className="tm-label mb-0.5">Comparison summary</div><MetaGrid obj={sm} /></div>}
            </div>
          </Section>
        )}
      </div>
    </aside>
  );
}

function InspectCard() {
  const { s, d } = useStore();
  const p = compareParams(s);
  const q = useQuery({
    queryKey: ["inspect", s.runId, s.inspect, p?.a, p?.b, p?.index, p?.threshold, p?.moderate], enabled: !!s.runId && !!s.inspect && !!p, retry: false,
    queryFn: () => api.get<{ inspection: Record<string, any>; place: Record<string, any> | null }>(`/runs/${s.runId}/inspect${qs({ lat: s.inspect!.lat, lon: s.inspect!.lon, a: p!.a, b: p!.b, index: p!.index, threshold: p!.threshold, moderate: p!.moderate })}`),
  });
  const ins = q.data?.inspection;
  return (
    <Section title="Point details" aside={<button type="button" className="text-[10.5px] text-fg-dim hover:text-fg" onClick={(e) => { e.stopPropagation(); d({ type: "set", patch: { inspect: null } }); }}>clear</button>}>
      <KV k="Location" v={`${s.inspect!.lat.toFixed(5)}, ${s.inspect!.lon.toFixed(5)}`} />
      {!p && <Empty>Run an analysis to read values at a point.</Empty>}
      {q.isFetching && <p className="text-[11px] text-fg-muted">Reading pixel values…</p>}
      {q.error && <ErrorNote error={q.error} />}
      {q.data?.place && <KV k="Place" v={<span className="text-[11px]">{String(q.data.place.name ?? q.data.place.display_name ?? "")}</span>} />}
      {ins && <div className="mt-1"><MetaGrid obj={ins} /></div>}
    </Section>
  );
}
