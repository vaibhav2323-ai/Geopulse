"use client";
// Advanced Workspace: catalogue, context, Copernicus, saved areas, exports, image tool and diagnostics.
// Each view is a thin client over one backend endpoint group; nothing here computes results in the browser.
import Link from "next/link";
import { useState } from "react";
import { ObservationStrip } from "@/components/Charts";
import { InvestigationPicker, WithResults } from "@/components/InvestigationPicker";
import RoiPicker, { RoiValue } from "@/components/RoiPicker";
import { Button, Empty, LinkButton, ErrorPanel, Explain, Facts, Field, Loading, Note, PageHeader, Section, Status } from "@/components/ui";
import { api, ApiError, apiUrl } from "@/lib/api";
import { EXPORT_INFO } from "@/lib/exports";
import { fmt, fmtBytes, fmtDate, humanize } from "@/lib/format";
import { useApi } from "@/lib/hooks";
import type { Job, Meta, ObservationSummary, Page, Results, Roi, SearchResult } from "@/lib/types";

const today = () => new Date().toISOString().slice(0, 10);
const yearsAgo = (n: number) => { const d = new Date(); d.setFullYear(d.getFullYear() - n); return d.toISOString().slice(0, 10); };

/** Runs one async request and keeps its result, error and busy flag. */
function useAction<T>() {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<ApiError | null>(null);
  const [busy, setBusy] = useState(false);
  const run = async (fn: () => Promise<T>) => {
    setBusy(true);
    setError(null);
    try { setData(await fn()); } catch (e) { setError(e as ApiError); } finally { setBusy(false); }
  };
  return { data, error, busy, run, setData };
}

/** Area + date range picker shared by the catalogue, context and radar pages. */
function AreaAndDates({ roi, setRoi, start, setStart, end, setEnd, children }: { roi: RoiValue | null; setRoi: (r: RoiValue | null) => void; start: string; setStart: (s: string) => void; end: string; setEnd: (s: string) => void; children?: React.ReactNode }) {
  const meta = useApi<Meta>("/api/meta");
  if (meta.error) return <ErrorPanel error={meta.error} onRetry={meta.reload} />;
  if (!meta.data) return <Loading label="Loading options…" />;
  return (
    <Section title="Area and period">
      <RoiPicker meta={meta.data} value={roi} onChange={setRoi} advanced />
      <div className="mt-4 flex flex-wrap items-end gap-3">
        <Field label="Start date"><input type="date" className="input" value={start} max={end} onChange={(e) => setStart(e.target.value)} /></Field>
        <Field label="End date"><input type="date" className="input" value={end} max={today()} onChange={(e) => setEnd(e.target.value)} /></Field>
        {children}
      </div>
    </Section>
  );
}

// ------------------------------------------------------------------------------------------------ observations

