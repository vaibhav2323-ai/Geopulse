import type { Bbox, Geometry } from "@/lib/types";

/** The edge of the change drawn over a picture of `bbox`, so that a viewer knows where to look. Crops like the picture does. */
export default function Outline({ geometry, bbox: [w, s, e, n] }: { geometry?: Geometry; bbox: Bbox }) {
  if (!geometry) return null;
  const parts = (geometry.type === "Polygon" ? [geometry.coordinates] : geometry.coordinates) as number[][][][];
  const d = parts.flat().map((r) => `M${r.map(([x, y]) => `${((1000 * (x - w)) / (e - w)).toFixed(1)} ${((1000 * (n - y)) / (n - s)).toFixed(1)}`).join("L")}Z`).join("");
  return (
    <svg aria-hidden viewBox="0 0 1000 1000" preserveAspectRatio="xMidYMid slice" className="pointer-events-none absolute inset-0 h-full w-full" fill="none" strokeLinejoin="round">
      <path d={d} stroke="#16212e" strokeOpacity={0.55} strokeWidth={3.5} vectorEffect="non-scaling-stroke" /><path d={d} stroke="#fff" strokeWidth={1.5} vectorEffect="non-scaling-stroke" />
    </svg>
  );
}
