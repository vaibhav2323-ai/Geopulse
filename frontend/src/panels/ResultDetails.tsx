import { useQuery } from "@tanstack/react-query";
import { api, qs } from "@/api/client";
import type { Compare, Timeline } from "@/api/types";
import { Section } from "@/components/ui/section";
import { fmtDate, fmtNum, fmtSigned } from "@/lib/utils";
import { compareParams, useStore } from "@/state/store";

function T({ head, rows }: { head: string[]; rows: (string | number)[][] }) {
  return (
    <table className="w-full text-[11px]">
      <thead><tr className="text-left text-fg-dim">{head.map((h) => <th key={h} className="pb-0.5 pr-2 font-normal">{h}</th>)}</tr></thead>
      <tbody>{rows.map((r, i) => <tr key={i} className="tm-num border-t border-line/40">{r.map((c, j) => <td key={j} className="py-0.5 pr-2">{c}</td>)}</tr>)}</tbody>
    </table>
  );
}

/** Statistics tables (Streamlit "Statistics" section): classes, change per period, all indices, changed patches. */
export function StatisticsTables({ cmp, tl, names }: { cmp: Compare; tl?: Timeline; names: Record<string, string> }) {
  return (
    <Section title="Statistics" defaultOpen={false}>
      <div className="space-y-3">
        <T head={["Result", "Area ha", "% compared", "% of area"]} rows={cmp.classes.map((c) => [names[c.class] ?? c.label, fmtNum(c.area_ha, 2), fmtNum(c.pct_of_comparable, 2), fmtNum(c.pct_of_roi, 2)])} />
        {!!tl?.periods.length && (<div><div className="tm-label mb-0.5">Change in each period</div>
          <T head={["Period", "Decr. ha", "Incr. ha", "Changed %", "Compared ha"]} rows={tl.periods.map((p) => [`${fmtDate(String(p.from))} → ${fmtDate(String(p.to))}`, fmtNum(p.decrease_ha as number, 2), fmtNum(p.increase_ha as number, 2), fmtNum(p.changed_pct as number, 2), fmtNum(p.comparable_ha as number, 1)])} /></div>)}
        {!!cmp.per_index.length && (<div><div className="tm-label mb-0.5">All indices for these two dates</div>
          <T head={["Index", "Median before", "Median after", "Change"]} rows={cmp.per_index.map((r) => [String(r.index ?? r.key), fmtNum(r.median_before as number, 3), fmtNum(r.median_after as number, 3), fmtSigned(r.median_change as number)])} /></div>)}
        {!!cmp.boundaries.length && (<div><div className="tm-label mb-0.5">Changed patches (largest first)</div>
          <T head={["Patch", "Result", "Area ha", "Mean Δ"]} rows={[...cmp.boundaries].sort((a, b) => b.area_ha - a.area_ha).slice(0, 25).map((b, i) => [String(b.id ?? i + 1), names[b.class] ?? b.class, fmtNum(b.area_ha, 2), fmtSigned(b.mean_delta)])} /></div>)}
      </div>
    </Section>
  );
}

interface Methods { data_sources: { item: string; value: string }[]; images_used: Record<string, unknown>[]; settings: { parameter: string; value: string }[]; method: string[]; limitations: string[] }

/** Data sources & methods for the current comparison (content produced by the API, same as the Streamlit section). */
export function MethodsSection() {
  const { s } = useStore();
  const p = compareParams(s);
  const q = useQuery({ queryKey: ["methods", s.runId, p], enabled: !!s.runId && !!p, staleTime: Infinity,
    queryFn: () => api.get<Methods>(`/runs/${s.runId}/methods${qs({ a: p!.a, b: p!.b, index: p!.index, threshold: p!.threshold, moderate: p!.moderate, grid: p!.grid, min_patch: p!.min_patch })}`) });
  if (!q.data) return null;
  const m = q.data;
  return (
    <Section title="Data sources & methods" defaultOpen={false}>
      <div className="space-y-3 text-[11.5px]">
        <T head={["Item", "Value"]} rows={m.data_sources.map((r) => [r.item, r.value])} />
        <div><div className="tm-label mb-0.5">Images used</div>
          <T head={["Date", "Satellite", "Cloud %", "Tile", "Status"]} rows={m.images_used.map((o) => [fmtDate(String(o.date)), String(o.platform ?? ""), fmtNum(o.cloud_cover_pct as number, 1), String(o.tile_id ?? "–"), String(o.status)])} /></div>
        <div><div className="tm-label mb-0.5">Method</div><ol className="list-decimal space-y-1 pl-4 leading-snug">{m.method.map((t, i) => <li key={i}>{t}</li>)}</ol></div>
        <div><div className="tm-label mb-0.5">Limitations and uncertainty</div><ul className="list-disc space-y-1 pl-4 leading-snug text-fg-muted">{m.limitations.map((t, i) => <li key={i}>{t}</li>)}</ul></div>
        <details><summary className="cursor-pointer text-fg-muted">Analysis settings</summary><T head={["Parameter", "Value"]} rows={m.settings.map((r) => [r.parameter, r.value])} /></details>
      </div>
    </Section>
  );
}