export function ObservationsView() {
  const meta = useApi<Meta>("/api/meta");
  const [roi, setRoi] = useState<RoiValue | null>(null);
  const [start, setStart] = useState(yearsAgo(2));
  const [end, setEnd] = useState(today());
  const [sensor, setSensor] = useState("sentinel-2-l2a");
  const [cloud, setCloud] = useState(30);
  const [strategy, setStrategy] = useState("best_per_quarter");
  const [maxObs, setMaxObs] = useState(8);
  const s = useAction<SearchResult>();
  const search = () => roi && s.run(() => api<SearchResult>("/api/observations/search", { method: "POST", json: { geometry: roi.geometry, start, end, sensor, max_cloud: cloud, strategy, max_observations: maxObs } }));
  const res = s.data;
  return (
    <div className="space-y-4">
      <PageHeader kicker="Advanced Workspace" title="Observation explorer" description="Search the satellite catalogue without running an analysis: every unique acquisition, duplicates removed, gaps, cloud and coverage, and what the sampling strategy would pick." />
      <AreaAndDates roi={roi} setRoi={setRoi} start={start} setStart={setStart} end={end} setEnd={setEnd}>
        <Field label="Data source" term="sensor"><select className="input" value={sensor} onChange={(e) => setSensor(e.target.value)}>{meta.data?.sensors.map((x) => <option key={x.key} value={x.key}>{x.display_name}</option>)}</select></Field>
        <Field label="Max scene cloud %" term="max_cloud"><input type="number" className="input num !w-24" min={0} max={100} value={cloud} onChange={(e) => setCloud(+e.target.value)} /></Field>
        <Field label="Sampling" term="strategy"><select className="input" value={strategy} onChange={(e) => setStrategy(e.target.value)}>{meta.data?.strategies.map((x) => <option key={x.key} value={x.key}>{x.label}</option>)}</select></Field>
        <Field label="Max observations"><input type="number" className="input num !w-20" min={2} max={40} value={maxObs} onChange={(e) => setMaxObs(+e.target.value)} /></Field>
        <Button variant="primary" onClick={search} disabled={!roi || s.busy}>{s.busy ? "Searching…" : "Search catalogue"}</Button>
      </AreaAndDates>
      <ErrorPanel error={s.error} />
      {res && (
        <>
          <Section title="Summary">
            <Facts cols={4} rows={[
              { label: "Catalogue items", value: fmt(res.catalogue_count, 0), hint: res.truncated ? "Result truncated at the search limit" : undefined },
              { label: "Unique acquisitions", value: fmt(res.unique_count, 0), term: "observation" },
              { label: "Duplicates removed", value: fmt(res.removed.length, 0) },
              { label: "Auto-selected", value: fmt(res.auto_selected.length, 0), term: "strategy" },
            ]} />
            <div className="mt-3"><ObservationStrip rows={res.observations.map((o) => ({ date: o.date, status: res.auto_selected.includes(o.item_id) ? "processed" : "not selected", cloud_cover_pct: o.cloud_cover_pct }))} start={start} end={end} /></div>
            <p className="caption mt-2">{res.note}</p>
            {(res.gaps_quarter.length > 0 || res.gaps_month.length > 0) && <div className="mt-2"><Note tone="warn">No usable image in {res.gaps_quarter.length} quarter(s){res.gaps_quarter.length ? ` (${res.gaps_quarter.join(", ")})` : ""} and {res.gaps_month.length} month(s). Change in those periods can only be bracketed, not dated.</Note></div>}
          </Section>
          <Section title={`Observations (${res.observations.length})`}>
            <div className="max-h-[480px] overflow-auto"><ObsTable rows={res.observations} selected={res.auto_selected} /></div>
          </Section>
          {res.removed.length > 0 && (
            <Section title="Removed duplicates" description="Same date and tile seen twice (for example, reprocessed products). The kept item is shown.">
              <table className="data"><thead><tr><th>Removed</th><th>Reason</th><th>Kept</th></tr></thead>
                <tbody>{res.removed.map((r) => <tr key={r.item_id}><td className="font-mono text-[11.5px]">{r.item_id}</td><td>{r.reason}</td><td className="font-mono text-[11.5px]">{r.kept || "—"}</td></tr>)}</tbody></table>
            </Section>
          )}
        </>
      )}
    </div>
  );
}

function ObsTable({ rows, selected }: { rows: ObservationSummary[]; selected?: string[] }) {
  return (
    <table className="data">
      <thead><tr><th>Date</th><th>Platform</th><th className="text-right">Cloud %</th><th className="text-right">ROI coverage %</th><th>Tile</th><th>Item ID</th>{selected && <th>Selected</th>}</tr></thead>
      <tbody>{rows.map((o) => <tr key={o.item_id}><td>{fmtDate(o.date)}</td><td>{o.platform}</td><td className="num text-right">{fmt(o.cloud_cover_pct, 1)}</td><td className="num text-right">{fmt(o.roi_coverage_pct, 1)}</td><td>{o.tile_id || "—"}</td><td className="font-mono text-[11.5px]">{o.item_id}</td>{selected && <td>{selected.includes(o.item_id) ? "yes" : ""}</td>}</tr>)}</tbody>
    </table>
  );
}

// ------------------------------------------------------------------------------------------------ context

