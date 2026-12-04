import { useMemo } from "react";
import type { ClassRow, Compare, IndexDef, Observation, Timeline } from "@/api/types";
import { fmtDate } from "@/lib/utils";
import { AXIS, EChart, TITLE, TOOLTIP } from "./EChart";

const DATE_AXIS = { ...AXIS, type: "time" as const, axisLabel: { ...AXIS.axisLabel, formatter: (v: number) => fmtDate(new Date(v).toISOString().slice(0, 10)) } };

/** Index medians over the selected area for each processed image (from the run's time_series table). */
export function TimeSeriesChart({ rows, indices, defs }: { rows: Record<string, unknown>[]; indices: string[]; defs: IndexDef[] }) {
  const option = useMemo(() => {
    const series = indices.filter((k) => rows.some((r) => r[`${k}_median`] !== null && r[`${k}_median`] !== undefined)).map((k) => {
      const d = defs.find((x) => x.key === k);
      return { name: d?.label ?? k.toUpperCase(), type: "line", showSymbol: true, symbolSize: 6, connectNulls: false,
        lineStyle: { width: 1.6 }, itemStyle: { color: d?.series_colour ?? undefined },
        data: rows.map((r) => [r.date as string, (r[`${k}_median`] as number | null) ?? null]) };
    });
    return {
      title: TITLE("Index median over the selected area", "Cloud-masked pixels only · unitless index (−1 to 1)"),
      grid: { left: 44, right: 12, top: 48, bottom: 28 },
      legend: { top: 2, right: 0, textStyle: { color: "#9aa1a9", fontSize: 10.5 }, itemWidth: 12, itemHeight: 8 },
      tooltip: { ...TOOLTIP, trigger: "axis", valueFormatter: (v: number | null) => (v === null || v === undefined ? "no data" : v.toFixed(3)) },
      xAxis: DATE_AXIS, yAxis: { ...AXIS, type: "value", name: "median", scale: true }, series,
    };
  }, [rows, indices, defs]);
  return <EChart option={option} height={210} testId="chart-timeseries" />;
}

/** Real capture dates vs scene cloud cover; selected images highlighted. */
export function ObservationChart({ obs, selected, onToggle }: { obs: Observation[]; selected: Set<string>; onToggle?: (id: string) => void }) {
  const option = useMemo(() => ({
    title: TITLE("Image capture dates", "Height = cloud coverage of the whole image tile (lower is better)"),
    grid: { left: 40, right: 12, top: 60, bottom: 26 },
    tooltip: { ...TOOLTIP, formatter: (p: any) => `${fmtDate(p.data.date)}<br/>${p.data.platform}<br/>Cloud coverage ${p.data.value[1]?.toFixed(1)} %<br/>Area covered ${p.data.cov ?? "–"} %<br/>${p.data.sel ? "Selected for analysis" : "Not selected"}` },
    xAxis: DATE_AXIS, yAxis: { ...AXIS, type: "value", name: "cloud %", min: 0, max: (v: { max: number }) => Math.max(5, Math.ceil(v.max)) },
    series: [{ type: "scatter", data: obs.map((o) => ({ value: [o.date, o.cloud_cover_pct], id: o.item_id, date: o.date, platform: o.platform,
      cov: o.roi_coverage_pct?.toFixed(0), sel: selected.has(o.item_id),
      symbol: selected.has(o.item_id) ? "diamond" : "circle", symbolSize: selected.has(o.item_id) ? 11 : 6,
      itemStyle: { color: selected.has(o.item_id) ? "#e0a050" : "#6f8fa6", opacity: selected.has(o.item_id) ? 1 : 0.7 } })) }],
  }), [obs, selected]);
  return <EChart option={option} height={170} onClick={onToggle ? (p) => onToggle(p.data.id) : undefined} testId="chart-observations" />;
}

export function ClassDonut({ classes, palette, names }: { classes: ClassRow[]; palette: Record<string, string>; names: Record<string, string> }) {
  const option = useMemo(() => ({
    tooltip: { ...TOOLTIP, formatter: (p: any) => `${p.name}<br/>${p.value.toFixed(2)} ha · ${p.percent.toFixed(1)} % of selected area` },
    series: [{ type: "pie", radius: ["52%", "78%"], center: ["50%", "52%"], label: { show: false },
      data: classes.filter((c) => c.area_ha > 0).map((c) => ({ name: names[c.class] ?? c.label, value: c.area_ha, itemStyle: { color: palette[c.class] } })) }],
  }), [classes, palette, names]);
  return <EChart option={option} height={150} testId="chart-donut" />;
}

export function DeltaHistogram({ cmp, palette, label }: { cmp: Compare; palette: Record<string, string>; label: string }) {
  const option = useMemo(() => {
    const thr = Number(cmp.summary.threshold);
    const mod = cmp.summary.moderate_threshold as number | null;
    const colour = (mid: number) => (mid <= -thr ? palette.decrease : mid >= thr ? palette.increase : mod !== null && Math.abs(mid) >= mod ? palette.moderate : palette.unchanged);
    return {
      title: TITLE(`Distribution of ${label} change`, `${cmp.summary.before} → ${cmp.summary.after} · comparable pixels only`),
      grid: { left: 44, right: 12, top: 60, bottom: 30 },
      tooltip: { ...TOOLTIP, trigger: "axis", formatter: (ps: any) => { const p = ps[0]; const h = cmp.histogram[p.dataIndex]; return `Δ ${h.delta_from.toFixed(2)} to ${h.delta_to.toFixed(2)}<br/>${h.area_ha.toFixed(2)} ha (${h.pixels} px)`; } },
      xAxis: { ...AXIS, type: "category", name: "Δ index", nameLocation: "middle", nameGap: 18, data: cmp.histogram.map((h) => ((h.delta_from + h.delta_to) / 2).toFixed(2)), axisLabel: { ...AXIS.axisLabel, interval: 4 } },
      yAxis: { ...AXIS, type: "value", name: "ha" },
      series: [{ type: "bar", barCategoryGap: "8%", data: cmp.histogram.map((h) => ({ value: h.area_ha, itemStyle: { color: colour((h.delta_from + h.delta_to) / 2) } })) }],
    };
  }, [cmp, palette, label]);
  return <EChart option={option} height={190} testId="chart-histogram" />;
}

