"use client";
// Advanced Workspace analysis views. All numbers come from backend endpoints that call the existing Python functions
// (compare_two, change_timeline, inspect_point); the browser only chooses parameters and displays results.
import Link from "next/link";
import { useEffect, useMemo, useState } from "react";
import { DeltaHistogram, INDEX_COLORS, ObservationStrip, TimeSeriesChart } from "@/components/Charts";
import { ImageCompare } from "@/components/ImageCompare";
import { InvestigationPicker, WithResults } from "@/components/InvestigationPicker";
import { ChangeClassLegend, DIFFERENCE_STOPS, INTENSITY_STOPS, IndexLegend, PeriodLegend, RampLegend, UnavailableKey } from "@/components/Legends";
import Map from "@/components/Map";
import { Button, ErrorPanel, Explain, Facts, Field, Info, Loading, Note, PageHeader, Section, Segmented } from "@/components/ui";
import { api, ApiError, apiUrl } from "@/lib/api";
import { fmt, fmtDate, fmtPct, fmtSigned, humanize } from "@/lib/format";
import { useApi } from "@/lib/hooks";
import type { Comparison, Meta, Period, Results } from "@/lib/types";

function Header({ title, description }: { title: string; description: string }) {
  return <PageHeader kicker="Advanced Workspace" title={title} description={description} actions={<InvestigationPicker />} />;
}

// ------------------------------------------------------------------------------------------------ overview

const SECTIONS: [string, string, string][] = [
  ["/advanced/new/", "Configure investigation", "Every analysis setting: index, threshold, moderate level, sampling, season months, cloud and clear-fraction limits, comparison strategy, patch size, cell size, grid size, colour scheme, event-association thresholds, manual image selection."],
  ["/advanced/observations/", "Observation explorer", "Full catalogue search with duplicates removed, monthly and quarterly gaps, cloud and coverage per image, and the sampling result."],
  ["/advanced/compare/", "Compare dates", "Any two processed dates, any index and threshold; side-by-side and swipe views, synchronised maps, difference and change-strength layers, histogram, per-index table, change outlines."],
  ["/advanced/history/", "Change history", "When each pixel changed: most recent and first change period, number of periods with change, per-sector history."],
  ["/advanced/areas/", "Area-wise statistics", "3 × 3 or 5 × 5 sector statistics for any comparison."],
  ["/advanced/inspect/", "Pixel inspector", "All index values at one location on every processed date."],
  ["/advanced/pairs/", "Image pairs & quality", "Per-pair statistics, processing log, observation status, index time series table and event-association decisions."],
  ["/advanced/events/", "Event management", "Lifecycle transitions, review, notes, hypotheses, merge, split, land-cover evidence, provenance, GeoJSON/JSON export."],
  ["/advanced/context/", "Land cover & OSM", "Impact Observatory land-cover composition (2017–2025) and OpenStreetMap road-length history (needs key)."],
  ["/advanced/copernicus/", "Copernicus & radar", "Copernicus credential status and Sentinel-1 radar catalogue search."],
  ["/advanced/rois/", "Saved areas & watchlist", "Saved ROIs, watchlist flag and a manual check for newer images."],
  ["/advanced/exports/", "All exports", "Every export of an investigation, analysis-run provenance table and the legacy v0.2 change register."],
  ["/advanced/tools/", "Image-pair tool", "Non-geospatial difference of two ordinary images (demonstration fallback)."],
  ["/advanced/diagnostics/", "Diagnostics", "Backend health, data-source reachability, job errors with technical details, API documentation."],
];

export function AdvancedHome() {
  return (
    <div>
      <PageHeader kicker="Advanced Workspace" title="Advanced Workspace" description="Every implemented GeoPulse capability, grouped by task. It uses the same backend and the same investigations as Guided mode, so you can switch at any time without losing results." actions={<InvestigationPicker />} />
      <Section>
        <table className="data">
          <thead><tr><th className="w-56">Section</th><th>What you can do there</th></tr></thead>
          <tbody>{SECTIONS.map(([href, label, desc]) => <tr key={href}><td><Link href={href} className="font-medium">{label}</Link></td><td className="text-ink-2">{desc}</td></tr>)}</tbody>
        </table>
      </Section>
      <p className="caption mt-3">The Streamlit dashboard (streamlit run app.py) remains available as a fallback during the migration; see MIGRATION_LOG.md.</p>
    </div>
  );
}

// ------------------------------------------------------------------------------------------------ compare

type CmpParams = { before: string; after: string; index: string; threshold: number; moderate: string; sectors: number; palette: string };

