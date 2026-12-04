import { useQueries, useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { api, qs } from "@/api/client";
import { layerUrl, useIndices, useLegends, useRunResult } from "@/api/hooks";
import type { Compare, Timeline } from "@/api/types";
import { GenericBar } from "@/components/charts/charts";
import { MetaGrid } from "@/components/table/DataTable";
import { Field, Select } from "@/components/ui/field";
import { Empty, ErrorNote, KV, Section } from "@/components/ui/section";
import { fmtDate, fmtNum, fmtSigned } from "@/lib/utils";
import { compareParams, useStore } from "@/state/store";

/** "Compare several dates": small images for 2+ chosen dates, plus a table of each step (same as the Streamlit section). */
export function MultiDateView({ dates }: { dates: string[] }) {
  const { s } = useStore();
  const p = compareParams(s);
  const indices = useIndices();
  const def0 = dates.length <= 4 ? dates : [dates[0], dates[Math.floor(dates.length / 2)], dates[dates.length - 1]];
  const [picked, setPicked] = useState<string[]>(def0);
  const [mode, setMode] = useState<"true_color" | "index" | "change">("true_color");
  const multi = [...picked].sort();
  const label = indices.data?.find((i) => i.key === p?.index)?.label ?? p?.index ?? "";
  const steps = useQueries({
    queries: multi.slice(1).map((b, j) => ({
      queryKey: ["compare-step", s.runId, multi[j], b, p], enabled: !!p && !!s.runId, staleTime: Infinity,
      queryFn: () => api.get<Compare>(`/runs/${s.runId}/compare${qs({ a: multi[j], b, index: p!.index, threshold: p!.threshold, moderate: p!.moderate, grid: "3x3", insights: false })}`),
    })),
  });
  if (!s.runId || !p) return null;
  return (
    <Section title="Compare several dates" defaultOpen={false}>
      <div className="flex flex-wrap gap-1">{dates.map((d) => (
        <button type="button" key={d} onClick={() => setPicked(picked.includes(d) ? picked.filter((x) => x !== d) : [...picked, d])}
          className={`tm-num rounded-sm border px-1.5 py-0.5 text-[10.5px] ${picked.includes(d) ? "border-accent/60 bg-accent/15" : "border-line text-fg-muted"}`}>{fmtDate(d)}</button>))}
      </div>
      <Field label="Show" className="mt-2"><Select value={mode} onChange={setMode} options={[{ value: "true_color", label: "Natural colour" }, { value: "index", label: `${label} map` }, { value: "change", label: "Change since the previous chosen date" }]} /></Field>
      {multi.length < 2 ? <div className="mt-2"><Empty>Select at least two dates.</Empty></div> : (
        <>
          <div className="mt-2 grid grid-cols-2 gap-1.5">
            {multi.map((d, j) => (
              <figure key={d} className="relative">
                <img className="w-full rounded-sm border border-line bg-black" alt={`${mode} ${d}`} loading="lazy"
                  src={layerUrl(s.runId!, mode === "index" ? { kind: "index", params: { date: d, index: p.index } } : { kind: "true_color", params: { date: d } })} />
                {mode === "change" && j > 0 && (
                  <img className="absolute inset-0 w-full rounded-sm" alt={`change ${multi[j - 1]} to ${d}`} loading="lazy"
                    src={layerUrl(s.runId!, { kind: "change_since_previous", params: { date: d, ref: multi[j - 1], index: p.index, threshold: p.threshold, moderate: p.moderate, palette: s.palette, show_unchanged: s.showUnchanged || undefined } })} />
                )}
                <figcaption className="tm-num mt-0.5 text-[10.5px] text-fg-muted">{fmtDate(d)}{mode === "change" && j === 0 ? " (first)" : ""}</figcaption>
              </figure>
            ))}
          </div>
          <table className="mt-2 w-full text-[11px]">
            <thead><tr className="text-left text-fg-dim"><th>From → to</th><th>Decr. ha</th><th>Incr. ha</th><th>Changed %</th><th>Median Δ</th></tr></thead>
            <tbody>{steps.map((q, j) => (
              <tr key={j} className="tm-num border-t border-line/50">
                <td>{fmtDate(multi[j]).slice(0, 6)} → {fmtDate(multi[j + 1]).slice(0, 6)} {multi[j + 1].slice(0, 4)}</td>
                {q.error ? <td colSpan={4} className="text-danger">{(q.error as Error).message}</td> : <>
                  <td>{fmtNum(q.data?.summary.decrease_ha as number, 2)}</td><td>{fmtNum(q.data?.summary.increase_ha as number, 2)}</td>
                  <td>{fmtNum(q.data?.summary.changed_pct as number, 2)}</td><td>{fmtSigned(q.data?.summary.median_change as number)}</td></>}
              </tr>))}</tbody>
          </table>
        </>
      )}
    </Section>
  );
}

/** Per-pair inspection of the run's own comparisons (before / after / Δ images, detections, downloads). */
export function PairsView() {
  const { s } = useStore();
  const run = useRunResult(s.runId, true);
  const legends = useLegends();
  const [sel, setSel] = useState(0);
  const [view, setView] = useState<"rgb" | "false">("rgb");
  if (!run.data) return null;
  const pairs = run.data.pairs as Record<string, any>[];
  const p = pairs[sel];
  const base = `/runs/${s.runId}/pairs/${sel}`;
  return (
    <Section title="Image pairs used for detection" defaultOpen={false}>
      <table className="w-full text-[11px]">
        <thead><tr className="text-left text-fg-dim"><th>Pair</th><th>Changed %</th><th>Loss ha</th><th>Gain ha</th><th>Season gap</th><th>Det.</th></tr></thead>
        <tbody>{pairs.map((q, i) => (
          <tr key={i} onClick={() => setSel(i)} className={`tm-num cursor-pointer border-t border-line/50 hover:bg-surface-2 ${i === sel ? "bg-accent/10" : ""}`}>
            <td>{q.before?.date?.slice(2)} → {q.after?.date?.slice(2)}</td><td>{fmtNum(q.changed_pct, 2)}</td><td>{fmtNum(q.loss_area_ha, 2)}</td>
            <td>{fmtNum(q.gain_area_ha, 2)}</td><td>{q.season_gap_days ?? "–"} d</td><td>{q.error ? <span className="text-danger" title={q.error}>error</span> : (q.detections?.length ?? 0)}</td>
          </tr>))}</tbody>
      </table>
      {p && !p.error && (
        <div className="mt-2">
          {p.season_gap_days > 60 && <p className="mb-1 text-[11px] text-warn">These images are {p.season_gap_days} days apart in the seasonal cycle; part of the signal may be seasonal. Consider a same-season month filter.</p>}
          <Select value={view} onChange={setView} options={[{ value: "rgb", label: "True colour" }, { value: "false", label: "False colour (NIR-R-G)" }]} />
          <div className="mt-1.5 grid grid-cols-3 gap-1">
            {[[`before_${view}`, `Before · ${fmtDate(p.before.date)}`], [`after_${view}`, `After · ${fmtDate(p.after.date)}`], ["diverging", `Δ${String(p.index ?? "").toUpperCase()} (red = decrease, teal = increase)`]].map(([k, cap]) => (
              <figure key={k}><img className="w-full rounded-sm border border-line bg-black" alt={cap} loading="lazy" src={api.url(`${base}/layers/${k}.png`)} />
                <figcaption className="mt-0.5 text-[10px] leading-tight text-fg-dim">{cap}</figcaption></figure>))}
          </div>
          {!!p.detections?.length && (
            <div className="mt-1.5 max-h-40 overflow-y-auto">{p.detections.map((d: Record<string, any>) => (
              <div key={d.detection_id} className="flex items-center gap-1.5 border-b border-line/40 py-0.5 text-[11px]">
                <span className="inline-block size-2 rounded-[1px]" style={{ background: legends.data?.category_colours[d.change_category] ?? "#777" }} />
                <span className="tm-num">{d.detection_id}</span><span className="text-fg-muted">{d.category_label}</span>
                <span className="tm-num ml-auto">{fmtNum(d.area_ha, 2)} ha · score {fmtNum(d.evidence_score, 2)}</span>
              </div>))}</div>
          )}
          <div className="mt-1.5 flex gap-3 text-[11px]">
            <a className="text-accent underline" href={api.url(`${base}/mask.tif`)} download>Changed-pixel mask (GeoTIFF)</a>
            <a className="text-accent underline" href={api.url(`${base}/detections.geojson`)} download>Detections (GeoJSON)</a>
          </div>
        </div>
      )}
    </Section>
  );
}

/** Detail for the selected region (sector): area, decrease/increase/moderate and its change per period. */
export function RegionDetail({ cmp, region }: { cmp: Compare; region: string }) {
  const { s } = useStore();
  const p = compareParams(s);
  const legends = useLegends();
  const tl = useQuery({ queryKey: ["timeline-grid", s.runId, p?.index, p?.threshold, s.grid], enabled: !!s.runId && !!p, staleTime: Infinity,
    queryFn: () => api.get<Timeline>(`/runs/${s.runId}/timeline${qs({ index: p!.index, threshold: p!.threshold, grid: s.grid })}`) });
  const r = cmp.sectors.find((x) => x.sector === region);
  if (!r || !p) return null;
  const pal = legends.data?.palettes[s.palette] ?? {};
  const mb = r[`${p.index}_median_before`] as number | undefined; const ma = r[`${p.index}_median_after`] as number | undefined;
  const sp = (tl.data?.sector_periods ?? []).filter((x) => x.sector === region);
  return (
    <div className="mt-2 rounded-sm border border-line p-2" data-testid="region-detail">
      <div className="mb-1 font-medium">{region}</div>
      <KV k="Area" v={`${fmtNum(r.roi_area_ha, 1)} ha · ${fmtNum(r.comparable_pct, 0)}% compared`} />
      <KV k="Decreased" v={`${fmtNum(r.decrease_ha, 1)} ha (${fmtNum(r.decrease_pct, 2)}%)`} />
      <KV k="Increased" v={`${fmtNum(r.increase_ha, 1)} ha (${fmtNum(r.increase_pct, 2)}%)`} />
      {p.moderate !== null && <KV k="Moderate" v={`${fmtNum(r.moderate_ha, 1)} ha (${fmtNum(r.moderate_pct, 2)}%)`} />}
      {mb !== undefined && ma !== undefined && mb !== null && ma !== null && <KV k="Typical value" v={`${fmtNum(mb, 3)} → ${fmtNum(ma, 3)} (${fmtSigned(ma - mb)})`} />}
      {tl.error && <ErrorNote error={tl.error} />}
      {!!sp.length && <GenericBar title={`${region}: change in each period`} unit="ha" categories={sp.map((x) => `${String(x.from).slice(2)} → ${String(x.to).slice(2)}`)}
        series={[{ name: "Decreased", data: sp.map((x) => x.decrease_ha as number), color: pal.decrease }, { name: "Increased", data: sp.map((x) => x.increase_ha as number), color: pal.increase }]} />}
    </div>
  );
}

export { MetaGrid };
