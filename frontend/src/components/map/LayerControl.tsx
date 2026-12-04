import { Crosshair, Layers } from "lucide-react";
import { useState } from "react";
import { Select } from "@/components/ui/field";
import { cn } from "@/lib/utils";
import { type BaseLayer, type Overlay, useStore } from "@/state/store";

const BASES: { value: BaseLayer; label: string }[] = [
  { value: "true_color", label: "Natural colour" }, { value: "false_color", label: "False colour (vegetation red)" },
  { value: "index", label: "Measure map (selected index)" }, { value: "none", label: "Globe only" },
];
const ION = !!(import.meta.env.VITE_CESIUM_ION_TOKEN as string | undefined)?.trim();
const OVERLAYS: { value: Overlay; label: string; needsTwo?: boolean }[] = [
  { value: "none", label: "No change layer" },
  { value: "change_since_previous", label: "Change since previous date" },
  { value: "classes", label: "Change classes (A → B)" },
  { value: "difference", label: "Difference (B − A)" },
  { value: "intensity", label: "Change intensity |B − A|" },
  { value: "when_last", label: "When it last changed" },
  { value: "when_first", label: "When it first changed" },
  { value: "change_count", label: "How often it changed" },
];

/** Compact floating layer control over the globe. Disabled until a run exists (no satellite layers without real data). */
export function LayerControl({ hasRun }: { hasRun: boolean }) {
  const { s, d } = useStore();
  const [open, setOpen] = useState(true);
  return (
    <div className="w-[236px] rounded-sm border border-line bg-surface/95 text-[11.5px] shadow-lg backdrop-blur-[2px]" data-testid="layer-control">
      <button type="button" className="flex w-full items-center gap-1.5 px-2 py-1.5" onClick={() => setOpen(!open)}>
        <Layers className="size-3.5 text-fg-dim" /><span className="font-medium">Map layers</span>
      </button>
      {open && (
        <div className="space-y-1.5 border-t border-line px-2 pb-2 pt-1.5">
          <div><span className="tm-label">Basemap</span>
            <Select label="Basemap" className="mt-0.5 w-full" value={s.basemap} onChange={(v) => d({ type: "set", patch: { basemap: v } })} options={[
              { value: "default", label: ION ? "Cesium ion imagery" : "OpenStreetMap" }, ...(ION ? [{ value: "osm" as const, label: "OpenStreetMap" }] : []),
              { value: "esri", label: "Esri imagery (unknown date, display only)" }]} /></div>
          <div><span className="tm-label">Satellite image</span>
            <Select label="Satellite image" className="mt-0.5 w-full" value={s.baseLayer} disabled={!hasRun} onChange={(v) => d({ type: "set", patch: { baseLayer: v } })} options={BASES} /></div>
          <div><span className="tm-label">Change layer</span>
            <Select label="Change layer" className="mt-0.5 w-full" value={s.overlay} disabled={!hasRun} onChange={(v) => d({ type: "set", patch: { overlay: v } })} options={OVERLAYS} /></div>
          <div><span className="tm-label">Opacity {Math.round(s.overlayOpacity * 100)}%</span>
            <input type="range" className="w-full" min={0.1} max={1} step={0.05} value={s.overlayOpacity} onChange={(e) => d({ type: "set", patch: { overlayOpacity: Number(e.target.value) } })} /></div>
          <div className="grid grid-cols-2 gap-x-2 gap-y-0.5">
            <label className="flex items-center gap-1"><input type="checkbox" checked={s.showBoundaries} disabled={!hasRun} onChange={(e) => d({ type: "set", patch: { showBoundaries: e.target.checked } })} />Change outlines</label>
            <label className="flex items-center gap-1"><input type="checkbox" checked={s.showRegions} disabled={!hasRun} onChange={(e) => d({ type: "set", patch: { showRegions: e.target.checked } })} />Regions grid</label>
            <label className="flex items-center gap-1"><input type="checkbox" checked={s.showEvents} onChange={(e) => d({ type: "set", patch: { showEvents: e.target.checked } })} />Change events</label>
          </div>
          <button type="button" disabled={!hasRun} onClick={() => d({ type: "set", patch: { drawMode: s.drawMode === "inspect" ? "none" : "inspect" } })}
            className={cn("flex w-full items-center justify-center gap-1 rounded-sm border px-2 py-1 disabled:opacity-40", s.drawMode === "inspect" ? "border-accent bg-accent/15" : "border-line hover:bg-surface-2")}>
            <Crosshair className="size-3.5" />{s.drawMode === "inspect" ? "Click the map to read values" : "Read values at a point"}
          </button>
          {!hasRun && <p className="text-[10.5px] text-fg-dim">Satellite and change layers appear after an analysis.</p>}
        </div>
      )}
    </div>
  );
}