function useComparison(r: Results, p: CmpParams) {
  const [data, setData] = useState<Comparison | null>(null);
  const [err, setErr] = useState<ApiError | null>(null);
  const [busy, setBusy] = useState(false);
  const run = async () => {
    setBusy(true);
    setErr(null);
    const qs = new URLSearchParams({ before: p.before, after: p.after, index: p.index, threshold: String(p.threshold), sectors: String(p.sectors), palette: p.palette });
    if (p.moderate) qs.set("moderate_threshold", p.moderate);
    try {
      setData(await api<Comparison>(`/api/investigations/${r.investigation_id}/compare?${qs}`));
    } catch (e) {
      setErr(e as ApiError);
    } finally {
      setBusy(false);
    }
  };
  return { data, err, busy, run };
}

function CmpControls({ r, p, set, onRun, busy, meta }: { r: Results; p: CmpParams; set: (p: CmpParams) => void; onRun: () => void; busy: boolean; meta: Meta | null }) {
  const labels = r.scenes.map((s) => s.label);
  return (
    <div className="flex flex-wrap items-end gap-3">
      <Field label="Earlier date (A)"><select className="input" value={p.before} onChange={(e) => set({ ...p, before: e.target.value })}>{labels.map((l) => <option key={l} value={l} disabled={l >= p.after}>{fmtDate(l)}</option>)}</select></Field>
      <Field label="Later date (B)"><select className="input" value={p.after} onChange={(e) => set({ ...p, after: e.target.value })}>{labels.map((l) => <option key={l} value={l} disabled={l <= p.before}>{fmtDate(l)}</option>)}</select></Field>
      <Field label="Index" term="index"><select className="input" value={p.index} onChange={(e) => set({ ...p, index: e.target.value })}>{r.indices.map((i) => <option key={i} value={i}>{r.index_labels[i]}</option>)}</select></Field>
      <Field label="Threshold" term="threshold"><input type="number" className="input num !w-24" step={0.01} min={0.01} max={2} value={p.threshold} onChange={(e) => set({ ...p, threshold: +e.target.value })} /></Field>
      <Field label="Moderate" term="moderate_threshold"><input type="number" className="input num !w-24" step={0.01} min={0.01} placeholder="off" value={p.moderate} onChange={(e) => set({ ...p, moderate: e.target.value })} /></Field>
      <Field label="Sectors" term="sector"><select className="input" value={p.sectors} onChange={(e) => set({ ...p, sectors: +e.target.value })}><option value={3}>3 × 3</option><option value={5}>5 × 5</option></select></Field>
      <Field label="Colours"><select className="input !w-60" value={p.palette} onChange={(e) => set({ ...p, palette: e.target.value })}>{meta && Object.keys(meta.palettes).map((k) => <option key={k}>{k}</option>)}</select></Field>
      <Button variant="primary" onClick={onRun} disabled={busy || p.before >= p.after}>{busy ? "Comparing…" : "Compare"}</Button>
    </div>
  );
}

function defaultsFor(r: Results): CmpParams {
  return { before: r.scenes[0].label, after: r.scenes[r.scenes.length - 1].label, index: r.index, threshold: r.threshold, moderate: r.moderate_threshold ? String(r.moderate_threshold) : "", sectors: 3, palette: r.palette };
}

export function CompareDates() {
  return (
    <div>
      <Header title="Compare dates" description="Compare any two processed images with any index and threshold. Recomputed on the backend from the stored cloud-masked rasters." />
      <WithResults>{(r) => <CompareBody r={r} key={r.investigation_id} />}</WithResults>
    </div>
  );
}

