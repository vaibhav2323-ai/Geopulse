"use client";
import { useEffect, useState } from "react";
import Map, { DrawMode } from "./Map";
import PlaceSearch from "./PlaceSearch";
import { Button, ErrorPanel, Field, Note, Segmented } from "./ui";
import { api, ApiError } from "@/lib/api";
import { takeOver } from "@/lib/explore";
import { fmt } from "@/lib/format";
import type { Bbox, Geometry, GeometryInfo } from "@/lib/types";

export type Area = { name: string; geometry: Geometry; info: GeometryInfo };

/** Compact area selection: search a place, draw on the map, or both. Warnings about size are left to the calling page. */
export default function AreaChooser({ value, onChange, maxKm2, height = 380 }: { value: Area | null; onChange: (a: Area | null) => void; maxKm2?: number; height?: number }) {
  const [draw, setDraw] = useState<DrawMode>("none");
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
        <PlaceSearch onPick={(p) => take(p.label.split(",")[0].slice(0, 100), p.geometry ? { geometry: p.geometry } : { bbox: p.bbox })} />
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
      <Map height={height} roi={value?.geometry} bbox={value?.info.bbox} drawMode={draw} onDrawn={(g) => { setDraw("none"); take(value?.name || "Drawn area", { geometry: g }); }} ariaLabel="Choose an area" />
    </div>
  );
}