type Landcover = { source: string; caveat: string; years: { year: number; available: boolean; item_id?: string; composition?: { class_name: string; pct: number; area_ha: number }[] }[] };
type Osm = { series: { timestamp: string; value: number }[]; caveat: string; filter: string; attribution: { text: string } };

export function ContextView() {
  const [roi, setRoi] = useState<RoiValue | null>(null);
  const [start, setStart] = useState("2017-01-01");
  const [end, setEnd] = useState(today());
  const lc = useAction<Landcover>();
  const osm = useAction<Osm>();
  const hasKey = useApi<Meta>("/api/meta").data?.context_available?.ohsome;
  const y0 = Math.max(2017, +start.slice(0, 4)), y1 = Math.min(2023, +end.slice(0, 4));
  const classes = Array.from(new Set((lc.data?.years || []).flatMap((y) => (y.composition || []).map((c) => c.class_name))));
  return (
    <div className="space-y-4">
      <PageHeader kicker="Advanced Workspace" title="Land cover & OpenStreetMap context" description="Independent context layers for an area. They help interpret spectral change but do not confirm it." />
      <AreaAndDates roi={roi} setRoi={setRoi} start={start} setStart={setStart} end={end} setEnd={setEnd} />
      <Section title="Land-cover composition" description={`Impact Observatory 10 m annual land cover, available for 2017–2025. Compares ${y0} with ${y1}.`}
        actions={<Button onClick={() => roi && lc.run(() => api<Landcover>("/api/context/landcover", { method: "POST", json: { geometry: roi.geometry, years: [y0, y1] } }))} disabled={!roi || lc.busy}>{lc.busy ? "Reading…" : "Read land cover"}</Button>}>
        <ErrorPanel error={lc.error} compact />
        {!lc.data && !lc.error && <p className="caption">Not loaded yet.</p>}
        {lc.data && (
          <>
            <table className="data"><thead><tr><th>Class</th>{lc.data.years.map((y) => <th key={y.year} className="text-right">{y.year} %{!y.available && " (no data)"}</th>)}</tr></thead>
              <tbody>{classes.map((c) => <tr key={c}><td>{c}</td>{lc.data!.years.map((y) => <td key={y.year} className="num text-right">{fmt(y.composition?.find((r) => r.class_name === c)?.pct ?? null, 1)}</td>)}</tr>)}</tbody></table>
            <p className="caption mt-2">{lc.data.source}. {lc.data.caveat}</p>
          </>
        )}
      </Section>
      <Section title="Mapped road length (OpenStreetMap history)" description="Yearly total length of mapped roads inside the area, from the ohsome API. Needs a free OHSOME_API_KEY in the backend .env."
        actions={<Button onClick={() => roi && osm.run(() => api<Osm>("/api/context/osm-roads", { method: "POST", json: { geometry: roi.geometry, start, end } }))} disabled={!roi || osm.busy || !hasKey}>{osm.busy ? "Querying…" : "Query OSM history"}</Button>}>
        <ErrorPanel error={osm.error} compact />
        {!osm.data && !osm.error && <p className="caption">{hasKey === false ? "This server has no ohsome key, so the road history is switched off." : "Not loaded yet."}</p>}
        {osm.data && (
          <>
            <table className="data"><thead><tr><th>Snapshot</th><th className="text-right">Mapped length (km)</th></tr></thead>
              <tbody>{osm.data.series.map((p) => <tr key={p.timestamp}><td>{fmtDate(p.timestamp)}</td><td className="num text-right">{fmt(p.value / 1000, 2)}</td></tr>)}</tbody></table>
            <p className="caption mt-2">{osm.data.caveat} Filter: <code>{osm.data.filter}</code></p>
          </>
        )}
      </Section>
    </div>
  );
}

// ------------------------------------------------------------------------------------------------ copernicus

type CdseStatus = { catalogue: string; account_configured: boolean; s3_keys_configured: boolean; pixel_reads: string; product_download: string };
type S1 = { count: number; note: string; items: { item_id: string; acquired_at: string; platform: string; mode: string; polarizations: string; orbit: string; relative_orbit: number; product_type: string }[] };

