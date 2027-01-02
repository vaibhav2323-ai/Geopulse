"use client";
import { useEffect, useRef, useState } from "react";
import Map, { DrawMode } from "./Map";
import PlaceSearch from "./PlaceSearch";
import { Button, ErrorPanel, Field, Note, Segmented } from "./ui";
import { api, ApiError } from "@/lib/api";
import { takeOver } from "@/lib/explore";
import { fmt, fmtInt } from "@/lib/format";
import { useApi } from "@/lib/hooks";
import type { Bbox, Geometry, GeometryInfo } from "@/lib/types";

export type Area = { name: string; geometry: Geometry; info: GeometryInfo };

/** Compact area selection: search a place, draw on the map, or both. Warnings about size are left to the calling page. */
export default function AreaChooser({ value, onChange, maxKm2, height = 380, scanned }: { value: Area | null; onChange: (a: Area | null) => void; maxKm2?: number; height?: number; /** Offer the areas that hold results already. */ scanned?: boolean }) {
  const [draw, setDraw] = useState<DrawMode>("none");
  const [error, setError] = useState<ApiError | null>(null);
  const take = async (name: string, g: { geometry?: Geometry; bbox?: Bbox }) => {
    setError(null);
    try {
      const info = await api<GeometryInfo>("/api/geometry/validate", { method: "POST", json: g });
      onChange({ name, geometry: info.geometry, info });
    } catch (e) { setError(e as ApiError); }
  };
  const known = useApi<{ items: { name: string; events: number }[] }>(scanned ? "/api/areas" : null).data?.items || [];
  const pick = async (name: string) => { if (!name) return; try { await take(name, { geometry: (await api<{ geometry: Geometry }>(`/api/areas?name=${encodeURIComponent(name)}`)).geometry }); } catch (e) { setError(e as ApiError); } };
  const settled = useRef(false);
  useEffect(() => {        // with a single scanned area there is nothing to choose, so it stands there at once
    if (settled.current || value || known.length !== 1) return;
    settled.current = true;
    const only = known[0].name;
    queueMicrotask(() => pick(only));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [known.length, value]);
  useEffect(() => {
    const a = takeOver();       // an area chosen on the map
    if (a) settled.current = true;
    if (a) queueMicrotask(() => take(a.name, { geometry: a.geometry }));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);
  return (
    <div className="grid gap-4 lg:grid-cols-[300px_1fr]">
      <div className="space-y-3">
        {known.length > 0 && <Field label="Scanned area"><select className="input" value={known.some((k) => k.name === value?.name) ? value!.name : ""} onChange={(e) => pick(e.target.value)}><option value="">Choose one…</option>{known.map((k) => <option key={k.name} value={k.name}>{k.name} ({fmtInt(k.events)} changes)</option>)}</select></Field>}
        <PlaceSearch onPick={(p) => take(p.label.split(",")[0].slice(0, 100), p.geometry ? { geometry: p.geometry } : { bbox: p.bbox })} />
        <div><div className="label mb-1">Or draw it on the map</div>
          <Segmented label="Drawing" value={draw} onChange={setDraw} options={[{ key: "none", label: "Off" }, { key: "rectangle", label: "Rectangle" }, { key: "polygon", label: "Polygon" }]} />
          {draw !== "none" && <p className="caption mt-1">{draw === "rectangle" ? "Click two opposite corners." : "Click each corner and double-click to finish."}</p>}</div>
        {value && <>
          <Field label="Name of the area"><input className="input" value={value.name} maxLength={100} onChange={(e) => onChange({ ...value, name: e.target.value })} /></Field>
          <p className="text-[14px]">{fmt(value.info.area_km2, value.info.area_km2 < 100 ? 2 : 0)} km² <Button size="sm" variant="ghost" onClick={() => onChange(null)}>Clear</Button></p>
          {maxKm2 && value.info.area_km2 > maxKm2 && <Note tone="warn">This is larger than the {fmt(maxKm2, 0)} km² limit here. Draw a smaller area.</Note>}
        </>}
        <ErrorPanel error={error} compact />
      </div>
      <Map basemap="imagery" height={height} roi={value?.geometry} bbox={value?.info.bbox} drawMode={draw} onDrawn={(g) => { setDraw("none"); take(value?.name || "Drawn area", { geometry: g }); }} ariaLabel="Choose an area" />
    </div>
  );
}
