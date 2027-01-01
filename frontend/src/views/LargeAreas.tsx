"use client";
import Link from "@/components/Link";
import { useRouter, useSearchParams } from "next/navigation";
import { useState } from "react";
import AreaChooser, { Area } from "@/components/AreaChooser";
import DetectorChoice, { Detector } from "@/components/DetectorChoice";
import { BgJob, isActive } from "@/components/JobProgress";
import StaticMap, { bounds, boxOf } from "@/components/StaticMap";
import { Button, ErrorPanel, Facts, Field, LinkButton, Loading, Note, PageHeader, Section, Status } from "@/components/ui";
import { api, ApiError } from "@/lib/api";
import { useCanEdit } from "@/lib/auth";
import { fmt } from "@/lib/format";
import { usePoll } from "@/lib/hooks";
import type { Bbox, Geometry } from "@/lib/types";

type Tile = { row: number; col: number; area_km2: number; geometry: Geometry };
type Plan = { tiles: Tile[]; count: number; tile_km: number; sea_tiles_skipped: number; area_km2: number };
type Child = Tile & { investigation_id: string; status: string; message: string | null; reason: string | null; summary?: { events_created: number; events_updated: number; detections: number } };
type Large = BgJob & { geometry: Geometry; detail: { children: Child[]; tile_km: number; area_km2: number; analysed_km2: number; coverage_pct: number; sea_tiles_skipped: number; totals: { events_created: number; events_updated: number; detections: number } } | null };

const ago = (d: number) => new Date(Date.now() - d * 86400000).toISOString().slice(0, 10);
const COLOUR: Record<string, string> = { succeeded: "var(--color-ok)", running: "var(--color-accent)", queued: "var(--color-muted)", failed: "var(--color-bad)", interrupted: "var(--color-bad)", cancelled: "var(--color-muted)" };

export default function LargeAreas() {
  const id = useSearchParams().get("id");
  return id ? <View id={id} /> : <Start />;
}

function Start() {
  const router = useRouter();
  const canEdit = useCanEdit();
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
      <PageHeader title="Scan a large area" description="For a district, a state or a whole country. The area is cut into parts, and each part is analysed in the background." />
      {canEdit && <Section title="New scan">
        <div className="space-y-4">
          <AreaChooser value={area} onChange={setArea} />
          <div className="grid gap-4 md:grid-cols-3 xl:grid-cols-5">
            <Field label="Size of a part (km)" help="Smaller parts keep the full 10 m detail."><select className="input" value={tile} onChange={(e) => { setTile(+e.target.value); setPlan(null); }}>{[10, 20, 30, 45].map((t) => <option key={t}>{t}</option>)}</select></Field>
            <Field label="Start date"><input type="date" className="input" value={start} max={end} onChange={(e) => setStart(e.target.value)} /></Field>
            <Field label="End date"><input type="date" className="input" value={end} min={start} max={ago(0)} onChange={(e) => setEnd(e.target.value)} /></Field>
            <Field label="What to look for"><select className="input" value={index} onChange={(e) => setIndex(e.target.value)}><option value="ndvi">Vegetation change</option><option value="ndbi">Built-up signal</option><option value="mndwi">Water change</option></select></Field>
            <Field label="Images for each part"><input type="number" className="input num" min={2} max={12} value={obs} onChange={(e) => setObs(+e.target.value)} /></Field>
          </div>
          <DetectorChoice value={det} onChange={setDet} />
          <div className="flex gap-2"><Button disabled={!area || busy} onClick={() => run("plan")}>Show the parts</Button><Button variant="primary" disabled={!plan?.count || busy || end <= start} onClick={() => run("start")}>{plan ? `Scan ${plan.count} parts` : "Scan"}</Button></div>
          {plan && area && <>
            <Note tone={plan.count > 200 ? "warn" : "neutral"}>{plan.count} parts of {plan.tile_km} km cover {fmt(plan.area_km2, 0)} km².{plan.sea_tiles_skipped > 0 && ` ${plan.sea_tiles_skipped} parts that are only open sea are left out.`}{plan.count > 200 && " This is a long job. Add more workers or choose larger parts to finish sooner."}</Note>
            <StaticMap className="h-[340px] rounded-[4px] border border-line" bbox={area.info.bbox as Bbox} shapes={[...plan.tiles.map((t) => ({ geometry: t.geometry, fill: true })), { geometry: area.geometry, color: "var(--color-ink)" }]} label={`${plan.count} planned parts`} />
          </>}
          <ErrorPanel error={err} compact />
        </div>
      </Section>}
      <p className="text-[13.5px]"><Link href="/investigations/">All scans and analyses</Link></p>
    </div>
  );
}

