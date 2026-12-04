import { lazy, Suspense } from "react";
import { LeftNav } from "./components/layout/LeftNav";
import { TopBar } from "./components/layout/TopBar";
import { TimelineBar } from "./components/layout/TimelineBar";
import { InsightsPanel } from "./panels/InsightsPanel";
import { WorkPanel } from "./panels/WorkPanel";
import { useRunSync } from "./state/useRunSync";

// CesiumJS is large (~4 MB); the globe is loaded as a separate chunk so the panels appear immediately.
const MapStage = lazy(() => import("./components/map/MapStage").then((m) => ({ default: m.MapStage })));

/** Map-first layout: top bar · left navigation + work panel · centre globe · right results panel · bottom timeline. */
export function App() {
  useRunSync();
  return (
    <div className="grid h-screen w-screen grid-rows-[40px_1fr_auto] overflow-hidden bg-bg text-fg">
      <TopBar />
      <div className="grid min-h-0 grid-cols-[176px_340px_1fr_340px] max-[1280px]:grid-cols-[52px_320px_1fr_320px] max-[900px]:grid-cols-[52px_1fr]">
        <LeftNav />
        <WorkPanel />
        <main className="relative min-h-0 min-w-0 max-[900px]:hidden" aria-label="Map"><Suspense fallback={<div className="flex h-full items-center justify-center text-[12px] text-fg-dim">Loading globe…</div>}><MapStage /></Suspense></main>
        <InsightsPanel />
      </div>
      <TimelineBar />
    </div>
  );
}
