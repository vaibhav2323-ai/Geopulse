import { NAV } from "@/components/layout/LeftNav";
import { useStore } from "@/state/store";
import { AnalysisPanel } from "./AnalysisPanel";
import { AreaPanel } from "./AreaPanel";
import { ChangesPanel } from "./ChangesPanel";
import { ContextPanel } from "./ContextPanel";
import { CopernicusPanel } from "./CopernicusPanel";
import { ImagesPanel } from "./ImagesPanel";
import { ReportsPanel } from "./ReportsPanel";
import { SettingsPanel } from "./SettingsPanel";

const PANELS = { area: AreaPanel, images: ImagesPanel, analysis: AnalysisPanel, changes: ChangesPanel, context: ContextPanel,
  copernicus: CopernicusPanel, reports: ReportsPanel, settings: SettingsPanel } as const;

export function WorkPanel() {
  const { s } = useStore();
  const P = PANELS[s.nav];
  const meta = NAV.find((n) => n.id === s.nav)!;
  return (
    <section className="flex min-h-0 flex-col border-r border-line bg-surface" aria-label={meta.label} data-testid={`panel-${s.nav}`}>
      <div className="flex h-9 shrink-0 items-center border-b border-line px-3">
        <h2 className="text-[12.5px] font-semibold">{meta.label}</h2>
      </div>
      <div className="min-h-0 flex-1 overflow-y-auto text-[12px]"><P /></div>
    </section>
  );
}