function View({ id }: { id: string }) {
  const canEdit = useCanEdit();
  const { data: j, error, reload } = usePoll<Large>(`/api/large-areas/${id}`, (d) => !d || isActive(d.status), 4000);
  const d = j?.detail;
  if (error) return <ErrorPanel error={error} onRetry={reload} />;
  if (!j) return <Loading />;
  return (
    <div className="space-y-4">
      <PageHeader title={j.name || "Large area"} description={j.message} actions={<><Status value={j.status} />{isActive(j.status) && canEdit && <Button size="sm" onClick={() => api(`/api/jobs/${id}/cancel`, { method: "POST" }).then(reload)}>Cancel</Button>}<LinkButton size="sm" href="/investigations/">All analyses</LinkButton></>} />
      {j.error && <ErrorPanel error={new ApiError(500, { code: "failed", message: j.error.message, hint: j.error.hint, detail: j.error.detail })} compact />}
      {!d ? <Loading label="Planning the parts…" /> : <>
        <Section title="Progress by part" description={`${d.children.filter((c) => c.status === "succeeded").length} of ${d.children.length} parts are done. Empty parts of the map are not analysed yet, so nothing can be said about them.`}>
          <StaticMap className="h-[420px] rounded-[4px] border border-line" bbox={boxOf(d.children.map((t) => bounds(t.geometry)))} shapes={[...d.children.map((t) => ({ geometry: t.geometry, color: COLOUR[t.status] || "var(--color-muted)", fill: true })), { geometry: j.geometry, color: "var(--color-ink)" }]} label={`Map of the ${d.children.length} parts and how far each one is`} />
          <div className="mt-2 flex flex-wrap gap-4 text-[12.5px]">{["succeeded", "running", "queued", "failed"].map((s) => <span key={s} className="inline-flex items-center gap-1.5"><span className="h-3 w-3 rounded-[2px]" style={{ background: COLOUR[s] }} />{s === "failed" ? "no result" : s === "succeeded" ? "done" : s} ({d.children.filter((c) => c.status === s).length})</span>)}</div>
        </Section>
        <Section title="Result so far"><Facts cols={2} rows={[
          { label: "Area", value: `${fmt(d.area_km2, 0)} km²` }, { label: "Analysed", value: `${fmt(d.analysed_km2, 0)} km² (${fmt(d.coverage_pct, 1)} %)` },
          { label: "Single detections", value: d.totals.detections }, { label: "Changes, new and seen again", value: `${d.totals.events_created} and ${d.totals.events_updated}` }]} /></Section>
        <Section title="All parts"><div className="max-h-[480px] overflow-auto"><table className="data"><thead><tr><th>Part</th><th className="text-right">km²</th><th>Status</th><th>Result</th><th className="text-right">New changes</th></tr></thead><tbody>
          {d.children.map((c) => <tr key={c.investigation_id}><td><a href={`/investigation/?id=${c.investigation_id}`}>Row {c.row + 1}, column {c.col + 1}</a></td><td className="num text-right">{fmt(c.area_km2, 0)}</td><td><Status value={c.status} /></td><td className="max-w-md">{c.reason || c.message}</td><td className="num text-right">{c.summary?.events_created ?? "—"}</td></tr>)}
        </tbody></table></div></Section>
      </>}
    </div>
  );
}