function CompareBody({ r }: { r: Results }) {
  const meta = useApi<Meta>("/api/meta");
  const [p, setP] = useState<CmpParams>(defaultsFor(r));
  const { data: c, err, busy, run } = useComparison(r, p);
  const [layer, setLayer] = useState<"classes" | "difference" | "intensity">("classes");
  const [rendering, setRendering] = useState<"natural" | "false_colour" | "index">("natural");
  // eslint-disable-next-line react-hooks/exhaustive-deps
  useEffect(() => { queueMicrotask(run); }, []);
  const L = (f: string) => apiUrl(r.layer_base_url + f);
  const sb = r.layers.scenes.find((s) => s.label === (c?.before || p.before))!;
  const sa = r.layers.scenes.find((s) => s.label === (c?.after || p.after))!;
  const pick = (s: typeof sb) => (rendering === "index" ? s.index[c?.summary.index || p.index] : rendering === "natural" ? s.natural : s.false_colour) || s.natural;
  return (
    <div className="space-y-4">
      <Section><CmpControls r={r} p={p} set={setP} onRun={run} busy={busy} meta={meta.data} /></Section>
      <ErrorPanel error={err} />
      {busy && !c && <Loading label="Comparing…" />}
      {c && (
        <>
          <Section title={`Images: ${fmtDate(c.before)} (A) and ${fmtDate(c.after)} (B)`} actions={<Segmented label="Rendering" value={rendering} onChange={setRendering} options={[{ key: "natural", label: "Natural colour" }, { key: "false_colour", label: "False colour" }, { key: "index", label: `${c.summary.index.toUpperCase()} map` }]} />}>
            {pick(sb) && pick(sa) && <ImageCompare before={L(pick(sb)!.file)} after={L(pick(sa)!.file)} beforeDate={sb.date} afterDate={sa.date} overlay={c.layers && L(c.layers.classes.file)} overlayLabel="change classes" />}
            {rendering === "index" && <div className="mt-2"><IndexLegend label={r.index_labels[c.summary.index]} range={[r.index_display[c.summary.index][0], r.index_display[c.summary.index][1]]} cmap={r.index_display[c.summary.index][2]} /></div>}
            {rendering === "false_colour" && <p className="caption mt-2">False colour (NIR-R-G): vegetation appears red.</p>}
          </Section>
          <Section title="Synchronised maps" description="Left: later image. Right: the selected change layer. Panning or zooming one map moves the other." actions={<Segmented label="Change layer" value={layer} onChange={setLayer} options={[{ key: "classes", label: "Classes" }, { key: "difference", label: "Difference" }, { key: "intensity", label: "Strength |Δ|" }]} />}>
            <div className="grid grid-cols-1 gap-3 lg:grid-cols-2">
              <Map height={420} syncKey="cmp" bbox={r.roi.bbox} roi={r.roi.geometry} overlays={sa.natural ? [{ id: "img", url: L(sa.natural.file), coordinates: sa.natural.coordinates }] : []} ariaLabel="Later image map" />
              <Map height={420} syncKey="cmp" bbox={r.roi.bbox} roi={r.roi.geometry} overlays={c.layers ? [{ id: "chg", url: L(c.layers[layer].file), coordinates: c.layers[layer].coordinates, opacity: 0.9 }] : []}
                vectors={layer === "classes" ? [{ id: "b", data: { type: "FeatureCollection", features: c.boundaries.map((b) => ({ type: "Feature", geometry: b.geometry as GeoJSON.Geometry, properties: { colour: c.palette_hex?.[b.class] } })) }, colorProp: "colour", width: 1.2 }] : []} ariaLabel="Change layer map" />
            </div>
            <div className="mt-3 flex flex-wrap gap-6">
              {layer === "classes" && <span className="caption">Colours as in the class table below.</span>}
              {layer === "difference" && <RampLegend stops={DIFFERENCE_STOPS} left="−0.5" middle="0" right="+0.5" title={`Δ${c.summary.index.toUpperCase()} (B − A)`} />}
              {layer === "intensity" && <RampLegend stops={INTENSITY_STOPS} left="0" right="≥ 0.5" title="Change strength |Δ| (direction ignored)" />}
              <UnavailableKey />
            </div>
          </Section>
          <div className="grid grid-cols-1 gap-4 xl:grid-cols-2">
            <Section title="Change classes"><ChangeClassLegend classes={c.classes} palette={c.palette_hex || r.palette_hex} /></Section>
            <Section title="Summary">
              <Facts cols={1} rows={[
                { label: "Compared area", value: `${fmt(c.summary.comparable_area_ha, 1)} ha (${fmtPct(c.summary.comparable_pct_of_roi)})`, term: "comparable_area" },
                { label: `Median ${c.summary.index_label} A → B`, value: `${fmt(c.summary.median_before, 3)} → ${fmt(c.summary.median_after, 3)}`, term: "median_index" },
                { label: "Median change", value: `${fmtSigned(c.summary.median_change)} (${fmtSigned(c.summary.pct_change_of_median, 1)} %)` },
                { label: "Mean signed change", value: fmtSigned(c.summary.mean_signed_change) },
                { label: "Changed share", value: fmtPct(c.summary.changed_pct), term: "changed_pct" },
                { label: "Affected share of ROI", value: fmtPct(c.summary.affected_pct_of_roi) },
                { label: "Net change", value: `${fmtSigned(c.summary.net_change_ha, 1)} ha`, term: "net_change" },
              ]} />
              {c.insights && <ul className="mt-3 space-y-1 text-[13px]">{c.insights.map((t, i) => <li key={i}>— {t}</li>)}</ul>}
            </Section>
          </div>
          <Section title="Distribution of Δ"><DeltaHistogram bins={c.histogram} threshold={c.summary.threshold} palette={c.palette_hex || r.palette_hex} indexLabel={c.summary.index.toUpperCase()} /></Section>
          <Section title="All indices for the same two dates" description="Each index compared over pixels valid on both dates, with the same threshold.">
            <table className="data"><thead><tr><th>Index</th><th className="text-right">Median A</th><th className="text-right">Median B</th><th className="text-right">Change</th><th className="text-right">% change of median</th><th className="text-right">% pixels ≤ −thr</th><th className="text-right">% pixels ≥ +thr</th></tr></thead>
              <tbody>{c.per_index.map((x) => <tr key={x.key}><td><span className="mr-1.5 inline-block h-2 w-3 rounded-[1px]" style={{ background: INDEX_COLORS[x.key] }} />{x.index}</td><td className="num text-right">{fmt(x.median_before, 3)}</td><td className="num text-right">{fmt(x.median_after, 3)}</td><td className="num text-right">{fmtSigned(x.median_change)}</td><td className="num text-right">{fmtSigned(x.pct_change_of_median, 1)}</td><td className="num text-right">{fmt(x.pct_pixels_decrease, 2)}</td><td className="num text-right">{fmt(x.pct_pixels_increase, 2)}</td></tr>)}</tbody></table>
            <Explain><p>% change of the median is relative to |median A| and is unstable when the median is near zero (common for NDWI/NDBI). Prefer the absolute change.</p></Explain>
          </Section>
          <Section title={`Change outlines (${c.boundaries.length})`} description="Patches of at least 4 pixels after a sieve filter, largest first (max 400).">
            <div className="max-h-96 overflow-auto">
              <table className="data"><thead><tr><th>ID</th><th>Class</th><th className="text-right">Area (ha)</th><th className="text-right">Mean Δ</th><th className="text-right">Min Δ</th><th className="text-right">Max Δ</th><th>Sector</th><th>Location</th></tr></thead>
                <tbody>{c.boundaries.map((b) => <tr key={b.id}><td className="font-mono text-[12px]">{b.id}</td><td>{humanize(b.class)}</td><td className="num text-right">{fmt(b.area_ha, 2)}</td><td className="num text-right">{fmtSigned(b.mean_delta ?? null)}</td><td className="num text-right">{fmtSigned(b.min_delta ?? null)}</td><td className="num text-right">{fmtSigned(b.max_delta ?? null)}</td><td>{b.sector}</td><td className="num caption">{b.lat.toFixed(5)}, {b.lon.toFixed(5)}</td></tr>)}</tbody></table>
            </div>
          </Section>
          <Section title="Findings (plain-language, from these numbers)"><ul className="space-y-1 text-[13.5px]">{c.findings.map((f, i) => <li key={i}>— {f}</li>)}</ul></Section>
        </>
      )}
    </div>
  );
}