export function PeriodChart({ tl, palette }: { tl: Timeline; palette: Record<string, string> }) {
  const option = useMemo(() => {
    const ok = tl.periods.filter((p) => !("error" in p));
    return {
      title: TITLE("Change per period", "Consecutive processed images · hectares above the change level"),
      grid: { left: 44, right: 12, top: 60, bottom: 44 },
      legend: { top: 2, right: 0, textStyle: { color: "#9aa1a9", fontSize: 10.5 }, itemWidth: 10, itemHeight: 8 },
      tooltip: { ...TOOLTIP, trigger: "axis" },
      xAxis: { ...AXIS, type: "category", data: ok.map((p) => `${fmtDate(String(p.from))}\n→ ${fmtDate(String(p.to))}`), axisLabel: { ...AXIS.axisLabel, fontSize: 9.5 } },
      yAxis: { ...AXIS, type: "value", name: "ha" },
      series: [
        { name: "Decreased", type: "bar", stack: "c", itemStyle: { color: palette.decrease }, data: ok.map((p) => p.decrease_ha) },
        { name: "Increased", type: "bar", stack: "c", itemStyle: { color: palette.increase }, data: ok.map((p) => p.increase_ha) },
      ],
    };
  }, [tl, palette]);
  return <EChart option={option} height={200} testId="chart-periods" />;
}

export function RegionBar({ sectors, metric, onPick, selected }: { sectors: { sector: string; [k: string]: unknown }[]; metric: string; onPick?: (s: string) => void; selected?: string | null }) {
  const option = useMemo(() => {
    const rows = [...sectors].sort((a, b) => Number(b[metric] ?? 0) - Number(a[metric] ?? 0));
    return {
      title: TITLE("Change by part of the area", `${metric.replace("_pct", "").replace("_", " ")} as % of comparable pixels`),
      grid: { left: 110, right: 18, top: 42, bottom: 22 },
      tooltip: { ...TOOLTIP, trigger: "axis", valueFormatter: (v: number) => `${v?.toFixed(2)} %` },
      xAxis: { ...AXIS, type: "value", name: "%" },
      yAxis: { ...AXIS, type: "category", inverse: true, data: rows.map((r) => r.sector), axisLabel: { ...AXIS.axisLabel, fontSize: 10 } },
      series: [{ type: "bar", data: rows.map((r) => ({ value: r[metric] as number, itemStyle: { color: r.sector === selected ? "#a6d0da" : "#6f8fa6" } })) }],
    };
  }, [sectors, metric, selected]);
  return <EChart option={option} height={Math.max(180, 22 * sectors.length + 60)} onClick={onPick ? (p) => onPick(p.name) : undefined} testId="chart-regions" />;
}

export function GenericBar({ title, sub, categories, series, height = 200, horizontal = false, unit = "" }: {
  title: string; sub?: string; categories: string[]; series: { name: string; data: (number | null)[]; color?: string }[]; height?: number; horizontal?: boolean; unit?: string;
}) {
  const option = useMemo(() => ({
    title: TITLE(title, sub), grid: { left: horizontal ? 130 : 44, right: 14, top: 60, bottom: 28 },
    legend: series.length > 1 ? { top: 2, right: 0, textStyle: { color: "#9aa1a9", fontSize: 10.5 }, itemWidth: 10, itemHeight: 8 } : undefined,
    tooltip: { ...TOOLTIP, trigger: "axis", valueFormatter: (v: number | null) => (v === null || v === undefined ? "–" : `${v.toFixed(2)} ${unit}`) },
    xAxis: horizontal ? { ...AXIS, type: "value", name: unit } : { ...AXIS, type: "category", data: categories },
    yAxis: horizontal ? { ...AXIS, type: "category", data: categories, inverse: true } : { ...AXIS, type: "value", name: unit },
    series: series.map((s) => ({ name: s.name, type: "bar", data: s.data, itemStyle: s.color ? { color: s.color } : undefined })),
  }), [title, sub, categories, series, horizontal, unit]);
  return <EChart option={option} height={height} />;
}

export function GenericLine({ title, sub, points, unit }: { title: string; sub?: string; points: [string, number][]; unit: string }) {
  const option = useMemo(() => ({
    title: TITLE(title, sub), grid: { left: 50, right: 14, top: 60, bottom: 28 },
    tooltip: { ...TOOLTIP, trigger: "axis", valueFormatter: (v: number) => `${v.toFixed(1)} ${unit}` },
    xAxis: DATE_AXIS, yAxis: { ...AXIS, type: "value", name: unit },
    series: [{ type: "line", data: points, showSymbol: true, itemStyle: { color: "#7fb5c2" } }],
  }), [title, sub, points, unit]);
  return <EChart option={option} height={190} />;
}