export function CopernicusView() {
  const st = useApi<CdseStatus>("/api/copernicus/status");
  const [roi, setRoi] = useState<RoiValue | null>(null);
  const [start, setStart] = useState(yearsAgo(1));
  const [end, setEnd] = useState(today());
  const s1 = useAction<S1>();
  return (
    <div className="space-y-4">
      <PageHeader kicker="Advanced Workspace" title="Copernicus Data Space & radar" description="Credential status for Copernicus Data Space Ecosystem (CDSE) and a Sentinel-1 radar catalogue search." />
      <Section title="CDSE configuration" description="Read from the backend's environment. Values are never sent to the browser; only whether they are set.">
        <ErrorPanel error={st.error} compact />
        {st.data && <Facts cols={2} rows={[
          { label: "Catalogue search", value: st.data.catalogue },
          { label: "S3 keys (pixel reads)", value: <Status value={st.data.s3_keys_configured ? "ok" : "warn"} label={st.data.pixel_reads} /> },
          { label: "Account (product download)", value: <Status value={st.data.account_configured ? "ok" : "warn"} label={st.data.product_download} /> },
        ]} />}
        <div className="mt-3"><Note>Full SAFE product download remains available in the Streamlit dashboard and command line only. It is not exposed through the web API because products are several GB; see IMPLEMENTATION_STATUS.md.</Note></div>
      </Section>
      <AreaAndDates roi={roi} setRoi={setRoi} start={start} setStart={setStart} end={end} setEnd={setEnd}>
        <Button variant="primary" onClick={() => roi && s1.run(() => api<S1>("/api/copernicus/sentinel1/search", { method: "POST", json: { geometry: roi.geometry, start, end, max_items: 100 } }))} disabled={!roi || s1.busy}>{s1.busy ? "Searching…" : "Search Sentinel-1"}</Button>
      </AreaAndDates>
      <ErrorPanel error={s1.error} />
      {s1.data && (
        <Section title={`Sentinel-1 GRD acquisitions (${s1.data.count})`} description="Radar images the area regardless of cloud. Interferometric Wide (IW) mode only.">
          <Note tone="warn">{s1.data.note}</Note>
          <div className="mt-3 max-h-[480px] overflow-auto"><table className="data"><thead><tr><th>Acquired</th><th>Platform</th><th>Mode</th><th>Polarisations</th><th>Orbit</th><th className="text-right">Relative orbit</th><th>Item ID</th></tr></thead>
            <tbody>{s1.data.items.map((i) => <tr key={i.item_id}><td>{fmtDate(i.acquired_at)}</td><td>{i.platform}</td><td>{i.mode}</td><td>{i.polarizations}</td><td>{i.orbit}</td><td className="num text-right">{i.relative_orbit ?? "—"}</td><td className="font-mono text-[11.5px]">{i.item_id}</td></tr>)}</tbody></table></div>
        </Section>
      )}
    </div>
  );
}

// ------------------------------------------------------------------------------------------------ saved areas

type RoiDetail = Roi & { runs: { run_id: string; created_at: string; start?: string; end?: string }[]; event_count: number };