// ------------------------------------------------------------------------------------------------ areas

export function AreaStats() {
  return (
    <div>
      <Header title="Area-wise statistics" description="The area's bounding grid split into equal sectors; each sector's change statistics are computed separately." />
      <WithResults>{(r) => <AreasBody r={r} key={r.investigation_id} />}</WithResults>
    </div>
  );
}

function AreasBody({ r }: { r: Results }) {
  const meta = useApi<Meta>("/api/meta");
  const [p, setP] = useState<CmpParams>(defaultsFor(r));
  const { data: c, err, busy, run } = useComparison(r, p);
  const [metric, setMetric] = useState<"changed_pct" | "decrease_pct" | "increase_pct">("changed_pct");
  // eslint-disable-next-line react-hooks/exhaustive-deps
  useEffect(() => { queueMicrotask(run); }, []);
  const n = c ? Math.round(Math.sqrt(c.sectors.length)) : 3;
  const maxV = c ? Math.max(...c.sectors.map((s) => Number(s[metric]) || 0), 0.001) : 1;
  const shade = (v: number) => `rgba(14, 97, 120, ${0.08 + 0.85 * (v / maxV)})`;
  return (
    <div className="space-y-4">
      <Section><CmpControls r={r} p={p} set={setP} onRun={run} busy={busy} meta={meta.data} /></Section>
      <ErrorPanel error={err} />
      {c && (
        <div className="grid grid-cols-1 gap-4 xl:grid-cols-[380px_minmax(0,1fr)]">
          <Section title="Sector map" actions={<select className="input !w-auto" value={metric} onChange={(e) => setMetric(e.target.value as typeof metric)} aria-label="Metric"><option value="changed_pct">Changed %</option><option value="decrease_pct">Decrease %</option><option value="increase_pct">Increase %</option></select>}>
            <div className="grid gap-0.5" style={{ gridTemplateColumns: `repeat(${n}, minmax(0,1fr))` }}>
              {c.sectors.map((s) => (
                <div key={s.sector} className="flex aspect-square flex-col items-center justify-center rounded-[2px] p-1 text-center" style={{ background: shade(Number(s[metric]) || 0), color: Number(s[metric]) / maxV > 0.55 ? "#fff" : "var(--color-ink)" }} title={`${s.sector}: ${fmt(Number(s[metric]), 2)} %`}>
                  <span className="text-[10.5px] leading-tight">{s.sector.replace(/^R\d+C\d+ \(|\)$/g, "")}</span>
                  <span className="num text-[13px] font-semibold">{fmt(Number(s[metric]), 1)}%</span>
                </div>
              ))}
            </div>
            <p className="caption mt-2">North is up. Shade: {metric.replace("_pct", "")} % of each sector&apos;s compared area (darker = more). Sectors partly outside the ROI only count ROI pixels.</p>
          </Section>
          <Section title="Sector table">
            <div className="overflow-x-auto">
              <table className="data"><thead><tr><th>Sector</th><th className="text-right">ROI area (ha)</th><th className="text-right">Compared %</th><th className="text-right">Decrease (ha)</th><th className="text-right">Increase (ha)</th><th className="text-right">Changed %</th><th className="text-right">Moderate %</th><th className="text-right">Median A</th><th className="text-right">Median B</th></tr></thead>
                <tbody>{c.sectors.map((s) => <tr key={s.sector}><td>{s.sector}</td><td className="num text-right">{fmt(s.roi_area_ha, 1)}</td><td className="num text-right">{fmt(s.comparable_pct, 1)}</td><td className="num text-right">{fmt(s.decrease_ha, 2)}</td><td className="num text-right">{fmt(s.increase_ha, 2)}</td><td className="num text-right">{fmt(s.changed_pct, 2)}</td><td className="num text-right">{fmt(s.moderate_pct, 2)}</td><td className="num text-right">{fmt(Number(s[`${c.summary.index}_median_before`]), 3)}</td><td className="num text-right">{fmt(Number(s[`${c.summary.index}_median_after`]), 3)}</td></tr>)}</tbody></table>
            </div>
          </Section>
        </div>
      )}
    </div>
  );
}

