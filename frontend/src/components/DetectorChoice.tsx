"use client";
import { useApi } from "@/lib/hooks";

export type Detector = "index" | "cnn" | "sar";
const ITEMS: { key: Detector; label: string; text: string }[] = [
  { key: "index", label: "Spectral index", text: "The standard method. Compares vegetation, water or built-up signals in cloud-free images." },
  { key: "cnn", label: "Neural network for new buildings", text: "A network trained on human-mapped buildings. Finds likely construction in Sentinel-2 images." },
  { key: "sar", label: "Sentinel-1 radar", text: "Works through cloud and at night. Shows where the surface became rougher, smoother or wetter." },
];

/** Which detectors to run. At least one stays selected. */
export default function DetectorChoice({ value, onChange }: { value: Detector[]; onChange: (v: Detector[]) => void }) {
  const st = useApi<{ cnn_weights: string[] }>("/api/system/status");
  const noCnn = st.data !== null && st.data.cnn_weights.length === 0;
  return (
    <fieldset>
      <legend className="label mb-1.5">Detection methods</legend>
      <div className="grid gap-2 md:grid-cols-3">
        {ITEMS.map((i) => {
          const on = value.includes(i.key), off = i.key === "cnn" && noCnn;
          return (
            <label key={i.key} className={`flex gap-2 rounded-[6px] border p-2.5 text-[14px] ${on ? "border-accent" : "border-line"} ${off ? "opacity-60" : "cursor-pointer"}`}>
              <input type="checkbox" className="mt-0.5" checked={on} disabled={off || (on && value.length === 1)} onChange={() => onChange(on ? value.filter((v) => v !== i.key) : ITEMS.map((x) => x.key).filter((k) => k === i.key || value.includes(k)))} />
              <span><span className="font-semibold">{i.label}</span><span className="block text-ink-2">{off ? "The trained network is not installed on this server." : i.text}</span></span>
            </label>
          );
        })}
      </div>
    </fieldset>
  );
}