export function RoisView() {
  const list = useApi<Roi[]>("/api/rois");
  const [open, setOpen] = useState<string | null>(null);
  const detail = useApi<RoiDetail>(open ? `/api/rois/${open}` : null);
  const chk = useAction<{ checked_from: string | null; new_observations: ObservationSummary[] }>();
  const [checked, setChecked] = useState<string | null>(null);
  return (
    <div className="space-y-4">
      <PageHeader kicker="Advanced Workspace" title="Saved areas & watchlist" description="Every area that has been investigated is saved here. Watched areas can be checked for newer satellite images." />
      <ErrorPanel error={list.error} onRetry={list.reload} />
      {list.data && list.data.length === 0 && <Empty title="No saved areas yet">An area is saved automatically when an investigation runs.</Empty>}
      {list.data && list.data.length > 0 && (
        <Section>
          <table className="data"><thead><tr><th>Name</th><th className="text-right">Area (km²)</th><th>Watched</th><th>Last checked</th><th>Latest acquisition seen</th><th /></tr></thead>
            <tbody>{list.data.map((r) => (
              <tr key={r.roi_id} className={open === r.roi_id ? "bg-wash" : ""}>
                <td><button className="font-medium text-accent hover:underline" onClick={() => setOpen(r.roi_id)}>{r.name}</button><div className="caption font-mono">{r.roi_id}</div></td>
                <td className="num text-right">{fmt(r.area_km2 ?? null, 2)}</td>
                <td>{r.watch ? "yes" : "no"}</td>
                <td>{r.last_checked_at ? fmtDate(r.last_checked_at) : "never"}</td>
                <td>{r.last_seen_acquisition ? fmtDate(r.last_seen_acquisition) : "—"}</td>
                <td><Button size="sm" disabled={chk.busy} onClick={() => { setChecked(r.roi_id); chk.run(() => api(`/api/rois/${r.roi_id}/check`, { method: "POST" })).then(list.reload); }}>{chk.busy && checked === r.roi_id ? "Checking…" : "Check for new images"}</Button></td>
              </tr>))}</tbody></table>
          <p className="caption mt-2">This button checks once. For automatic checks with alerts, use <a href="/monitoring/">Monitoring</a>.</p>
        </Section>
      )}
      {checked && (chk.error || chk.data) && (
        <Section title="Check result">
          <ErrorPanel error={chk.error} compact />
          {chk.data && (chk.data.new_observations.length === 0
            ? <p className="text-[13px]">No acquisitions newer than {chk.data.checked_from ? fmtDate(chk.data.checked_from) : "the last run"}.</p>
            : <ObsTable rows={chk.data.new_observations} />)}
        </Section>
      )}
      {open && (
        <Section title="Area details">
          <ErrorPanel error={detail.error} compact />
          {detail.data && (
            <>
              <Facts cols={3} rows={[{ label: "Change Events", value: <Link href={`/advanced/events/?roi=${open}`}>{detail.data.event_count}</Link> }, { label: "Analysis runs", value: detail.data.runs.length }, { label: "Created", value: fmtDate(detail.data.created_at) }]} />
              {detail.data.runs.length > 0 && <table className="data mt-3"><thead><tr><th>Run</th><th>Created</th></tr></thead><tbody>{detail.data.runs.map((x) => <tr key={x.run_id}><td className="font-mono text-[11.5px]">{x.run_id}</td><td>{fmtDate(x.created_at)}</td></tr>)}</tbody></table>}
            </>
          )}
        </Section>
      )}
    </div>
  );
}

// ------------------------------------------------------------------------------------------------ exports

export function ExportsView() {
  const runs = useApi<Record<string, unknown>[]>("/api/runs?limit=100");
  const legacy = useApi<Record<string, unknown>[]>("/api/events/legacy?limit=200");
  return (
    <div className="space-y-4">
      <PageHeader kicker="Advanced Workspace" title="All exports" description="Every file produced for an investigation, the provenance of every analysis run, and the older change register." actions={<InvestigationPicker />} />
      <WithResults>{(r) => <ExportTable r={r} />}</WithResults>
      <Section title="All Change Events" description="Every event in the database, across all areas.">
        <div className="flex gap-2"><LinkButton href={apiUrl("/api/events/export/geojson")}>Download GeoJSON</LinkButton><LinkButton href={apiUrl("/api/events/export/json")}>Download JSON with history</LinkButton></div>
      </Section>
      <Section title="Analysis runs (provenance)">
        <ErrorPanel error={runs.error} compact />
        {runs.data && <GenericTable rows={runs.data} />}
      </Section>
      <Section title="Legacy change register (v0.2)" description="Kept readable for backward compatibility. New runs write Change Events instead.">
        <ErrorPanel error={legacy.error} compact />
        {legacy.data && (legacy.data.length ? <GenericTable rows={legacy.data} /> : <p className="caption">Empty.</p>)}
      </Section>
    </div>
  );
}