// ------------------------------------------------------------------------------------------------ history

type History = { periods: Period[]; summary: Record<string, number>; labels: string[]; sector_periods: Record<string, unknown>[]; layers: Record<"last_change" | "first_change" | "change_count", { file: string; coordinates: [number, number][] }>; period_colours: string[]; max_count: number; layer_base_url: string };

export function ChangeHistory() {
  return (
    <div>
      <Header title="Change history" description="Per-pixel history across consecutive processed images: when each place last and first changed, and how often." />
      <WithResults>{(r) => <HistoryBody r={r} key={r.investigation_id} />}</WithResults>
    </div>
  );
}

function HistoryBody({ r }: { r: Results }) {
  const [index, setIndex] = useState(r.index);
  const [thr, setThr] = useState(r.threshold);
  const [sectors, setSectors] = useState(3);
  const [mode, setMode] = useState<"last_change" | "first_change" | "change_count">("last_change");
  const [h, setH] = useState<History | null>(null);
  const [err, setErr] = useState<ApiError | null>(null);
  const [busy, setBusy] = useState(false);
  const [shown, setShown] = useState("");
  const now = `${index}, threshold ${thr}, ${sectors} × ${sectors} sectors`;
  const run = async () => {
    setBusy(true);
    setErr(null);
    try { setH(await api<History>(`/api/investigations/${r.investigation_id}/history?index=${index}&threshold=${thr}&sectors=${sectors}`)); setShown(now); } catch (e) { setErr(e as ApiError); } finally { setBusy(false); }
  };
  // eslint-disable-next-line react-hooks/exhaustive-deps
  useEffect(() => { queueMicrotask(run); }, []);
  return (
    <div className="space-y-4">
      <Section>
        <div className="flex flex-wrap items-end gap-3">
          <Field label="Index"><select className="input" value={index} onChange={(e) => setIndex(e.target.value)}>{r.indices.map((i) => <option key={i} value={i}>{r.index_labels[i]}</option>)}</select></Field>
          <Field label="Threshold" term="threshold"><input type="number" className="input num !w-24" step={0.01} value={thr} onChange={(e) => setThr(+e.target.value)} /></Field>
          <Field label="Sectors"><select className="input" value={sectors} onChange={(e) => setSectors(+e.target.value)}><option value={3}>3 × 3</option><option value={5}>5 × 5</option></select></Field>
          <Button variant="primary" onClick={run} disabled={busy}>{busy ? "Computing…" : "Update"}</Button>
          {shown && !busy && <span className="caption pb-2" role="status">{shown === now ? `Shown: ${now}` : "Press “Update” to apply the new settings"}</span>}
        </div>
      </Section>
      <ErrorPanel error={err} />
      {h && (
        <>
          <Section title="Map" actions={<Segmented label="Colour pixels by" value={mode} onChange={setMode} options={[{ key: "last_change", label: "Most recent change" }, { key: "first_change", label: "First change" }, { key: "change_count", label: "Number of changes" }]} />}>
            <div className="grid grid-cols-1 gap-4 lg:grid-cols-[minmax(0,1.4fr)_minmax(0,1fr)]">
              <Map height={440} bbox={r.roi.bbox} roi={r.roi.geometry} overlays={[{ id: "h", url: apiUrl(h.layer_base_url + h.layers[mode].file), coordinates: h.layers[mode].coordinates }]} ariaLabel="Change history map" />
              <div className="space-y-3">
                {mode !== "change_count" ? <PeriodLegend labels={h.labels.map(fmtDate)} colours={h.period_colours} /> : <RampLegend stops={["#ffeda0", "#b10026"]} left="1 period" right={`${h.max_count} periods`} title="Number of periods with |Δ| ≥ threshold" />}
                <Facts cols={1} rows={Object.entries(h.summary).map(([k, v]) => ({ label: humanize(k.replace("_ha", "")), value: `${fmt(v, 1)} ha` }))} />
                <Explain><p>Period k means between image k−1 and image k. “Most recent” keeps the latest period in which a pixel crossed the threshold; “first” the earliest. Pixels that change back and forth (crops, water level) show high counts.</p></Explain>
              </div>
            </div>
          </Section>
          <Section title="Per-sector history" description="Decrease / increase area per sector and period.">
            <div className="max-h-96 overflow-auto">
              <table className="data"><thead><tr><th>Sector</th><th>From</th><th>To</th><th className="text-right">Decrease (ha)</th><th className="text-right">Increase (ha)</th><th className="text-right">Changed %</th><th className="text-right">Compared %</th></tr></thead>
                <tbody>{h.sector_periods.map((s, i) => <tr key={i}><td>{String(s.sector)}</td><td>{fmtDate(String(s.from))}</td><td>{fmtDate(String(s.to))}</td><td className="num text-right">{fmt(Number(s.decrease_ha), 2)}</td><td className="num text-right">{fmt(Number(s.increase_ha), 2)}</td><td className="num text-right">{fmt(s.changed_pct as number | null, 2)}</td><td className="num text-right">{fmt(Number(s.comparable_pct), 1)}</td></tr>)}</tbody></table>
            </div>
          </Section>
        </>
      )}
    </div>
  );
}

