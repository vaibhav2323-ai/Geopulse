"use client";
import { useRouter, useSearchParams } from "next/navigation";
import { useMemo, useState } from "react";
import AreaChooser, { Area } from "@/components/AreaChooser";
import DetectorChoice, { Detector } from "@/components/DetectorChoice";
import { BgJob, isActive } from "@/components/JobProgress";
import ScanProgress from "@/components/ScanProgress";
import Map from "@/components/Map";
import { Button, ErrorPanel, Facts, Field, LinkButton, Loading, Note, PageHeader, Section, Status } from "@/components/ui";
import { api, ApiError } from "@/lib/api";
import { useCanEdit } from "@/lib/auth";
import { fmt, fmtDateTime } from "@/lib/format";
import { useApi, usePoll } from "@/lib/hooks";
import type { Geometry } from "@/lib/types";

type Tile = { row: number; col: number; area_km2: number; geometry: Geometry };
type Plan = { tiles: Tile[]; count: number; tile_km: number; sea_tiles_skipped: number; area_km2: number };
type Child = Tile & { investigation_id: string; status: string; message: string | null; reason: string | null; summary?: { events_created: number; events_updated: number; detections: number } };
type Large = BgJob & { geometry: Geometry; detail: { children: Child[]; tile_km: number; area_km2: number; analysed_km2: number; coverage_pct: number; sea_tiles_skipped: number; totals: { events_created: number; events_updated: number; detections: number } } | null };

const ago = (d: number) => new Date(Date.now() - d * 86400000).toISOString().slice(0, 10);
const COLOUR: Record<string, string> = { succeeded: "#1a7f4b", running: "#0e6178", queued: "#9aa5b1", failed: "#b42318", interrupted: "#b42318", cancelled: "#66717f" };
const fc = (rows: Tile[], colour: (t: Tile, i: number) => string): GeoJSON.FeatureCollection => ({ type: "FeatureCollection", features: rows.map((t, i) => ({ type: "Feature", id: i, geometry: t.geometry as GeoJSON.Geometry, properties: { colour: colour(t, i), id: i } })) });

export default function LargeAreas() {
  const id = useSearchParams().get("id");
  return id ? <View id={id} /> : <Start />;
}

function Start() {
  const router = useRouter();
  const canEdit = useCanEdit();
  const list = useApi<BgJob[]>("/api/large-areas");
  const [area, setAreaState] = useState<Area | null>(null);
  const [tile, setTile] = useState(20);
  const [plan, setPlan] = useState<Plan | null>(null);
  const [start, setStart] = useState(ago(395));
  const [end, setEnd] = useState(ago(1));
  const [index, setIndex] = useState("ndvi");
  const [obs, setObs] = useState(4);
  const [det, setDet] = useState<Detector[]>(["index"]);
  const [err, setErr] = useState<ApiError | null>(null);
  const [busy, setBusy] = useState(false);
  const setArea = (a: Area | null) => { if (a?.geometry !== area?.geometry) setPlan(null); setAreaState(a); };
  const run = async (what: "plan" | "start") => {
    if (!area) return;
    setBusy(true); setErr(null);
    try {
      if (what === "plan") setPlan(await api<Plan>("/api/large-areas/plan", { method: "POST", json: { geometry: area.geometry, tile_km: tile } }));
      else router.push(`/large-areas/?id=${(await api<BgJob>("/api/large-areas", { method: "POST", json: { name: area.name, geometry: area.geometry, tile_km: tile, analysis: { start, end, index, max_observations: obs, detectors: det } } })).job_id}`);
    } catch (e) { setErr(e as ApiError); } finally { setBusy(false); }
  };
  return (
    <div className="space-y-4">
      <PageHeader title="Large areas" description="For districts, states or whole countries. The area is cut into tiles, and every tile is analysed in the background by any free worker." />
      {canEdit && <Section title="New large analysis">
        <div className="space-y-4">
          <AreaChooser value={area} onChange={setArea} />
          <div className="grid gap-4 md:grid-cols-3 xl:grid-cols-5">
            <Field label="Tile size (km)" help="Smaller tiles keep the full 10 m detail."><select className="input" value={tile} onChange={(e) => { setTile(+e.target.value); setPlan(null); }}>{[10, 20, 30, 45].map((t) => <option key={t}>{t}</option>)}</select></Field>
            <Field label="Start date"><input type="date" className="input" value={start} max={end} onChange={(e) => setStart(e.target.value)} /></Field>
            <Field label="End date"><input type="date" className="input" value={end} min={start} max={ago(0)} onChange={(e) => setEnd(e.target.value)} /></Field>
            <Field label="What to look for"><select className="input" value={index} onChange={(e) => setIndex(e.target.value)}><option value="ndvi">Vegetation change</option><option value="ndbi">Built-up signal</option><option value="mndwi">Water change</option></select></Field>
            <Field label="Images per tile"><input type="number" className="input num" min={2} max={12} value={obs} onChange={(e) => setObs(+e.target.value)} /></Field>
          </div>
          <DetectorChoice value={det} onChange={setDet} />
          <div className="flex gap-2"><Button disabled={!area || busy} onClick={() => run("plan")}>Show the tiles</Button><Button variant="primary" disabled={!plan?.count || busy || end <= start} onClick={() => run("start")}>{plan ? `Analyse ${plan.count} tiles` : "Analyse"}</Button></div>
          {plan && area && <>
            <Note tone={plan.count > 200 ? "warn" : "neutral"}>{plan.count} tiles of {plan.tile_km} km cover {fmt(plan.area_km2, 0)} km².{plan.sea_tiles_skipped > 0 && ` ${plan.sea_tiles_skipped} tiles that are only open sea are left out.`}{plan.count > 200 && " This is a long job. Add more workers or choose larger tiles to finish sooner."}</Note>
            <Map height={340} bbox={area.info.bbox} roi={area.geometry} vectors={[{ id: "tiles", data: fc(plan.tiles, () => "#0e6178"), colorProp: "colour", fill: true, width: 1 }]} ariaLabel="Planned tiles" />
          </>}
          <ErrorPanel error={err} compact />
        </div>
      </Section>}
      <Section title="Large analyses">
        <ErrorPanel error={list.error} compact />
        {list.data?.length === 0 && <p className="caption">None yet.</p>}
        {!!list.data?.length && <table className="data"><thead><tr><th>Area</th><th>Status</th><th>Progress</th><th>Started</th></tr></thead><tbody>{list.data.map((j) => <tr key={j.job_id}><td><a href={`/large-areas/?id=${j.job_id}`}>{j.name}</a></td><td><Status value={j.status} /></td><td>{j.message}</td><td>{fmtDateTime(j.created_at)}</td></tr>)}</tbody></table>}
      </Section>
    </div>
  );
}

