"use client";
import { useEffect, useState } from "react";
import Map, { DrawMode } from "./Map";
import PlaceSearch from "./PlaceSearch";
import StaticMap from "./StaticMap";
import { Button, ErrorPanel, Field, Note, Segmented } from "./ui";
import { api, ApiError } from "@/lib/api";
import { takeOver } from "@/lib/explore";
import { fmt } from "@/lib/format";
import { useApi } from "@/lib/hooks";
import type { Bbox, Geometry, GeometryInfo } from "@/lib/types";

export type Area = { name: string; geometry: Geometry; info: GeometryInfo };

/** Compact area selection: an area that was scanned before, any place, or a shape drawn on the map. The large map program is only loaded for drawing. Warnings about size are left to the calling page. */
export default function AreaChooser({ value, onChange, maxKm2, height = 380 }: { value: Area | null; onChange: (a: Area | null) => void; maxKm2?: number; height?: number }) {
  const [draw, setDraw] = useState<DrawMode>("none");
  const known = useApi<{ items: { name: string; events: number; bbox: Bbox }[] }>("/api/areas");
  const [error, setError] = useState<ApiError | null>(null);
  const take = async (name: string, g: { geometry?: Geometry; bbox?: Bbox }) => {
    setError(null);
    try {
      const info = await api<GeometryInfo>("/api/geometry/validate", { method: "POST", json: g });
      onChange({ name, geometry: info.geometry, info });
    } catch (e) { setError(e as ApiError); }
  };
  useEffect(() => {
    const a = takeOver();       // an area chosen on the map
    if (a) queueMicrotask(() => take(a.name, { geometry: a.geometry }));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);
  return (
    <div className="grid gap-4 lg:grid-cols-[300px_1fr]">
      <div className="space-y-3">
        {!!known.data?.items.length && <Field label="An area that was scanned before"><select className="input" value={known.data.items.some((x) => x.name === value?.name) ? value!.name : ""} onChange={(e) => { const a = known.data!.items.find((x) => x.name === e.target.value); if (a) take(a.name, { bbox: a.bbox }); }}>
          <option value="">Choose…</option>{known.data.items.map((a) => <option key={a.name} value={a.name}>{a.name} ({a.events.toLocaleString("en-GB")} changes)</option>)}</select></Field>}
        <PlaceSearch label={known.data?.items.length ? "Or any place on Earth" : undefined} onPick={(p) => take(p.label.split(",")[0].slice(0, 100), p.geometry ? { geometry: p.geometry } : { bbox: p.bbox })} />
        <div><div className="label mb-1">Or draw it on the map</div>
          <Segmented label="Drawing" value={draw} onChange={setDraw} options={[{ key: "none", label: "Off" }, { key: "rectangle", label: "Rectangle" }, { key: "polygon", label: "Polygon" }]} />
          {draw !== "none" && <p className="caption mt-1">{draw === "rectangle" ? "Click two opposite corners." : "Click each corner and double-click to finish."}</p>}</div>
        {value && <>
          <Field label="Name of the area"><input className="input" value={value.name} maxLength={100} onChange={(e) => onChange({ ...value, name: e.target.value })} /></Field>
          <p className="text-[13px]">{fmt(value.info.area_km2, value.info.area_km2 < 100 ? 2 : 0)} km² <Button size="sm" variant="ghost" onClick={() => onChange(null)}>Clear</Button></p>
          {maxKm2 && value.info.area_km2 > maxKm2 && <Note tone="warn">This is larger than the {fmt(maxKm2, 0)} km² limit here. Draw a smaller area.</Note>}
        </>}
        <ErrorPanel error={error} compact />
      </div>
      {draw === "none" ? (value ? <div style={{ height }}><StaticMap className="h-full rounded-[4px] border border-line" label={`Outline of ${value.name}`} bbox={value.info.bbox as Bbox} shapes={[{ geometry: value.geometry }]} /></div>
        : <div className="flex items-center justify-center rounded-[4px] border border-dashed border-line-strong px-6 text-center text-[13px] text-ink-2" style={{ height: Math.min(height, 200) }}>The chosen area appears here.</div>)
        : <Map height={height} roi={value?.geometry} bbox={value?.info.bbox} drawMode={draw} onDrawn={(g) => { setDraw("none"); take(value?.name || "Drawn area", { geometry: g }); }} ariaLabel="Choose an area" />}
    </div>
  );
}