// ------------------------------------------------------------------------------------------------ inspect

export function PixelInspector() {
  return (
    <div>
      <Header title="Pixel inspector" description="Click a location to read every index on every processed date at that pixel, straight from the run's rasters." />
      <WithResults>{(r) => <InspectBody r={r} key={r.investigation_id} />}</WithResults>
    </div>
  );
}

type Inspect = { status: string; message?: string; lat: number; lon: number; row?: number; col?: number; x?: number; y?: number; crs?: string; cell_m: number; sector?: string; classification?: string; reason?: string | null;
  series?: Record<string, number | string | boolean | null>[]; indices?: string[]; before?: string; after?: string; changes?: { index: string; label: string; before: number | null; after: number | null; abs_change: number | null; pct_change: number | null; class: string | null }[];
  period_changes?: { from: string; to: string; delta: number; class: string }[]; available_dates?: number };

function InspectBody({ r }: { r: Results }) {
  const [pt, setPt] = useState<[number, number] | null>(null);
  const [d, setD] = useState<Inspect | null>(null);
  const [err, setErr] = useState<ApiError | null>(null);
  const [scene, setScene] = useState(r.layers.scenes.length - 1);
  const [before, setBefore] = useState(r.scenes[0].label);
  const [after, setAfter] = useState(r.scenes[r.scenes.length - 1].label);
  const go = async (lng: number, lat: number) => {
    setPt([lng, lat]);
    setErr(null);
    try { setD(await api<Inspect>(`/api/investigations/${r.investigation_id}/inspect?lat=${lat}&lon=${lng}&before=${encodeURIComponent(before)}&after=${encodeURIComponent(after)}`)); } catch (e) { setErr(e as ApiError); }
  };
  const sc = r.layers.scenes[scene];
  return (
    <div className="grid grid-cols-1 gap-4 xl:grid-cols-[1fr_440px]">
      <div>
        <div className="mb-2 flex flex-wrap gap-3 text-[13px]">
          <label className="flex items-center gap-1">Background image<select className="input !w-auto" value={scene} onChange={(e) => setScene(+e.target.value)}>{r.layers.scenes.map((s, i) => <option key={s.label} value={i}>{fmtDate(s.date)}</option>)}</select></label>
          <label className="flex items-center gap-1">Compare A<select className="input !w-auto" value={before} onChange={(e) => setBefore(e.target.value)}>{r.scenes.map((s) => <option key={s.label} value={s.label}>{fmtDate(s.date)}</option>)}</select></label>
          <label className="flex items-center gap-1">B<select className="input !w-auto" value={after} onChange={(e) => setAfter(e.target.value)}>{r.scenes.map((s) => <option key={s.label} value={s.label}>{fmtDate(s.date)}</option>)}</select></label>
        </div>
        <Map height={560} bbox={r.roi.bbox} roi={r.roi.geometry} overlays={sc.natural ? [{ id: "bg", url: apiUrl(r.layer_base_url + sc.natural.file), coordinates: sc.natural.coordinates }] : []} onMapClick={go} marker={pt} ariaLabel="Pixel inspector map" />
        <p className="caption mt-1">Click inside the area. Values are for one analysis cell ({r.grid.cell_size_m} m).</p>
      </div>
      <Section title="Values at this location">
        <ErrorPanel error={err} compact />
        {!d && <p className="caption">No location selected.</p>}
        {d && d.status !== "ok" && <p className="text-[13px]">{d.message}</p>}
        {d && d.status === "ok" && (
          <div className="space-y-3 text-[13px]">
            <Facts cols={1} rows={[
              { label: "Location", value: `${d.lat.toFixed(5)}, ${d.lon.toFixed(5)}` },
              { label: "Grid cell (row, col)", value: `${d.row}, ${d.col}`, hint: d.crs },
              { label: "Sector", value: d.sector || "—" },
              { label: `Class A → B (${r.index.toUpperCase()})`, value: humanize(d.classification), hint: d.reason || undefined },
              { label: "Clear on", value: `${d.available_dates} of ${d.series?.length} dates` },
            ]} />
            <table className="data"><thead><tr><th>Index</th><th className="text-right">A</th><th className="text-right">B</th><th className="text-right">Δ</th><th className="text-right">% <Info text="Only reported when |A| ≥ 0.05; percentages of near-zero values are meaningless." /></th></tr></thead>
              <tbody>{d.changes?.map((c) => <tr key={c.index}><td>{c.label}</td><td className="num text-right">{fmt(c.before, 3)}</td><td className="num text-right">{fmt(c.after, 3)}</td><td className="num text-right">{fmtSigned(c.abs_change)}</td><td className="num text-right">{fmtSigned(c.pct_change, 1)}</td></tr>)}</tbody></table>
            {d.series && d.indices && (
              <TimeSeriesChart height={200} yLabel="Index value at pixel" series={d.indices.map((k) => ({ key: k, label: k.toUpperCase(), points: d.series!.map((s) => ({ date: String(s.date), value: (s[k] as number | null) ?? null })) }))} />
            )}
            <table className="data"><thead><tr><th>Period</th><th className="text-right">Δ{r.index.toUpperCase()}</th><th>Class</th></tr></thead>
              <tbody>{d.period_changes?.map((p) => <tr key={p.from + p.to}><td>{fmtDate(p.from)} → {fmtDate(p.to)}</td><td className="num text-right">{fmtSigned(p.delta)}</td><td>{humanize(p.class)}</td></tr>)}</tbody></table>
          </div>
        )}
      </Section>
    </div>
  );
}

