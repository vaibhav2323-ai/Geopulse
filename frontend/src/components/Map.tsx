"use client";
import dynamic from "next/dynamic";

// MapLibre touches `window` when imported, so the map is only loaded in the browser.
const Map = dynamic(() => import("./MapView"), {
  ssr: false,
  loading: () => <div className="flex h-[420px] items-center justify-center rounded-[4px] border border-line bg-[#eef0f2] text-[13px] text-muted">Loading map…</div>,
});
export default Map;
export type { ImageOverlay, VectorLayer, DrawMode, Basemap } from "./MapView";
