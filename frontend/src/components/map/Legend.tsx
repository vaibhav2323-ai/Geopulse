import type { IndexDef, Legends, Timeline } from "@/api/types";
import { fmtDate } from "@/lib/utils";
import type { BaseLayer, Overlay } from "@/state/store";

/** Legend for what is visible right now. Colours, ranges and labels come from the backend definitions
 * (`/api/legends`, `/api/indices`, timeline period colours), never from a second frontend palette. */
export function MapLegend({ base, overlay, index, legends, indices, palette, threshold, moderate, showUnchanged, period, date, tl, vmax }: {
  base: BaseLayer; overlay: Overlay; index: string; legends?: Legends; indices?: IndexDef[]; palette: string; threshold: number;
  moderate: number | null; showUnchanged: boolean; period?: string; date?: string | null; tl?: Timeline; vmax?: number;
}) {
  if (!legends || !indices) return null;
  const pal = legends.palettes[palette] ?? legends.palettes[legends.default_palette];
  const def = indices.find((i) => i.key === index);
  const rows: React.ReactNode[] = [];

  if (base === "index" && def) {
    rows.push(
      <LegendBlock key="idx" title={`${def.label} · ${date ? fmtDate(date) : ""}`} note={def.help.what}>
        <div className="h-2 w-full rounded-[2px]" style={{ background: `linear-gradient(90deg, ${def.display.stops.join(",")})` }} />
        <div className="mt-0.5 flex justify-between text-[10px] text-fg-muted tm-num"><span>{def.display.min}</span><span>{def.help.low ? "low" : ""}</span><span>{def.display.max}</span></div>
        <div className="text-[10px] text-fg-dim">Fixed range on every date. Transparent = cloud / shadow / no data.</div>
      </LegendBlock>,
    );
  } else if (base === "true_color" || base === "false_color") {
    rows.push(<LegendBlock key="img" title={`${base === "true_color" ? "Natural colour" : "False colour (NIR-R-G)"} · ${date ? fmtDate(date) : ""}`}
      note={base === "false_color" ? "Vegetation appears red; built-up and bare surfaces appear grey/cyan." : "Sentinel-2 / Landsat bands as seen by the satellite (contrast-stretched)."} />);
  }

  if (overlay === "classes" || overlay === "change_since_previous") {
    const items: [string, string, string][] = [
      ["decrease", legends.class_names.decrease, def?.decrease_label ?? ""],
      ["increase", legends.class_names.increase, def?.increase_label ?? ""],
    ];
    if (moderate !== null) items.push(["moderate", legends.class_names.moderate, `${moderate} ≤ |Δ| < ${threshold}`]);
    if (showUnchanged) items.push(["unchanged", legends.class_names.unchanged, `|Δ| < ${moderate ?? threshold}`]);
    items.push(["not_comparable", legends.class_names.not_comparable, "cloud / shadow / no data on either date"]);
    rows.push(
      <LegendBlock key="cls" title={`${def?.label ?? index} change · ${period ?? ""}`} note={`Significant change: |Δ| ≥ ${threshold}`}>
        {items.map(([k, name, why]) => (
          <div key={k} className="flex items-start gap-1.5 py-[1px]">
            <span className="mt-[3px] inline-block size-2.5 shrink-0 rounded-[1px] border border-black/40" style={{ background: pal[k] }} />
            <span className="text-fg">{name}</span><span className="ml-auto pl-2 text-right text-[10px] text-fg-dim">{why}</span>
          </div>
        ))}
      </LegendBlock>,
    );
  } else if (overlay === "difference" || overlay === "intensity") {
    const stops = overlay === "difference" ? legends.difference_stops : legends.intensity_stops;
    const v = vmax ?? 0.5;
    rows.push(
      <LegendBlock key="ramp" title={overlay === "difference" ? `${def?.label ?? index}: later − earlier` : `Size of ${def?.label ?? index} change |Δ|`} note={period}>
        <div className="h-2 w-full rounded-[2px]" style={{ background: `linear-gradient(90deg, ${stops.join(",")})` }} />
        <div className="mt-0.5 flex justify-between text-[10px] text-fg-muted tm-num">
          {overlay === "difference" ? (<><span>−{v} fell</span><span>0</span><span>+{v} rose</span></>) : (<><span>{moderate ?? 0} small</span><span>≥{v} large</span></>)}
        </div>
        <div className="text-[10px] text-fg-dim">Dark grey = not comparable (cloud / shadow / no data).</div>
      </LegendBlock>,
    );
  } else if ((overlay === "when_last" || overlay === "when_first") && tl) {
    rows.push(
      <LegendBlock key="when" title={overlay === "when_last" ? "Most recent period with change" : "First period with change"} note={`|Δ ${def?.label ?? index}| ≥ ${threshold}`}>
        {tl.period_colours.map((c, i) => (
          <div key={i} className="flex items-center gap-1.5 py-[1px]">
            <span className="inline-block size-2.5 rounded-[1px]" style={{ background: c }} />
            <span className="tm-num text-[10.5px]">{fmtDate(tl.labels[i])} → {fmtDate(tl.labels[i + 1])}</span>
          </div>
        ))}
      </LegendBlock>,
    );
  } else if (overlay === "change_count" && tl) {
    rows.push(<LegendBlock key="cnt" title="Number of periods with change" note={`1 (pale) to ${tl.max_change_count} (dark red) of ${tl.n_periods} periods`}>
      <div className="h-2 w-full rounded-[2px]" style={{ background: "linear-gradient(90deg, rgb(255,237,160), rgb(177,0,38))" }} />
    </LegendBlock>);
  }
  if (!rows.length) return null;
  return <div className="w-[270px] space-y-2 rounded-sm border border-line bg-surface/95 p-2 text-[11px] shadow-lg backdrop-blur-[2px]" data-testid="map-legend">{rows}</div>;
}

function LegendBlock({ title, note, children }: { title: string; note?: string; children?: React.ReactNode }) {
  return (
    <div>
      <div className="mb-1 font-medium text-fg">{title}</div>
      {children}
      {note && <div className="mt-0.5 text-[10px] leading-snug text-fg-dim">{note}</div>}
    </div>
  );
}