function ExportTable({ r }: { r: Results }) {
  return (
    <Section title={`Files of ${r.investigation_id}`} description={<>Raster files are GeoTIFFs in the run&apos;s UTM projection ({r.grid.crs}). Vector files are GeoJSON in WGS84.</>}>
      <table className="data"><thead><tr><th>File</th><th>Format</th><th>Contains</th><th className="text-right">Size</th><th /></tr></thead>
        <tbody>{r.exports.map((e) => { const info = EXPORT_INFO[e.file]; return (
          <tr key={e.file}><td><div className="font-medium">{info?.label || e.file}</div><div className="caption font-mono">{e.file}</div></td><td>{info?.format}</td><td className="text-ink-2">{info?.contains}</td><td className="num text-right">{fmtBytes(e.bytes)}</td><td><a href={apiUrl(r.export_base_url + e.file)}>Download</a></td></tr>); })}</tbody></table>
    </Section>
  );
}

function GenericTable({ rows }: { rows: Record<string, unknown>[] }) {
  if (!rows.length) return <p className="caption">No rows.</p>;
  const cols = Object.keys(rows[0]).filter((c) => !/geometry|_json$/.test(c)).slice(0, 10);
  const cell = (v: unknown) => (v === null || v === undefined ? "—" : typeof v === "object" ? JSON.stringify(v).slice(0, 80) : String(v));
  return (
    <div className="max-h-[420px] overflow-auto"><table className="data"><thead><tr>{cols.map((c) => <th key={c}>{humanize(c)}</th>)}</tr></thead>
      <tbody>{rows.map((r, i) => <tr key={i}>{cols.map((c) => <td key={c} className={typeof r[c] === "number" ? "num text-right" : /_id$/.test(c) ? "font-mono text-[11.5px]" : ""}>{cell(r[c])}</td>)}</tr>)}</tbody></table></div>
  );
}

// ------------------------------------------------------------------------------------------------ image tool

type Cmp = { changed_pct: number; note: string; before: string; after: string; difference: string };

export function ToolsView() {
  const [a, setA] = useState<File | null>(null);
  const [b, setB] = useState<File | null>(null);
  const [thr, setThr] = useState(0.18);
  const r = useAction<Cmp>();
  const go = () => {
    if (!a || !b) return;
    const fd = new FormData();
    fd.append("before", a);
    fd.append("after", b);
    r.run(() => api<Cmp>(`/api/tools/compare-images?threshold=${thr}`, { method: "POST", body: fd }));
  };
  return (
    <div className="space-y-4">
      <PageHeader kicker="Advanced Workspace" title="Image-pair difference tool" description="Compare two ordinary pictures (PNG/JPEG) of the same scene. A demonstration fallback for when satellite catalogues are unreachable." />
      <Note tone="warn">This tool has no georeferencing, no spectral index and no area. The result is a brightness difference between two pictures and is not an Earth-observation measurement.</Note>
      <Section>
        <div className="flex flex-wrap items-end gap-3">
          <Field label="Earlier image"><input type="file" accept="image/png,image/jpeg" onChange={(e) => setA(e.target.files?.[0] || null)} /></Field>
          <Field label="Later image"><input type="file" accept="image/png,image/jpeg" onChange={(e) => setB(e.target.files?.[0] || null)} /></Field>
          <Field label="Threshold" help="0.05–0.5 on a 0–1 brightness scale."><input type="number" className="input num !w-24" step={0.01} min={0.05} max={0.5} value={thr} onChange={(e) => setThr(+e.target.value)} /></Field>
          <Button variant="primary" onClick={go} disabled={!a || !b || r.busy}>{r.busy ? "Comparing…" : "Compare"}</Button>
        </div>
      </Section>
      <ErrorPanel error={r.error} />
      {r.data && (
        <Section title={`Changed pixels: ${fmt(r.data.changed_pct, 2)} %`} description={r.data.note}>
          <div className="grid grid-cols-1 gap-3 md:grid-cols-3">
            {(["before", "after", "difference"] as const).map((k) => (
              <figure key={k}>
                {/* eslint-disable-next-line @next/next/no-img-element */}
                <img src={r.data![k]} alt={`${k} image`} className="w-full border border-line" />
                <figcaption className="caption mt-1">{k === "difference" ? "Difference heat map (brighter = larger difference)" : humanize(k)}</figcaption>
              </figure>
            ))}
          </div>
        </Section>
      )}
    </div>
  );
}

