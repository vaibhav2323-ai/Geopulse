import { useMutation, useQueryClient } from "@tanstack/react-query";
import { PenLine, Square, Upload } from "lucide-react";
import { useRef, useState } from "react";
import { api } from "@/api/client";
import { useRois, useStudyAreas } from "@/api/hooks";
import type { Bbox, Geometry } from "@/api/types";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Field } from "@/components/ui/field";
import { Empty, ErrorNote, KV, Section } from "@/components/ui/section";
import { bboxPolygon, geometryBbox, geometryFromGeoJSON } from "@/lib/geo";
import { fmtNum, monthName } from "@/lib/utils";
import { type Area, useStore } from "@/state/store";

export function AreaPanel() {
  const { s, d } = useStore();
  const areas = useStudyAreas();
  const rois = useRois();
  const qc = useQueryClient();
  const [bboxText, setBboxText] = useState("");
  const [name, setName] = useState("");
  const [err, setErr] = useState<string | null>(null);
  const file = useRef<HTMLInputElement>(null);

  const save = useMutation({
    mutationFn: (watch: boolean) => api.post<{ roi_id: string }>("/rois", { area: { name: s.area!.name, geometry: s.area!.geometry }, watch, sensor: s.sensor, max_cloud: s.maxCloud }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["rois"] }),
  });

  function setCustom(geometry: Geometry, source: Area["source"], label: string) {
    setErr(null);
    d({ type: "setArea", area: { name: label, geometry, bbox: geometryBbox(geometry), source, analysed: false } });
  }

  function applyBbox() {
    const v = bboxText.split(/[,\s]+/).filter(Boolean).map(Number);
    if (v.length !== 4 || v.some((x) => !Number.isFinite(x))) return setErr("Enter four numbers: west, south, east, north");
    const [w, so, e, n] = v;
    if (!(w < e && so < n) || Math.abs(w) > 180 || Math.abs(e) > 180 || Math.abs(so) > 90 || Math.abs(n) > 90) return setErr("Invalid bounds (west < east, south < north, WGS84 degrees)");
    setCustom(bboxPolygon([w, so, e, n] as Bbox), "bbox", name || "Bounding box");
  }

  async function onFile(f: File) {
    try { setCustom(geometryFromGeoJSON(JSON.parse(await f.text())), "upload", name || f.name.replace(/\.(geo)?json$/i, "")); }
    catch (e) { setErr(`Could not read ${f.name}: ${(e as Error).message}`); }
  }

  return (
    <div>
      <Section title="Study areas">
        {areas.error && <ErrorNote error={areas.error} />}
        <div className="space-y-1.5">
          {areas.data?.study_areas.map((a) => (
            <button type="button" key={a.id} data-testid={`study-area-${a.id}`}
              className={`w-full rounded-sm border px-2.5 py-2 text-left hover:bg-surface-2 ${s.area?.studyAreaId === a.id ? "border-accent/60 bg-surface-2" : "border-line"}`}
              onClick={() => {
                d({ type: "setArea", area: { name: a.name, geometry: a.geometry, bbox: a.bbox, source: "study", studyAreaId: a.id, areaKm2: a.area_km2, analysed: a.status === "analysed" } });
                d({ type: "set", patch: { start: a.default_period.start, season: a.default_period.months, sensor: a.default_sensor } });
              }}>
              <div className="flex items-center gap-2"><span className="font-medium">{a.name}</span>
                <Badge tone={a.status === "analysed" ? "ok" : "neutral"} className="ml-auto">{a.status === "analysed" ? "analysed" : "preset"}</Badge></div>
              <div className="mt-0.5 text-[11px] text-fg-muted">{a.region} · {fmtNum(a.area_km2, 1)} km² · season {a.default_period.months.map(monthName).join(", ")}</div>
              <div className="mt-0.5 text-[10.5px] text-fg-dim">{a.status_note}</div>
            </button>
          ))}
        </div>
        {areas.data?.note && <p className="mt-1.5 text-[10.5px] text-fg-dim">{areas.data.note}</p>}
      </Section>

      <Section title="Custom area">
        <Field label="Name"><input className="tm-field" value={name} placeholder="Selected area" onChange={(e) => setName(e.target.value)} /></Field>
        <div className="mt-2 grid grid-cols-3 gap-1.5">
          <Button size="sm" variant={s.drawMode === "rectangle" ? "primary" : "default"} onClick={() => d({ type: "set", patch: { drawMode: s.drawMode === "rectangle" ? "none" : "rectangle", drawing: [] } })}><Square className="size-3.5" />Rectangle</Button>
          <Button size="sm" variant={s.drawMode === "polygon" ? "primary" : "default"} onClick={() => d({ type: "set", patch: { drawMode: s.drawMode === "polygon" ? "none" : "polygon", drawing: [] } })}><PenLine className="size-3.5" />Polygon</Button>
          <Button size="sm" onClick={() => file.current?.click()}><Upload className="size-3.5" />GeoJSON</Button>
        </div>
        <input ref={file} type="file" accept=".geojson,.json,application/geo+json,application/json" hidden onChange={(e) => e.target.files?.[0] && onFile(e.target.files[0])} />
        {s.drawMode === "rectangle" && <p className="mt-1.5 text-[11px] text-fg-muted">Click two opposite corners on the globe.</p>}
        {s.drawMode === "polygon" && <p className="mt-1.5 text-[11px] text-fg-muted">Click the corners on the globe; double-click or right-click to finish.</p>}
        <Field label="Bounding box (W, S, E, N)" className="mt-2" tip="WGS84 degrees, e.g. 73.75, 18.63, 73.80, 18.68">
          <div className="flex gap-1.5"><input className="tm-field flex-1" value={bboxText} placeholder="73.75, 18.63, 73.80, 18.68" onChange={(e) => setBboxText(e.target.value)} />
            <Button size="sm" onClick={applyBbox}>Use</Button></div>
        </Field>
        {err && <div className="mt-1.5"><ErrorNote error={err} /></div>}
      </Section>

      <Section title="Selected Area">
        {!s.area ? <Empty>Pick a study area, draw an area, upload a GeoJSON file or enter a bounding box.</Empty> : (
          <div>
            <KV k="Name" v={s.area.name} />
            <KV k="Source" v={{ study: "study area", drawn: "drawn", upload: "uploaded", bbox: "bounding box", saved: "saved area" }[s.area.source]} />
            <KV k="Bounds" v={s.area.bbox.map((x) => x.toFixed(4)).join(", ")} tip="west, south, east, north (WGS84)" />
            {s.area.areaKm2 !== undefined && <KV k="Size" v={`${fmtNum(s.area.areaKm2, 2)} km²`} />}
            <KV k="Status" v={s.area.analysed ? "analysed study area" : "not analysed yet"} />
            <div className="mt-2 flex gap-1.5">
              <Button size="sm" onClick={() => save.mutate(false)} disabled={save.isPending}>Save area</Button>
              <Button size="sm" onClick={() => save.mutate(true)} disabled={save.isPending}>Save + watch</Button>
              <Button size="sm" onClick={() => downloadArea(s.area!)}>GeoJSON</Button>
              <Button size="sm" variant="primary" className="ml-auto" onClick={() => d({ type: "set", patch: { nav: "images" } })}>Find images</Button>
            </div>
            {save.data && <p className="mt-1 text-[11px] text-ok">Saved as {save.data.roi_id}</p>}
            {save.error && <ErrorNote error={save.error} />}
          </div>
        )}
      </Section>

      <Section title="Saved areas" defaultOpen={false} aside={<span className="tm-num text-[10.5px] text-fg-dim">{rois.data?.length ?? ""}</span>}>
        {rois.error && <ErrorNote error={rois.error} />}
        {rois.data && !rois.data.length && <Empty>No saved areas in the redesign database.</Empty>}
        <div className="space-y-1">
          {rois.data?.map((r) => (
            <button type="button" key={r.roi_id} className="flex w-full items-center gap-2 rounded-sm border border-line px-2 py-1.5 text-left hover:bg-surface-2"
              onClick={() => r.geometry && d({ type: "setArea", area: { name: r.name, geometry: r.geometry, bbox: geometryBbox(r.geometry), source: "saved", analysed: false } })}>
              <span className="flex-1 truncate">{r.name}</span>{r.watch ? <Badge tone="warn">watch</Badge> : null}
              <span className="tm-num text-[10.5px] text-fg-dim">{r.roi_id}</span>
            </button>
          ))}
        </div>
        <WatchCheck />
      </Section>
    </div>
  );
}

