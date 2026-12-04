import { Download } from "lucide-react";
import { useRunJob } from "@/api/hooks";
import { api, qs } from "@/api/client";
import { Empty, Section } from "@/components/ui/section";
import { fmtDate } from "@/lib/utils";
import { compareParams, useStore } from "@/state/store";

function DL({ href, label, note }: { href: string; label: string; note?: string }) {
  return (
    <a href={href} download className="flex items-start gap-2 rounded-sm border border-line px-2.5 py-1.5 hover:bg-surface-2">
      <Download className="mt-0.5 size-3.5 shrink-0 text-fg-dim" />
      <span><span className="block text-fg">{label}</span>{note && <span className="block text-[10.5px] text-fg-dim">{note}</span>}</span>
    </a>
  );
}

export function ReportsPanel() {
  const { s } = useStore();
  const job = useRunJob(s.runId);
  const ready = job.data?.status === "completed";
  const p = compareParams(s);
  const cq = p ? qs({ a: p.a, b: p.b, index: p.index, threshold: p.threshold, moderate: p.moderate, grid: p.grid, palette: p.palette, show_unchanged: p.show_unchanged, min_patch: p.min_patch }) : "";
  const base = s.runId ? `/runs/${s.runId}/export` : "";
  return (
    <div>
      <Section title="Current analysis">
        {!ready ? <Empty>Run an analysis to export its report and layers.</Empty> : (
          <div className="space-y-1.5">
            <DL href={api.url(`${base}/report.html${cq}`)} label="Report (HTML)" note="Self-contained report with maps, findings and method notes" />
            <DL href={api.url(`${base}/run.json`)} label="Run record (JSON)" note="Parameters, images, processing log, detections, events" />
            <DL href={api.url(`${base}/events.geojson`)} label="Change events (GeoJSON)" />
            {p && <>
              <DL href={api.url(`${base}/classes.tif${cq}`)} label={`Change classes (GeoTIFF) · ${fmtDate(p.a)} → ${fmtDate(p.b)}`} note="0 = outside / no data, 1 stable, 2 decrease, 3 increase, 4 moderate" />
              <DL href={api.url(`${base}/regions.csv${cq}`)} label="Regions table (CSV)" />
              <DL href={api.url(`${base}/boundaries.geojson${cq}`)} label="Change outlines (GeoJSON)" />
              <DL href={api.url(`${base}/compare.json${cq}`)} label="Comparison summary (JSON)" />
            </>}
            <DL href={api.url(`/runs/${s.runId}/animation.gif${qs({ layer: "true_color", overlay_change: true, index: p?.index, threshold: p?.threshold, moderate: p?.moderate, palette: s.palette })}`)} label="Animation (GIF)" note="All analysed dates, natural colour with change since the previous date" />
          </div>
        )}
      </Section>
      <Section title="All stored change events">
        <div className="space-y-1.5">
          <DL href={api.url("/events/export/all.geojson")} label="Events (GeoJSON)" />
          <DL href={api.url("/events/export/all.json")} label="Events with history (JSON)" />
          <DL href={api.url("/events/export/legacy.csv")} label="Events (CSV, legacy columns)" />
        </div>
      </Section>
    </div>
  );
}
