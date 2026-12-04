import { LeftNav } from "./components/layout/LeftNav";
import { TopBar } from "./components/layout/TopBar";
import { TimelineBar } from "./components/layout/TimelineBar";
import { MapStage } from "./components/map/MapStage";
import { InsightsPanel } from "./panels/InsightsPanel";
import { WorkPanel } from "./panels/WorkPanel";
import { useRunSync } from "./state/useRunSync";

/** Map-first layout: top bar · left navigation + work panel · centre globe · right results panel · bottom timeline. */
export function App() {
  useRunSync();
  return (
    <div className="grid h-screen w-screen grid-rows-[40px_1fr_auto] overflow-hidden bg-bg text-fg">
      <TopBar />
      <div className="grid min-h-0 grid-cols-[176px_340px_1fr_340px] max-[1280px]:grid-cols-[52px_320px_1fr_320px] max-[900px]:grid-cols-[52px_1fr]">
        <LeftNav />
        <WorkPanel />
        <main className="relative min-h-0 min-w-0 max-[900px]:hidden" aria-label="Map"><MapStage /></main>
        <InsightsPanel />
      </div>
      <TimelineBar />
    </div>
  );
}
