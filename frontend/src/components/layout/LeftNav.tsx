import { Activity, FileDown, Images, Layers, Map, Radar, Settings, Split } from "lucide-react";
import { Tip } from "@/components/ui/tooltip";
import { cn } from "@/lib/utils";
import { type NavId, useStore } from "@/state/store";

export const NAV: { id: NavId; label: string; icon: React.ComponentType<{ className?: string }>; hint: string }[] = [
  { id: "area", label: "Area & Map", icon: Map, hint: "Choose, draw or upload the area to analyse" },
  { id: "images", label: "Satellite Images", icon: Images, hint: "Search the catalogue and choose image dates" },
  { id: "analysis", label: "Analysis & Comparison", icon: Split, hint: "Run the analysis and compare two dates" },
  { id: "changes", label: "Detected Changes", icon: Activity, hint: "Change events: review, lifecycle, evidence" },
  { id: "context", label: "Context", icon: Layers, hint: "Land cover and mapped roads around the area" },
  { id: "copernicus", label: "Copernicus", icon: Radar, hint: "Copernicus Data Space: Sentinel-1 search, product downloads" },
  { id: "reports", label: "Reports", icon: FileDown, hint: "Report, GeoJSON, GeoTIFF, CSV and animation exports" },
  { id: "settings", label: "Settings & Status", icon: Settings, hint: "Data sources, database, cache, tools" },
];

export function LeftNav() {
  const { s, d } = useStore();
  return (
    <nav className="flex min-h-0 flex-col border-r border-line bg-surface py-1" aria-label="Sections">
      {NAV.map((n) => (
        <Tip key={n.id} content={n.hint} side="right">
          <button type="button" data-testid={`nav-${n.id}`} aria-current={s.nav === n.id ? "page" : undefined}
            onClick={() => d({ type: "set", patch: { nav: n.id } })}
            className={cn("mx-1 flex items-center gap-2 rounded-sm px-2 py-[7px] text-left text-[12.5px] text-fg-muted hover:bg-surface-2 hover:text-fg",
              s.nav === n.id && "bg-surface-3 text-fg shadow-[inset_2px_0_0_var(--color-accent)]")}>
            <n.icon className="size-4 shrink-0" />
            <span className="truncate max-[1280px]:hidden">{n.label}</span>
          </button>
        </Tip>
      ))}
    </nav>
  );
}