function WatchCheck() {
  const m = useMutation({ mutationFn: () => api.post<{ results: { roi_id: string; name: string; new_observations?: { date: string }[]; error?: string }[]; note: string }>("/rois/watchlist/check", {}) });
  return (
    <div className="mt-2">
      <Button size="sm" onClick={() => m.mutate()} disabled={m.isPending}>{m.isPending ? "Checking…" : "Check watched areas for new images"}</Button>
      {m.error && <ErrorNote error={m.error} />}
      {m.data && (
        <div className="mt-1.5 space-y-0.5 text-[11px]">
          {m.data.results.map((r) => <div key={r.roi_id}>{r.name}: {r.error ? <span className="text-danger">{r.error}</span> : `${r.new_observations?.length ?? 0} new image(s)`}</div>)}
          {!m.data.results.length && <div className="text-fg-muted">No watched areas.</div>}
          <div className="text-fg-dim">{m.data.note}</div>
        </div>
      )}
    </div>
  );
}

function downloadArea(a: Area) {
  const blob = new Blob([JSON.stringify({ type: "Feature", properties: { name: a.name }, geometry: a.geometry }, null, 2)], { type: "application/geo+json" });
  const url = URL.createObjectURL(blob);
  const el = document.createElement("a");
  el.href = url; el.download = `${a.name.replace(/[^\w-]+/g, "_")}.geojson`; el.click();
  URL.revokeObjectURL(url);
}