function View({ id }: { id: string }) {
  const router = useRouter();
  const canEdit = useCanEdit();
  const { data: j, error, reload } = usePoll<Large>(`/api/large-areas/${id}`, (d) => !d || isActive(d.status), 4000);
  const d = j?.detail;
  const tiles = useMemo(() => (d ? fc(d.children, (t) => COLOUR[(t as Child).status] || "#9aa5b1") : null), [d]);
  if (error) return <ErrorPanel error={error} onRetry={reload} />;
  if (!j) return <Loading />;
  return (
    <div className="space-y-4">
      <PageHeader title={j.name || "Large area"} description={j.message} actions={<><Status value={j.status} />{isActive(j.status) && canEdit && <Button size="sm" onClick={() => api(`/api/jobs/${id}/cancel`, { method: "POST" }).then(reload)}>Cancel</Button>}<LinkButton size="sm" href="/large-areas/">All large areas</LinkButton></>} />
      {j.error && <ErrorPanel error={new ApiError(500, { code: "failed", message: j.error.message, hint: j.error.hint, detail: j.error.detail })} compact />}
      {j.scan && <Section title="Progress"><ScanProgress id={id} scan={j.scan} active={isActive(j.status)} canRetry={canEdit} onRetry={reload} /></Section>}
      {!d ? <Loading label="Planning the tiles…" /> : <>
        <Section title="Tiles" description="Click a finished tile to open its result.">
          <Map height={460} roi={j.geometry} vectors={tiles ? [{ id: "tiles", data: tiles, colorProp: "colour", fill: true, width: 1.2 }] : []} onFeatureClick={(_l, p) => { const t = d.children[Number((p as { id: number }).id)]; if (t) router.push(`/investigation/?id=${t.investigation_id}`); }} ariaLabel="Tile status map" />
          <div className="mt-2 flex flex-wrap gap-4 text-[13.5px]">{["succeeded", "running", "queued", "failed"].map((s) => <span key={s} className="inline-flex items-center gap-1.5"><span className="h-3 w-3 rounded-[2px]" style={{ background: COLOUR[s] }} />{s === "failed" ? "no result" : s === "succeeded" ? "done" : s} ({d.children.filter((c) => c.status === s).length})</span>)}</div>
        </Section>
        <Section title="Totals so far"><Facts cols={2} rows={[
          { label: "Area", value: `${fmt(d.area_km2, 0)} km²` }, { label: "Analysed", value: `${fmt(d.analysed_km2, 0)} km² (${fmt(d.coverage_pct, 1)} %)` },
          { label: "Change patches", value: d.totals.detections }, { label: "Change events, new and updated", value: `${d.totals.events_created} and ${d.totals.events_updated}` }]} /></Section>
        <Section title="All tiles"><div className="max-h-[480px] overflow-auto"><table className="data"><thead><tr><th>Tile</th><th className="text-right">km²</th><th>Status</th><th>Result</th><th className="text-right">New events</th></tr></thead><tbody>
          {d.children.map((c) => <tr key={c.investigation_id}><td><a href={`/investigation/?id=${c.investigation_id}`}>Row {c.row + 1}, column {c.col + 1}</a></td><td className="num text-right">{fmt(c.area_km2, 0)}</td><td><Status value={c.status} /></td><td className="max-w-md">{c.reason || c.message}</td><td className="num text-right">{c.summary?.events_created ?? "—"}</td></tr>)}
        </tbody></table></div></Section>
      </>}
    </div>
  );
}