// ------------------------------------------------------------------------------------------------ diagnostics

type Health = { status: string; version: string; event_schema: string; database: string; data_dir: string; job_workers: number; active_jobs: string[] };
type Prov = Record<string, Record<string, unknown> | boolean>;

export function DiagnosticsView() {
  const health = useApi<Health>("/api/health");
  const [check, setCheck] = useState(false);
  const prov = useApi<Prov>(`/api/providers/status${check ? "?check=true" : ""}`);
  const jobs = useApi<Page<Job>>("/api/investigations?page_size=100");
  const failed = jobs.data?.items.filter((j) => j.status === "failed" || j.status === "interrupted") || [];
  return (
    <div className="space-y-4">
      <PageHeader kicker="Advanced Workspace" title="Diagnostics" description="Backend health, data-source configuration and reachability, and technical details of failed investigations." />
      <Section title="Backend">
        <ErrorPanel error={health.error} onRetry={health.reload} compact />
        {health.data && <Facts cols={2} rows={[
          { label: "Status", value: <Status value={health.data.status} /> },
          { label: "Version", value: health.data.version },
          { label: "Event schema", value: health.data.event_schema },
          { label: "Job workers", value: `${health.data.job_workers} (active: ${health.data.active_jobs.length})` },
          { label: "Database", value: <code className="text-[12px]">{health.data.database}</code> },
          { label: "Data folder", value: <code className="text-[12px]">{health.data.data_dir}</code> },
        ]} />}
        <p className="caption mt-2">Interactive API documentation: <a href={apiUrl("/api/docs")} target="_blank" rel="noreferrer">{apiUrl("/api/docs")}</a></p>
      </Section>
      <Section title="Data sources" actions={<Button size="sm" onClick={() => { if (check) prov.reload(); else setCheck(true); }} disabled={prov.loading}>{prov.loading ? "Checking…" : "Test reachability"}</Button>}>
        <ErrorPanel error={prov.error} compact />
        {prov.data && (
          <table className="data"><thead><tr><th>Source</th><th>Configuration</th><th>Reachable</th></tr></thead>
            <tbody>{Object.entries(prov.data).filter(([, v]) => typeof v === "object").map(([k, v]) => { const o = v as Record<string, unknown>; return (
              <tr key={k}><td><div className="font-medium">{humanize(k)}</div><div className="caption">{String(o.label || "")}</div></td>
                <td className="text-[12.5px]">{Object.entries(o).filter(([kk]) => !["label", "reachable", "http_status", "probe_ms", "probe_error"].includes(kk)).map(([kk, vv]) => <div key={kk}><span className="text-muted">{humanize(kk)}:</span> {vv === null ? "—" : String(vv)}</div>)}</td>
                <td>{o.reachable === undefined ? <span className="caption">not tested</span> : <><Status value={o.reachable ? "ok" : "bad"} label={o.reachable ? `yes (${o.probe_ms} ms)` : "no"} />{o.probe_error ? <div className="caption">{String(o.probe_error)}</div> : null}</>}</td></tr>); })}</tbody></table>
        )}
      </Section>
      <Section title={`Failed or interrupted investigations (${failed.length})`}>
        {failed.length === 0 && <p className="caption">None.</p>}
        {failed.map((j) => (
          <div key={j.investigation_id} className="border-t border-line py-3 first:border-t-0">
            <div className="flex flex-wrap items-baseline gap-3"><Link href={`/investigation/?id=${j.investigation_id}`} className="font-mono text-[12px]">{j.investigation_id}</Link><Status value={j.status} /><span className="caption">{j.roi_name} · {fmtDate(j.created_at)}</span></div>
            {j.error && <p className="mt-1 text-[13px]"><strong>{j.error.code}</strong>: {j.error.message}</p>}
            {j.error?.traceback && <Explain title="Technical details (traceback)"><pre className="max-h-72 overflow-auto whitespace-pre-wrap text-[11px]">{j.error.traceback}</pre></Explain>}
          </div>
        ))}
      </Section>
    </div>
  );
}