// ------------------------------------------------------------------------------------------------ pairs & quality

export function PairsQuality() {
  return (
    <div>
      <Header title="Image pairs & quality" description="Everything the pipeline recorded about each image and each compared pair." />
      <WithResults>{(r) => <PairsBody r={r} />}</WithResults>
    </div>
  );
}

function PairsBody({ r }: { r: Results }) {
  const tsCols = useMemo(() => (r.time_series[0] ? Object.keys(r.time_series[0]) : []), [r]);
  return (
    <div className="space-y-4">
      <Section title="Observation status" description="Every catalogue observation and what happened to it."><ObservationStrip rows={r.observation_timeline} start={r.params.start} end={r.params.end} /></Section>
      <Section title="Processing log" description="Per selected image: loaded, excluded for low clear fraction, or failed (with the error).">
        <table className="data"><thead><tr><th>Date</th><th>Item ID</th><th>Status</th><th className="text-right">ROI clear fraction</th><th>Error</th></tr></thead>
          <tbody>{r.processing_log.map((l) => <tr key={l.item_id}><td>{fmtDate(l.date)}</td><td className="font-mono text-[11.5px]">{l.item_id}</td><td>{humanize(l.status)}</td><td className="num text-right">{fmt(l.clear_fraction ?? null, 3)}</td><td className="caption">{l.error}</td></tr>)}</tbody></table>
      </Section>
      <Section title="Index time series (table)">
        <div className="overflow-x-auto"><table className="data"><thead><tr>{tsCols.map((c) => <th key={c}>{humanize(c)}</th>)}</tr></thead>
          <tbody>{r.time_series.map((t, i) => <tr key={i}>{tsCols.map((c) => <td key={c} className={typeof t[c] === "number" ? "num text-right" : c === "item_id" ? "font-mono text-[11.5px]" : ""}>{typeof t[c] === "number" ? fmt(t[c] as number, c.endsWith("_median") ? 4 : 2) : String(t[c] ?? "—")}</td>)}</tr>)}</tbody></table></div>
      </Section>
      <Section title="Compared pairs" description={`Comparison strategy: ${r.params.pair_mode}. Each pair produced up to 40 detections (largest first).`}>
        <div className="overflow-x-auto"><table className="data"><thead><tr><th>Earlier</th><th>Later</th><th className="text-right">Changed %</th><th className="text-right">Loss (ha)</th><th className="text-right">Gain (ha)</th><th className="text-right">Mean |Δ|</th><th className="text-right">Season gap (days) <Info term="uncertainty_flags" /></th><th className="text-right">Detections</th><th>Error</th></tr></thead>
          <tbody>{r.pairs.map((p, i) => { const b = p.before as { date: string }, a = p.after as { date: string }; return <tr key={i}><td>{fmtDate(b.date)}</td><td>{fmtDate(a.date)}</td><td className="num text-right">{fmt(p.changed_pct as number, 2)}</td><td className="num text-right">{fmt(p.loss_area_ha as number, 2)}</td><td className="num text-right">{fmt(p.gain_area_ha as number, 2)}</td><td className="num text-right">{fmt(p.mean_abs_change as number, 4)}</td><td className="num text-right">{String(p.season_gap_days ?? "—")}</td><td className="num text-right">{String(p.detections)}</td><td className="caption">{String(p.error || "")}</td></tr>; })}</tbody></table></div>
        {r.pairs.some((p) => Number(p.detections) >= 40) && <div className="mt-2"><Note tone="warn">At least one pair reached the 40-detection cap; smaller patches were not recorded. Raise the minimum patch size or threshold to reduce fragmentation.</Note></div>}
      </Section>
      <Section title={`Event-association decisions (${r.association_decisions.length})`} description="For every detection: CREATE a new event or ATTACH to an existing one, with the criteria that decided it.">
        <div className="max-h-[420px] overflow-auto"><table className="data"><thead><tr><th>Detection</th><th>Action</th><th>Event</th><th>Ambiguous</th><th>Reason</th></tr></thead>
          <tbody>{r.association_decisions.map((d, i) => <tr key={i}><td className="font-mono text-[11.5px]">{String(d.detection_id)}</td><td>{String(d.action)}</td><td className="font-mono text-[11.5px]"><Link href={`/advanced/event/?id=${d.event_id}`}>{String(d.event_id)}</Link></td><td>{d.ambiguous ? "yes" : "no"}</td><td className="caption">{String(d.reason)}</td></tr>)}</tbody></table></div>
      </Section>
    </div>
  );
}

export { fmtDate };
