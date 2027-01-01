"use client";
import { useEffect, useRef, useState } from "react";
import { api, ApiError } from "@/lib/api";
import { takeOver } from "@/lib/explore";
import { fmt } from "@/lib/format";
import type { Bbox, Geometry, GeometryInfo, Meta, Roi } from "@/lib/types";
import Map, { Basemap, DrawMode } from "./Map";
import PlaceSearch from "./PlaceSearch";
import StaticMap from "./StaticMap";
import { Button, ErrorPanel, Field, Info, Note, Segmented } from "./ui";

export type RoiValue = { name: string; geometry: Geometry; info: GeometryInfo; source: string; roiId?: string };

type Method = "search" | "preset" | "draw" | "bbox" | "upload" | "saved";

export default function RoiPicker({ meta, value, onChange, advanced }: { meta: Meta; value: RoiValue | null; onChange: (v: RoiValue | null) => void; advanced?: boolean }) {
  const [method, setMethod] = useState<Method>("search");
  const [preset, setPreset] = useState(meta.presets[0]?.name || "");
  const [bbox, setBbox] = useState<string[]>(meta.presets[0] ? meta.presets[0].bbox.map(String) : ["", "", "", ""]);
  const [drawMode, setDrawMode] = useState<DrawMode>("rectangle");
  const [basemap, setBasemap] = useState<Basemap>("osm");
  const [saved, setSaved] = useState<Roi[] | null>(null);
  const [error, setError] = useState<ApiError | null>(null);
  const [name, setName] = useState(value?.name || meta.presets[0]?.name || "My area");
  const fileRef = useRef<HTMLInputElement>(null);

  const validate = async (body: { geometry?: unknown; bbox?: number[] }, source: string, nm: string, roiId?: string) => {
    setError(null);
    try {
      const info = await api<GeometryInfo>("/api/geometry/validate", { method: "POST", json: body });
      onChange({ name: nm, geometry: info.geometry, info, source, roiId });
    } catch (e) {
      setError(e as ApiError);
    }
  };

  // Initial preset selection so the map is never empty on first visit.
  useEffect(() => {
    const a = value ? null : takeOver();       // an area chosen on the map
    if (a) queueMicrotask(() => { setName(a.name); validate({ geometry: a.geometry }, "map", a.name); });
    else if (!value && meta.presets[0]) queueMicrotask(() => validate({ bbox: meta.presets[0].bbox }, "preset", meta.presets[0].name));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    if (method === "saved" && saved === null) api<Roi[]>("/api/rois").then(setSaved).catch((e) => setError(e));
  }, [method, saved]);

  useEffect(() => {
    if (value && name !== value.name) onChange({ ...value, name });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [name]);

  const onFile = async (f: File) => {
    try {
      const text = await f.text();
      const nm = f.name.replace(/\.(geo)?json$/i, "");
      setName(nm);
      await validate({ geometry: JSON.parse(text) }, "geojson", nm);
    } catch (e) {
      setError(e instanceof ApiError ? e : new ApiError(400, { code: "invalid_input", message: "The file is not valid GeoJSON.", hint: "Upload a .geojson file containing a Polygon or MultiPolygon in longitude/latitude (EPSG:4326).", detail: String(e) }));
    }
  };

  return (
    <div className="grid grid-cols-1 gap-4 xl:grid-cols-[320px_1fr]">
      <div className="space-y-3">
        <Field label="How do you want to choose the area?">
          <select className="input" value={method} onChange={(e) => setMethod(e.target.value as Method)} aria-label="Area selection method">
            <option value="search">Search a place</option>
            <option value="preset">Choose a study region</option>
            <option value="draw">Draw on the map</option>
            <option value="upload">Upload a GeoJSON file</option>
            <option value="saved">Use a saved area</option>
            <option value="bbox">Enter a bounding box (coordinates)</option>
          </select>
        </Field>

        {method === "search" && (
          <PlaceSearch onPick={(p) => { const nm = p.label.split(",")[0].slice(0, 100); setName(nm); setBbox(p.bbox.map(String)); validate({ bbox: p.bbox }, "search", nm); }} />
        )}
        {method === "search" && value && value.info.area_km2 > 2500 && <Note tone="warn">This area is large, so one analysis would lose detail. <a href="/large-areas/">Large areas</a> splits it into parts.</Note>}

        {method === "preset" && (
          <Field label="Study region" help="The four regions used to test GeoPulse.">
            <select
              className="input"
              value={preset}
              onChange={(e) => {
                const p = meta.presets.find((x) => x.name === e.target.value)!;
                setPreset(p.name);
                setName(p.name);
                setBbox(p.bbox.map(String));
                validate({ bbox: p.bbox }, "preset", p.name);
              }}
            >
              {meta.presets.map((p) => (
                <option key={p.name}>{p.name}</option>
              ))}
            </select>
          </Field>
        )}

        {method === "draw" && (
          <div className="space-y-2">
            <Segmented label="Shape" value={drawMode} onChange={setDrawMode} options={[{ key: "rectangle", label: "Rectangle" }, { key: "polygon", label: "Polygon" }]} />
            <p className="caption">
              {drawMode === "rectangle" ? "Click two opposite corners on the map." : "Click each corner; double-click to close the polygon."}
            </p>
          </div>
        )}

        {method === "upload" && (
          <Field label="GeoJSON file" help="Polygon or MultiPolygon in WGS84 longitude/latitude. Features in a collection are merged.">
            <input ref={fileRef} type="file" accept=".geojson,.json,application/geo+json,application/json" className="block w-full text-[13px]" onChange={(e) => e.target.files?.[0] && onFile(e.target.files[0])} />
          </Field>
        )}

        {method === "saved" && (
          <Field label="Saved area">
            {saved && saved.length === 0 ? (
              <div className="caption">No saved areas yet. Areas are saved automatically when an analysis runs.</div>
            ) : (
              <select
                className="input"
                defaultValue=""
                onChange={(e) => {
                  const r = saved?.find((x) => x.roi_id === e.target.value);
                  if (r) {
                    setName(r.name);
                    validate({ geometry: r.geometry }, "saved", r.name, r.roi_id);
                  }
                }}
              >
                <option value="" disabled>
                  {saved ? "Choose…" : "Loading…"}
                </option>
                {saved?.map((r) => (
                  <option key={r.roi_id} value={r.roi_id}>
                    {r.name} · {fmt(r.area_km2 ?? null, 1)} km²
                  </option>
                ))}
              </select>
            )}
          </Field>
        )}

        {(method === "bbox" || advanced) && (
          <details open={method === "bbox"} className="rounded-[4px] border border-line px-3 py-2">
            <summary className="label">Coordinates (bounding box)</summary>
            <div className="mt-2 grid grid-cols-2 gap-2">
              {["West (min lon)", "South (min lat)", "East (max lon)", "North (max lat)"].map((l, i) => (
                <Field key={l} label={l}>
                  <input className="input num" inputMode="decimal" value={bbox[i]} onChange={(e) => setBbox(bbox.map((v, j) => (j === i ? e.target.value : v)))} />
                </Field>
              ))}
            </div>
            <Button size="sm" className="mt-2" onClick={() => validate({ bbox: bbox.map(Number) }, "bbox", name)}>
              Use these coordinates
            </Button>
            <p className="caption mt-1">Decimal degrees, WGS84. Example (Akurdi): 73.75, 18.63, 73.80, 18.68.</p>
          </details>
        )}

        <Field label="Area name" help="Used in lists and reports.">
          <input className="input" value={name} onChange={(e) => setName(e.target.value)} maxLength={120} />
        </Field>

        <ErrorPanel error={error} compact />

        {value && (
          <div className="rounded-[4px] border border-line bg-wash/60 p-3 text-[13px]">
            <div className="label mb-1">Selected area</div>
            <div className="num">
              {fmt(value.info.area_km2, 2)} km² ({fmt(value.info.area_km2 * 100, 0)} ha)
              <Info term="roi" />
            </div>
            <div className="caption num">
              Centre {value.info.centroid[1].toFixed(4)}° N, {value.info.centroid[0].toFixed(4)}° E · analysed in UTM (EPSG:{value.info.utm_epsg})
            </div>
            <p className="mt-1.5 text-ink-2">
              At 10 m Sentinel-2 resolution this area contains about {fmt((value.info.area_km2 * 1e6) / 100, 0)} pixels. Only pixels inside the outline are analysed.
            </p>
            {value.info.warnings.map((w) => (
              <div key={w} className="mt-1.5">
                <Note tone="warn">{w}</Note>
              </div>
            ))}
          </div>
        )}
      </div>
      <div>
        <div className="mb-2 flex items-center justify-between gap-2">
          <span className="caption">{method === "draw" ? "Drawing mode is on: click on the map." : "Only the area inside the outline is analysed."}</span>
          <Segmented label="Basemap" value={basemap} onChange={setBasemap} options={[{ key: "osm", label: "Map" }, { key: "imagery", label: "Reference imagery" }]} />
        </div>
        {method !== "draw" ? <div style={{ height: 420 }}>{value ? <StaticMap className="h-full rounded-[4px] border border-line" base={basemap === "imagery" ? "satellite" : "map"} bbox={value.info.bbox as Bbox} shapes={[{ geometry: value.geometry }]} label={`Outline of ${value.name}`} /> : <div className="flex h-full items-center justify-center rounded-[4px] border border-dashed border-line-strong text-[13px] text-ink-2">The chosen area appears here.</div>}</div> : <Map
          height={420}
          basemap={basemap}
          roi={value?.geometry}
          bbox={value?.info.bbox as Bbox | undefined}
          drawMode={method === "draw" ? drawMode : "none"}
          onDrawn={(g) => validate({ geometry: g }, "drawn", name === meta.presets[0]?.name ? "Drawn area" : name)}
          ariaLabel="Area selection map"
        />}
        {basemap === "imagery" && <p className="caption mt-1">Reference imagery is a third-party mosaic of unknown date, used only to help you find places. It is not used in the analysis.</p>}
      </div>
    </div>
  );
}
