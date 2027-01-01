"use client";
import { useState } from "react";
import Map from "./Map";
import { Facts, Note, Section, Segmented } from "./ui";
import { fmt, fmtDate } from "@/lib/format";
import type { Bbox, Geometry, Layer } from "@/lib/types";

export type DetectorResult = {
  status: string; reason: string | null; detector: string | null; errors: string[]; track: number | string | null; missing_dates: string[]; unit: string;
  scenes: Record<string, { product_id: string; date: string; platform: string }[]> | null; scale: { value: number; rgba: number[] }[];
  pairs: { before: string; after: string; layer: Layer; file: string; threshold: number; detections: number; flagged_ha: number; compared_ha: number; season_check?: { date: string; dates?: string[]; seasonal_ha: number } | null }[];
};

const TEXT = {
  cnn: { title: "Neural network: new buildings", what: "Score of the trained network that a pixel became a building between the two images. Darker means a higher score.", low: "0", high: "1" },
  sar: { title: "Radar: change of the surface", what: "Change of the radar echo. Red became rougher or gained structures, blue became smoother or wetter. Radar works through cloud.", low: "−8 dB", high: "+8 dB" },
};

export default function DetectorPanel({ detectors, roi, bbox, url }: { detectors: Partial<Record<"cnn" | "sar", DetectorResult>>; roi: Geometry; bbox: Bbox; url: (f: string) => string }) {
  const keys = (["cnn", "sar"] as const).filter((k) => detectors[k]);
  const [key, setKey] = useState<"cnn" | "sar">(keys[0]);
  const [pair, setPair] = useState(0);
  const [opacity, setOpacity] = useState(0.9);
  const d = detectors[key];
  if (!d) return null;
  const p = d.pairs[Math.min(pair, d.pairs.length - 1)];
  const css = `linear-gradient(90deg, ${d.scale.map((s) => `rgba(${s.rgba[0]},${s.rgba[1]},${s.rgba[2]},${s.rgba[3] / 255}) ${((s.value - d.scale[0].value) / (d.scale[d.scale.length - 1].value - d.scale[0].value)) * 100}%`).join(", ")})`;
  return (
    <Section title={TEXT[key].title} description={TEXT[key].what}
      actions={keys.length > 1 ? <Segmented label="Detector" value={key} onChange={(k) => { setKey(k); setPair(0); }} options={[{ key: "cnn", label: "Neural network" }, { key: "sar", label: "Radar" }]} /> : undefined}>
      {!p ? <Note tone="warn">No result from this detector: {d.reason || "unknown reason"}.</Note> : (
        <div className="grid grid-cols-1 gap-4 xl:grid-cols-[1.6fr_1fr]">
          <div>
            <Map height={460} bbox={bbox} roi={roi} overlays={[{ id: `det-${key}`, url: url(p.layer.file), coordinates: p.layer.coordinates, opacity }]} ariaLabel={TEXT[key].title} />
            <div className="mt-2 flex items-center gap-2 text-[12px] text-muted"><span>{TEXT[key].low}</span><span className="h-2.5 w-48 rounded-[2px] border border-line" style={{ background: css }} /><span>{TEXT[key].high}</span></div>
          </div>
          <div className="space-y-3">
            <label className="block"><span className="label">Compared images</span>
              <select className="input mt-1" value={pair} onChange={(e) => setPair(+e.target.value)}>{d.pairs.map((x, i) => <option key={i} value={i}>{fmtDate(x.before)} to {fmtDate(x.after)}</option>)}</select></label>
            <label className="block"><span className="label">Layer strength</span><input type="range" min={0.2} max={1} step={0.05} value={opacity} onChange={(e) => setOpacity(+e.target.value)} className="w-full" /></label>
            <Facts cols={1} rows={[
              { label: "Flagged area", value: `${fmt(p.flagged_ha, 2)} ha` }, { label: "Compared area", value: `${fmt(p.compared_ha, 1)} ha` },
              { label: "Change patches", value: p.detections }, { label: "Threshold", value: key === "cnn" ? fmt(p.threshold, 2) : `±${fmt(p.threshold, 1)} dB` },
              ...(d.track ? [{ label: "Orbit track", value: d.track }] : []),
              ...(d.scenes?.[p.after] ? [{ label: "Radar images averaged", value: `${d.scenes[p.before]?.length ?? 0} before, ${d.scenes[p.after].length} after` }] : []),
            ]} />
            <a className="text-[13px]" href={url(p.file)}>Download as GeoTIFF</a>
            {p.season_check && <p className="caption">The newer image was also compared with the same season in earlier years ({(p.season_check.dates || [p.season_check.date]).map(fmtDate).join(" and ")}). {p.season_check.seasonal_ha > 0 ? `${fmt(p.season_check.seasonal_ha, 1)} ha already looked like this then, so they are probably the season or the crop of that year.` : "No part looked like this then."}</p>}
            {d.missing_dates.length > 0 && <p className="caption">No radar image near {d.missing_dates.map(fmtDate).join(", ")}.</p>}
            {d.errors.map((e) => <Note key={e} tone="warn">{e}</Note>)}
          </div>
        </div>
      )}
    </Section>
  );
}
