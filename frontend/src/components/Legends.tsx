"use client";
import { fmt, fmtPct } from "@/lib/format";
import type { ClassRow } from "@/lib/types";
import { Info } from "./ui";

// Gradient stops copied from terramind/comparison.py (DIFFERENCE_STOPS, INTENSITY_STOPS) and visualization.INDEX_DISPLAY
// colormaps, so the legend matches the backend rendering exactly.
export const DIFFERENCE_STOPS = ["#a50026", "#f46d43", "#fee08b", "#f7f7f7", "#d9ef8b", "#66bd63", "#006837"];
export const INTENSITY_STOPS = ["#ffffcc", "#fed976", "#fd8d3c", "#e31a1c", "#800026"];
export const COLORMAP_STOPS: Record<string, string[]> = {
  RdYlGn: ["#a50026", "#f46d43", "#fee08b", "#ffffbf", "#d9ef8b", "#66bd63", "#006837"],
  RdBu: ["#67001f", "#d6604d", "#fddbc7", "#f7f7f7", "#d1e5f0", "#4393c3", "#053061"],
  PuOr_r: ["#2d004b", "#8073ac", "#d8daeb", "#f7f7f7", "#fee0b6", "#e08214", "#7f3b08"],
};

const CLASS_TERM: Record<string, string> = {
  decrease: "decrease_area", increase: "increase_area", unchanged: "unchanged_area", not_comparable: "not_comparable", moderate: "moderate_threshold",
};

export function ChangeClassLegend({ classes, palette, compact }: { classes: ClassRow[]; palette: Record<string, string>; compact?: boolean }) {
  return (
    <table className="data" aria-label="Change class legend">
      <thead>
        <tr>
          <th>Colour</th>
          <th>Class</th>
          <th className="text-right">Area (ha)</th>
          {!compact && <th className="text-right">% of compared area</th>}
          <th className="text-right">% of ROI</th>
        </tr>
      </thead>
      <tbody>
        {classes.map((c) => (
          <tr key={c.class}>
            <td>
              <span
                aria-hidden
                className="inline-block h-3 w-5 rounded-[2px] border border-black/10 align-middle"
                style={{ background: c.class === "unchanged" ? "transparent" : palette[c.class], opacity: c.class === "not_comparable" ? 0.6 : 1 }}
              />
            </td>
            <td>
              {c.label}
              {CLASS_TERM[c.class] && <Info term={CLASS_TERM[c.class]} />}
              {c.class === "unchanged" && <div className="caption">Transparent on the map</div>}
            </td>
            <td className="num text-right">{fmt(c.area_ha, 1)}</td>
            {!compact && <td className="num text-right">{c.pct_of_comparable === null ? "—" : fmtPct(c.pct_of_comparable)}</td>}
            <td className="num text-right">{fmtPct(c.pct_of_roi)}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

export function RampLegend({ stops, left, right, title, middle, note }: { stops: string[]; left: string; right: string; title: string; middle?: string; note?: string }) {
  return (
    <div className="text-[12.5px]">
      <div className="label mb-1">{title}</div>
      <div className="h-2.5 w-full max-w-[340px] rounded-[2px] border border-black/10" style={{ background: `linear-gradient(90deg, ${stops.join(",")})` }} />
      <div className="mt-0.5 flex max-w-[340px] justify-between text-muted">
        <span>{left}</span>
        {middle && <span>{middle}</span>}
        <span>{right}</span>
      </div>
      {note && <div className="caption mt-1">{note}</div>}
    </div>
  );
}

export function UnavailableKey() {
  return (
    <span className="inline-flex items-center gap-1.5 text-[12.5px] text-ink-2">
      <span aria-hidden className="inline-block h-3 w-4 rounded-[2px]" style={{ background: "#464646", opacity: 0.45 }} />
      Grey: not comparable (cloud, shadow or missing data)
    </span>
  );
}

export function IndexLegend({ label, range, cmap }: { label: string; range: [number, number]; cmap: string }) {
  return <RampLegend stops={COLORMAP_STOPS[cmap] || COLORMAP_STOPS.RdYlGn} left={fmt(range[0], 1)} right={fmt(range[1], 1)} title={`${label} value (fixed scale on every date)`} note="Masked pixels are transparent." />;
}

export function PeriodLegend({ labels, colours }: { labels: string[]; colours: string[] }) {
  return (
    <div className="flex flex-wrap gap-x-4 gap-y-1 text-[12.5px]">
      {colours.map((c, i) => (
        <span key={i} className="inline-flex items-center gap-1.5">
          <span aria-hidden className="inline-block h-3 w-4 rounded-[2px]" style={{ background: c }} />
          {labels[i]} → {labels[i + 1]}
        </span>
      ))}
    </div>
  );
}
