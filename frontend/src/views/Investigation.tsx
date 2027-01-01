"use client";
import Link from "@/components/Link";
import { useRouter, useSearchParams } from "next/navigation";
import { useEffect, useMemo, useState } from "react";
import { DeltaHistogram, ObservationStrip, PeriodBars, TimeSeriesChart } from "@/components/Charts";
import DetectorPanel, { DetectorResult } from "@/components/DetectorPanel";
import { ImageCompare } from "@/components/ImageCompare";
import { ChangeClassLegend, DIFFERENCE_STOPS, IndexLegend, PeriodLegend, RampLegend, UnavailableKey } from "@/components/Legends";
import Map, { Basemap } from "@/components/Map";
import { FAMILIES, familyOf } from "@/lib/explore";
import { Button, Empty, ErrorPanel, Explain, Facts, Info, LinkButton, Loading, Note, PageHeader, Section, Segmented, Status, Tabs } from "@/components/ui";
import { api, apiUrl } from "@/lib/api";
import { EXPORT_INFO } from "@/lib/exports";
import { fmt, fmtBytes, fmtDate, fmtInt, fmtPct, fmtSigned, humanize } from "@/lib/format";
import { usePoll, useApi } from "@/lib/hooks";
import { setCurrentInvestigation } from "@/lib/mode";
import type { Boundary, Job, LandcoverResults as LC, Results } from "@/lib/types";
import LandcoverResults from "./LandcoverResults";

type TabKey = "overview" | "detectors" | "map" | "compare" | "timeline" | "events" | "report";

export default function Investigation() {
  const params = useSearchParams();
  const id = params.get("id");
  useEffect(() => {
    if (id) setCurrentInvestigation(id);
  }, [id]);
  const job = usePoll<Job>(id ? `/api/investigations/${id}` : null, (j) => !j || j.status === "queued" || j.status === "running", 1500);
  if (!id) return <Empty title="No analysis is open" action={<LinkButton href="/investigations/">Open the list of analyses</LinkButton>} />;
  if (job.error) return <><PageHeader title="Analysis" /><ErrorPanel error={job.error} onRetry={job.reload} /></>;
  if (!job.data) return <Loading />;
  const j = job.data;
  if (j.status === "queued" || j.status === "running") return <Progress job={j} />;
  if (j.status !== "succeeded") return <Failed job={j} />;
  return <ResultsView id={id} job={j} />;
}

const STAGES = [
  { at: 0, label: "Searching the satellite catalogue" },
  { at: 0.07, label: "Reading and cloud-masking each image over your area" },
  { at: 0.76, label: "Comparing images pixel by pixel" },
  { at: 0.82, label: "Joining detections of the same place" },
  { at: 0.9, label: "Preparing maps, statistics and reports" },
];

const LC_STAGES = [
  { at: 0, label: "Searching the annual land-cover maps" },
  { at: 0.27, label: "Reading the earlier map over your area" },
  { at: 0.5, label: "Reading the later map over your area" },
  { at: 0.67, label: "Comparing classes pixel by pixel and writing outputs" },
];

function Progress({ job }: { job: Job }) {
  const STAGES_ = job.params.analysis_type === "landcover" ? LC_STAGES : STAGES;
  const stage = STAGES_.filter((s) => job.progress >= s.at).length - 1;
  return (
    <div>
      <PageHeader kicker="Analysis in progress" title={job.roi_name || "Analysis"} description={`${fmtDate(String(job.params.start))} – ${fmtDate(String(job.params.end))} · ${job.investigation_id}`} />
      <Section>
        <div className="max-w-2xl">
          <div className="mb-1 flex justify-between text-[13px]">
            <span className="font-medium">{job.message || "Working"}</span>
            <span className="num text-muted">{Math.round(job.progress * 100)} %</span>
          </div>
          <div className="h-2 w-full overflow-hidden rounded-full bg-line" role="progressbar" aria-valuenow={Math.round(job.progress * 100)} aria-valuemin={0} aria-valuemax={100}>
            <div className="h-full bg-accent transition-all" style={{ width: `${Math.max(3, job.progress * 100)}%` }} />
          </div>
          <ol className="mt-4 space-y-1.5 text-[13.5px]">
            {STAGES_.map((s, i) => (
              <li key={s.label} className={i < stage ? "text-muted" : i === stage ? "font-semibold" : "text-muted/70"}>
                {i < stage ? "✓" : i === stage ? "›" : "·"} {s.label}
              </li>
            ))}
          </ol>
          <p className="caption mt-4">You can leave this page. The work goes on, and the result appears under Analyses.</p>
        </div>
      </Section>
    </div>
  );
}

function Failed({ job }: { job: Job }) {
  const e = job.error;
  return (
    <div>
      <PageHeader kicker="Analysis stopped" title={job.roi_name || "Analysis"} description={job.investigation_id} actions={<LinkButton href="/new/" variant="primary">Start a new analysis</LinkButton>} />
      <div className="max-w-3xl space-y-3">
        <div role="alert" className="rounded-[4px] border border-bad/30 bg-bad-wash p-4">
          <div className="font-semibold text-bad">{e?.message || job.message}</div>
          {e?.hint && <p className="mt-1 text-ink-2">{e.hint}</p>}
          {job.status === "interrupted" && <p className="mt-1 text-ink-2">The server restarted while this analysis was running. Start it again.</p>}
        </div>
        {e?.detail && (
          <details className="panel p-3 text-[12.5px]">
            <summary className="font-medium">Technical details for diagnostics ({e.code})</summary>
            <pre className="mt-2 max-h-80 overflow-auto whitespace-pre-wrap font-mono text-[11.5px]">{e.detail}{"\n\n"}{e.traceback}</pre>
          </details>
        )}
      </div>
    </div>
  );
}

function ResultsView({ id, job }: { id: string; job: Job }) {
  const { data, error, reload } = useApi<Results | LC>(`/api/investigations/${id}/results`);
  const router = useRouter();
  const search = useSearchParams();
  const tab = (search.get("tab") as TabKey) || "overview";
  const setTab = (t: TabKey) => router.replace(`/investigation/?id=${id}&tab=${t}`, { scroll: false });
  if (error) return <ErrorPanel error={error} onRetry={reload} />;
  if (!data) return <Loading label="Loading results…" />;
  if ("kind" in data && data.kind === "landcover") return <LandcoverResults r={data} job={job} />;
  if ((data as { kind?: string }).kind === "radar") return <RadarResults r={data as unknown as Radar} />;
  const r = data as Results;
  const L = (f: string) => apiUrl(r.layer_base_url + f);
  return (
    <div>
      <PageHeader
        kicker={`Results · ${r.investigation_id}`}
        title={r.roi.name}
        description={
          <>
            {fmtDate(r.overview.first_date)} – {fmtDate(r.overview.last_date)} · {r.sensor.display_name.split(" (")[0]} · {r.index_labels[r.index]} change, threshold {r.threshold}
            {" · "}
            {r.data_origin === "live" ? <span className="font-medium text-ok">real satellite data</span>
              : r.data_origin === "test" ? <span className="font-semibold text-warn">TEST DATA (synthetic, not real imagery)</span>
              : <span className="text-muted">data origin not labelled (created before v0.6.0)</span>}
          </>
        }
        actions={
          <>
            <LinkButton href={`/advanced/compare/?inv=${id}`} size="sm">Advanced view</LinkButton>
            <LinkButton href={apiUrl(`/api/reports/${id}`)} size="sm" variant="primary" target="_blank">Open report</LinkButton>
          </>
        }
      />
      <Tabs<TabKey>
        label="Result sections"
        value={tab}
        onChange={setTab}
        tabs={[
          { key: "overview", label: "Overview" },
          { key: "map", label: "Map" },
          { key: "compare", label: "Before & after" },
          ...(r.detectors && Object.keys(r.detectors).length ? [{ key: "detectors" as const, label: "Neural network & radar" }] : []),
          { key: "timeline", label: "Timeline" },
          { key: "events", label: `Changes (${r.events.length})` },
          { key: "report", label: "Report & downloads" },
        ]}
      />
      {tab === "overview" && <Overview r={r} />}
      {tab === "map" && <ResultMap r={r} L={L} />}
      {tab === "detectors" && r.detectors && <DetectorPanel detectors={r.detectors} roi={r.roi.geometry} bbox={r.roi.bbox} url={(f) => (f.endsWith(".tif") ? apiUrl(r.export_base_url + f) : L(f))} />}
      {tab === "compare" && <BeforeAfter r={r} L={L} />}
      {tab === "timeline" && <Timeline r={r} L={L} />}
      {tab === "events" && <RunEvents r={r} />}
      {tab === "report" && <Downloads r={r} />}
      <p className="caption mt-6">Run {r.run_id} · {r.software} · started {job.created_at.slice(0, 16).replace("T", " ")} UTC · analysis grid {r.grid.width} × {r.grid.height} cells of {r.grid.cell_size_m} m ({r.grid.crs})</p>
    </div>
  );
}

type Radar = Pick<Results, "investigation_id" | "software" | "roi" | "events" | "exports"> & { detectors: Partial<Record<"cnn" | "sar", DetectorResult>>; note: string | null; limits: string[]; params: { start?: string; end?: string } };

/** Result of an analysis without any usable optical image: radar evidence and events only. */
function RadarResults({ r }: { r: Radar }) {
  const router = useRouter();
  const base = `/api/investigations/${r.investigation_id}`;
  return (
    <div className="space-y-4">
      <PageHeader kicker={`Radar results · ${r.investigation_id}`} title={r.roi.name} description={`${fmt(r.roi.area_km2, 1)} km² · Sentinel-1 radar`} />
      {r.note && <Note tone="warn">{r.note}</Note>}
      <DetectorPanel detectors={r.detectors} roi={r.roi.geometry} bbox={r.roi.bbox} url={(f) => apiUrl(`${base}/${f.endsWith(".tif") ? "exports" : "layers"}/${f}`)} />
      <Section title={`Changes (${r.events.length})`}>{r.events.length ? <EventTable events={r.events} onOpen={(id) => router.push(`/event/?id=${id}`)} /> : <p className="caption">No patch reached the threshold.</p>}</Section>
      <Section title="Limits and downloads"><ul className="list-disc space-y-1 pl-5 text-[13.5px] text-ink-2">{r.limits.map((l) => <li key={l}>{l}</li>)}</ul><ul className="mt-3 space-y-1 text-[13.5px]">{r.exports.map((e) => <li key={e.key}><a href={apiUrl(`${base}/exports/${e.file}`)} download>{e.file}</a> <span className="caption">{fmtBytes(e.bytes)}</span></li>)}</ul></Section>
      <p className="caption">{r.software}</p>
    </div>
  );
}

/** The answer first: how many changes, of which kind, and the way to them. */
function Found({ r }: { r: Results }) {
  const ev = r.events.filter((e) => e.review_status !== "rejected" && e.lifecycle_state !== "resolved"), of = useApi<{ total: number; area_ha: number }>(`/api/events?run_id=${r.run_id}&include_rejected=false&include_resolved=false&page_size=1`).data;
  const kinds = FAMILIES.map((f) => ({ ...f, n: ev.filter((e) => familyOf(e.change_category) === f.key).length })).filter((f) => f.n);
  const open = ev.filter((e) => e.review_status === "pending").length;
  if (!ev.length) return <section className="panel p-4"><p className="text-[16px]">No change was found between {fmtDate(r.overall.before)} and {fmtDate(r.overall.after)}.</p><p className="mt-1 text-[13.5px] text-ink-2">That means no patch crossed the threshold of {r.overall.summary.threshold}. Small or weak changes can still exist.</p></section>;
  return (
    <section className="panel flex flex-wrap items-center justify-between gap-x-8 gap-y-3 p-4">
      <div><p className="text-[16px]"><strong className="num font-semibold">{fmtInt(of?.total ?? ev.length)} {(of?.total ?? ev.length) === 1 ? "change" : "changes"}</strong>{of && `, ${fmt(of.area_ha, 1)} ha added up`}.</p>
        <ul className="mt-1 flex flex-wrap gap-x-4 gap-y-1 text-[13.5px] text-ink-2">{kinds.map((k) => <li key={k.key} className="inline-flex items-center gap-1.5"><span aria-hidden className="h-2.5 w-2.5 rounded-full" style={{ background: k.color }} />{kinds.length > 1 && `${fmtInt(k.n)} `}{k.label.toLowerCase()}</li>)}</ul>
        {open > 0 && <p className="caption mt-1">A person has not checked {open === ev.length ? "them" : "all of them"} yet. Until then they are possible changes.</p>}</div>
      <LinkButton href={`/events/?run=${r.run_id}`} variant="primary">Look at the changes</LinkButton>
    </section>
  );
}

function Overview({ r }: { r: Results }) {
  const s = r.overall.summary;
  const o = r.overview;
  const q = o.data_quality;
  const series = r.indices.map((k) => ({ key: k, label: r.index_labels[k].split(" ")[0], points: r.time_series.map((t) => ({ date: String(t.date), value: (t[`${k}_median`] as number) ?? null })) }));
  return (
    <div className="space-y-4">
      <Found r={r} />
      <div className="grid grid-cols-1 gap-4 xl:grid-cols-[1.25fr_1fr]">
        <Section title="What the numbers say" description={`Computed from the first (${fmtDate(r.overall.before)}) and last (${fmtDate(r.overall.after)}) processed image and the images between them.`}>
          <ul className="space-y-1.5 text-[14px]">
            {r.insights.map((t, i) => (
              <li key={i} className="flex gap-2"><span className="text-muted">—</span><span>{t}</span></li>
            ))}
          </ul>
          <div className="mt-3 flex flex-wrap items-center gap-3 border-t border-line pt-3 text-[13px]">
            <span className="text-ink-2">Data quality <Info term="data_quality" />:</span>
            <Status value={q.level} label={q.level} />
            {q.notes.map((n) => <span key={n} className="caption">{n}</span>)}
          </div>
          <Explain>
            <p>These statements describe changes in the <strong>{r.index_labels[r.index]}</strong> signal. They say where and by how much the index changed, not why. A decrease in NDVI can be construction, clearing, harvest or drought; check the imagery and the event details.</p>
            <p>“Compared area” excludes pixels hidden by cloud or missing data on either date; those are reported separately and never counted as unchanged.</p>
          </Explain>
        </Section>
        <Section title="What was compared">
          <Facts cols={1} rows={[
            { label: "Analysed area", value: `${fmt(o.analysed_area_ha, 1)} ha`, term: "roi" },
            { label: "Images found, unique, analysed", value: `${o.catalogue_items}, ${o.unique_observations}, ${o.processed_observations}`, term: "duplicate" },
            { label: "First and last image", value: `${fmtDate(o.first_date)} – ${fmtDate(o.last_date)}`, term: "acquisition_date" },
            { label: "Latest image in catalogue", value: fmtDate(o.latest_catalogue_date) },
            { label: "Single detections, all image pairs", value: o.detections, term: "detection" },
            { label: "Changes, new and updated", value: `${o.events_created} and ${o.events_updated}`, term: "event" },
            { label: "Area that could be compared", value: fmtPct(o.comparable_pct_of_roi), term: "comparable_area" },
            { label: "Size of one cell", value: `${r.grid.cell_size_m} m`, term: "analysis_cell" },
          ]} />
        </Section>
      </div>
      <Section title={`Change between ${fmtDate(r.overall.before)} and ${fmtDate(r.overall.after)}`} description={`Each comparable pixel is classed by its ${s.index_label} difference Δ = later − earlier, using the threshold ±${s.threshold}.`}>
        <div className="grid grid-cols-1 gap-6 lg:grid-cols-[1.2fr_1fr]">
          <ChangeClassLegend classes={r.overall.classes} palette={r.palette_hex} />
          <Facts cols={1} rows={[
            { label: `Median ${s.index_label}, earlier`, value: fmt(s.median_before, 3), term: "median_index" },
            { label: `Median ${s.index_label}, later`, value: fmt(s.median_after, 3) },
            { label: "Change of the median", value: `${fmtSigned(s.median_change)}${s.pct_change_of_median !== null ? ` (${fmtSigned(s.pct_change_of_median, 1)} %)` : ""}`, term: "delta" },
            { label: "Changed share of compared area", value: fmtPct(s.changed_pct), term: "changed_pct" },
            { label: "Net change (increase − decrease)", value: `${fmtSigned(s.net_change_ha, 1)} ha`, term: "net_change" },
          ]} />
        </div>
      </Section>
      <Section title="Index over time" description="Median of each index over the clear pixels of the area, per processed image. Medians hide local change; use the map for where change happened.">
        <TimeSeriesChart series={series} yLabel="Median index value" />
      </Section>
    </div>
  );
}

type LayerKey = "classes" | "difference" | "natural" | "false" | "index";

function ResultMap({ r, L }: { r: Results; L: (f: string) => string }) {
  const [layer, setLayer] = useState<LayerKey>("classes");
  const [sceneIdx, setSceneIdx] = useState(r.layers.scenes.length - 1);
  const [opacity, setOpacity] = useState(0.85);
  const [showOutlines, setShowOutlines] = useState(true);
  const [showEvents, setShowEvents] = useState(true);
  const [basemap, setBasemap] = useState<Basemap>("osm");
  const [inspect, setInspect] = useState<{ lng: number; lat: number; data?: Record<string, unknown>; err?: string } | null>(null);
  const [picked, setPicked] = useState<Boundary | null>(null);
  const [events, setEvents] = useState<GeoJSON.FeatureCollection | null>(null);
  useEffect(() => {
    fetch(apiUrl(r.export_base_url + "events.geojson?download=false")).then((x) => x.json()).then(setEvents).catch(() => setEvents(null));
  }, [r.export_base_url]);
  const sc = r.layers.scenes[sceneIdx];
  const ov = layer === "classes" ? r.layers.overall.classes : layer === "difference" ? r.layers.overall.difference : layer === "natural" ? sc.natural : layer === "false" ? sc.false_colour : sc.index[r.index];
  const outlines: GeoJSON.FeatureCollection = useMemo(() => ({
    type: "FeatureCollection",
    features: r.overall.boundaries.map((b) => ({ type: "Feature", id: b.id, geometry: b.geometry as GeoJSON.Geometry, properties: { id: b.id, colour: r.palette_hex[b.class] || "var(--color-ink)", cls: b.class } })),
  }), [r]);
  const doInspect = async (lng: number, lat: number) => {
    setInspect({ lng, lat });
    try {
      const d = await api<Record<string, unknown>>(`/api/investigations/${r.investigation_id}/inspect?lat=${lat}&lon=${lng}`);
      setInspect({ lng, lat, data: d });
    } catch (e) {
      setInspect({ lng, lat, err: (e as Error).message });
    }
  };
  return (
    <div className="grid grid-cols-1 gap-4 xl:grid-cols-[1fr_320px]">
      <div>
        <div className="mb-2 flex flex-wrap items-center gap-3">
          <Segmented<LayerKey> label="Map layer" value={layer} onChange={setLayer} options={[
            { key: "classes", label: "Change classes" }, { key: "difference", label: "Difference" }, { key: "natural", label: "Natural colour" },
            { key: "false", label: "False colour" }, { key: "index", label: `${r.index.toUpperCase()} map` },
          ]} />
          {["natural", "false", "index"].includes(layer) && (
            <select className="input !w-auto" value={sceneIdx} onChange={(e) => setSceneIdx(+e.target.value)} aria-label="Image date">
              {r.layers.scenes.map((s, i) => <option key={s.label} value={i}>{fmtDate(s.date)}</option>)}
            </select>
          )}
        </div>
        <Map
          height={560}
          bbox={r.roi.bbox}
          roi={r.roi.geometry}
          basemap={basemap}
          overlays={ov ? [{ id: "main", url: L(ov.file), coordinates: ov.coordinates, opacity }] : []}
          vectors={[
            ...(showOutlines && ["classes", "difference", "natural"].includes(layer) ? [{ id: "outlines", data: outlines, colorProp: "colour", width: 1.4 }] : []),
            ...(showEvents && events ? [{ id: "events", data: events, color: "var(--color-ink)", width: 1.2 }] : []),
          ]}
          onMapClick={doInspect}
          onFeatureClick={(lid, p) => lid === "outlines" && setPicked(r.overall.boundaries.find((b) => b.id === p.id) || null)}
          marker={inspect ? [inspect.lng, inspect.lat] : null}
          ariaLabel="Results map"
        />
        <div className="mt-2 flex flex-wrap items-center gap-4 text-[13px]">
          <label className="flex items-center gap-1.5">Layer opacity <input type="range" min={0.2} max={1} step={0.05} value={opacity} onChange={(e) => setOpacity(+e.target.value)} className="accent-accent" /></label>
          <label className="flex items-center gap-1.5"><input type="checkbox" checked={showOutlines} onChange={(e) => setShowOutlines(e.target.checked)} /> Change outlines</label>
          <label className="flex items-center gap-1.5"><input type="checkbox" checked={showEvents} onChange={(e) => setShowEvents(e.target.checked)} /> Change Event boundaries (black)</label>
          <Segmented<Basemap> label="Basemap" value={basemap} onChange={setBasemap} options={[{ key: "osm", label: "Map" }, { key: "imagery", label: "Reference imagery" }, { key: "none", label: "None" }]} />
        </div>
      </div>
      <div className="space-y-3">
        <Section title="Legend">
          {layer === "classes" && (
            <div className="space-y-1.5 text-[13px]">
              {r.overall.classes.filter((c) => c.class !== "unchanged").map((c) => (
                <div key={c.class} className="flex items-center gap-2"><span className="inline-block h-3 w-4 rounded-[2px]" style={{ background: r.palette_hex[c.class], opacity: c.class === "not_comparable" ? 0.5 : 1 }} />{c.label}</div>
              ))}
              <div className="caption">No significant change is transparent. Comparison: {fmtDate(r.overall.before)} → {fmtDate(r.overall.after)}.</div>
            </div>
          )}
          {layer === "difference" && <><RampLegend stops={DIFFERENCE_STOPS} left="−0.5 decrease" middle="0" right="+0.5 increase" title={`Δ${r.index.toUpperCase()} (later − earlier)`} /><div className="mt-2"><UnavailableKey /></div></>}
          {layer === "natural" && <p className="text-[13px]">Natural colour (red, green, blue bands) of the image from {fmtDate(sc.date)}, contrast-stretched for this date. {!sc.natural_is_true_colour && "This sensor lacks a blue band: false colour is shown instead."}</p>}
          {layer === "false" && <p className="text-[13px]"><strong>False colour</strong>: near-infrared is shown as red, so healthy vegetation looks bright red. This is not what the eye sees. Image from {fmtDate(sc.date)}.</p>}
          {layer === "index" && <IndexLegend label={r.index_labels[r.index]} range={[r.index_display[r.index][0], r.index_display[r.index][1]]} cmap={r.index_display[r.index][2]} />}
        </Section>
        <Section title="Inspect a location" description="Click anywhere inside the area to read the values the analysis used at that pixel.">
          {!inspect && <p className="caption">No location selected.</p>}
          {inspect && !inspect.data && !inspect.err && <Loading label="Reading pixel values…" />}
          {inspect?.err && <p className="text-[13px] text-bad">{inspect.err}</p>}
          {inspect?.data && <InspectResult d={inspect.data} r={r} />}
        </Section>
        {picked && (
          <Section title={`Change outline ${picked.id}`}>
            <Facts cols={1} rows={[
              { label: "Class", value: humanize(picked.class) },
              { label: "Area", value: `${fmt(picked.area_ha, 2)} ha` },
              { label: "Mean Δ", value: fmtSigned(picked.mean_delta ?? null) },
              { label: "Range of Δ", value: `${fmtSigned(picked.min_delta ?? null)} to ${fmtSigned(picked.max_delta ?? null)}` },
              { label: "Sector", value: picked.sector || "—", term: "sector" },
            ]} />
          </Section>
        )}
      </div>
    </div>
  );
}

function InspectResult({ d, r }: { d: Record<string, unknown>; r: Results }) {
  if (d.status !== "ok") return <p className="text-[13px] text-ink-2">{String(d.message)}</p>;
  const changes = d.changes as { index: string; label: string; before: number | null; after: number | null; abs_change: number | null; class: string | null }[];
  const main = changes.find((c) => c.index === r.index);
  return (
    <div className="space-y-2 text-[13px]">
      <div className="caption num">{Number(d.lat).toFixed(5)}° N, {Number(d.lon).toFixed(5)}° E · {String(d.sector || "")} · cell {String(d.cell_m)} m</div>
      <div>
        <span className="font-semibold">{humanize(String(d.classification))}</span>
        {main && <span className="text-ink-2"> · {r.index.toUpperCase()} {fmt(main.before, 3)} → {fmt(main.after, 3)} (Δ {fmtSigned(main.abs_change)})</span>}
        {d.reason ? <div className="caption">{String(d.reason)}</div> : null}
      </div>
      <table className="data">
        <thead><tr><th>Index</th><th className="text-right">{fmtDate(String(d.before))}</th><th className="text-right">{fmtDate(String(d.after))}</th><th className="text-right">Δ</th></tr></thead>
        <tbody>{changes.map((c) => <tr key={c.index}><td>{c.label}</td><td className="num text-right">{fmt(c.before, 3)}</td><td className="num text-right">{fmt(c.after, 3)}</td><td className="num text-right">{fmtSigned(c.abs_change)}</td></tr>)}</tbody>
      </table>
      <div className="caption">Clear on {String(d.available_dates)} of {r.scenes.length} dates.</div>
    </div>
  );
}

function BeforeAfter({ r, L }: { r: Results; L: (f: string) => string }) {
  const scenes = r.layers.scenes;
  const [b, setB] = useState(0);
  const [a, setA] = useState(scenes.length - 1);
  const [view, setView] = useState<"natural" | "false_colour">("natural");
  const sb = scenes[b], sa = scenes[a];
  const isHeadline = b === 0 && a === scenes.length - 1;
  const img = (s: typeof sb) => (view === "natural" ? s.natural : s.false_colour) || s.natural || s.false_colour;
  return (
    <div className="space-y-4">
      <Section
        title="Earlier and later image"
        description="Both images are drawn on the same analysis grid, so the same pixel is in the same place. Clouds and shadows that were masked appear transparent."
        actions={
          <div className="flex flex-wrap items-center gap-2 text-[13px]">
            <label className="flex items-center gap-1">Earlier<select className="input !w-auto" value={b} onChange={(e) => setB(+e.target.value)}>{scenes.map((s, i) => <option key={s.label} value={i} disabled={i >= a}>{fmtDate(s.date)}</option>)}</select></label>
            <label className="flex items-center gap-1">Later<select className="input !w-auto" value={a} onChange={(e) => setA(+e.target.value)}>{scenes.map((s, i) => <option key={s.label} value={i} disabled={i <= b}>{fmtDate(s.date)}</option>)}</select></label>
            <Segmented label="Rendering" value={view} onChange={setView} options={[{ key: "natural", label: "Natural colour" }, { key: "false_colour", label: "False colour" }]} />
          </div>
        }
      >
        {img(sb) && img(sa) && (
          <ImageCompare before={L(img(sb)!.file)} after={L(img(sa)!.file)} beforeDate={sb.date} afterDate={sa.date}
            overlay={isHeadline ? L(r.layers.overall.classes.file) : undefined} overlayLabel="change classes" />
        )}
        {view === "false_colour" && <p className="caption mt-2">False colour: near-infrared → red, red → green, green → blue. Vegetation appears red; bare and built surfaces grey-blue. Not a natural-colour photograph.</p>}
      </Section>
      <Section title={`Difference ${fmtDate(r.overall.before)} → ${fmtDate(r.overall.after)}`} description={`Δ${r.index.toUpperCase()} for every comparable pixel. Red = the index fell, green = it rose, near-white = little change.`}>
        <div className="grid grid-cols-1 gap-4 lg:grid-cols-[minmax(0,1fr)_minmax(0,1fr)]">
          <figure className="overflow-hidden rounded-[4px] border border-line bg-wash">
            {/* eslint-disable-next-line @next/next/no-img-element */}
            <img src={L(r.layers.overall.difference.file)} alt="Index difference map" className="block w-full [image-rendering:pixelated]" />
          </figure>
          <div className="space-y-3">
            <RampLegend stops={DIFFERENCE_STOPS} left="−0.5 (decrease)" middle="0" right="+0.5 (increase)" title={`Δ${r.index.toUpperCase()} = later − earlier`} note="Values beyond ±0.5 use the end colours." />
            <UnavailableKey />
            <DeltaHistogram bins={r.overall.histogram} threshold={r.threshold} palette={r.palette_hex} indexLabel={r.index.toUpperCase()} />
            <Explain>
              <p>The difference map shows the raw change before any threshold. The histogram shows how much area falls at each Δ value; bars outside the dashed lines (±{r.threshold}) are what GeoPulse counts as significant change.</p>
              <p>Misleading patterns: different seasons (crops, monsoon), haze not caught by the cloud mask, and slight misalignment along sharp edges can all produce apparent change.</p>
            </Explain>
          </div>
        </div>
        {!isHeadline && <Note>Swipe, intensity and any-date difference maps are in Advanced Workspace › Compare dates. The difference above always compares the first and last image.</Note>}
      </Section>
    </div>
  );
}

function Timeline({ r, L }: { r: Results; L: (f: string) => string }) {
  const h = r.history;
  const p = r.params;
  return (
    <div className="space-y-4">
      <Section title="Satellite observations" description="Every catalogue acquisition in the period: the images analysed, images skipped because of clouds or read errors, images not selected by the sampling strategy, and quarters with no image at all.">
        <ObservationStrip rows={r.observation_timeline} start={p.start} end={p.end} />
        <p className="caption mt-1">Hover a mark for its date and cloud cover. {r.overview.gaps_quarter.length ? `Empty quarters: ${r.overview.gaps_quarter.join(", ")}.` : "No empty quarters."}</p>
      </Section>
      {h && (
        <>
          <Section title="Change per period" description="Area that crossed the threshold between each pair of consecutive analysed images.">
            <PeriodBars periods={h.periods} palette={r.palette_hex} />
            <table className="data mt-3">
              <thead><tr><th>From</th><th>To</th><th className="text-right">Decrease (ha)</th><th className="text-right">Increase (ha)</th><th className="text-right">Changed %</th><th className="text-right">Compared (ha)</th></tr></thead>
              <tbody>{h.periods.map((x) => <tr key={x.period}><td>{fmtDate(x.from)}</td><td>{fmtDate(x.to)}</td>{x.error ? <td colSpan={4} className="caption">{x.error}</td> : <><td className="num text-right">{fmt(x.decrease_ha, 1)}</td><td className="num text-right">{fmt(x.increase_ha, 1)}</td><td className="num text-right">{fmt(x.changed_pct, 2)}</td><td className="num text-right">{fmt(x.comparable_ha, 1)}</td></>}</tr>)}</tbody>
            </table>
          </Section>
          {r.layers.history && (
            <Section title="When did each place change?" description="Each pixel is coloured by the most recent period in which it changed significantly. Uncoloured pixels never crossed the threshold.">
              <div className="grid grid-cols-1 gap-4 lg:grid-cols-[minmax(0,1fr)_minmax(0,1fr)]">
                <Map height={380} bbox={r.roi.bbox} roi={r.roi.geometry} overlays={[{ id: "hist", url: L(r.layers.history.last_change.file), coordinates: r.layers.history.last_change.coordinates }]} ariaLabel="Most recent change period map" />
                <div className="space-y-3">
                  <PeriodLegend labels={h.labels.map(fmtDate)} colours={r.layers.history.period_colours} />
                  <Facts cols={1} rows={[
                    { label: "Changed at least once", value: `${fmt(h.summary.ever_changed_ha, 1)} ha` },
                    { label: "Changed in two or more periods", value: `${fmt(h.summary.changed_repeatedly_ha, 1)} ha` },
                    { label: "Never changed (always comparable)", value: `${fmt(h.summary.never_changed_ha, 1)} ha` },
                    { label: "Never comparable", value: `${fmt(h.summary.never_comparable_ha, 1)} ha` },
                  ]} />
                  <p className="caption">First change period and number of changes per pixel are in Advanced Workspace › Change history.</p>
                </div>
              </div>
            </Section>
          )}
        </>
      )}
    </div>
  );
}

function RunEvents({ r }: { r: Results }) {
  const router = useRouter();
  if (!r.events.length) return <Empty title="No change was found">No patch crossed the threshold with the minimum size, so nothing was stored. A lower threshold in the advanced settings also reports weaker change.</Empty>;
  return (
    <Section title="Changes that this analysis found or saw again" description="Detections of the same place on different dates are joined into one change. Open one to see its pictures, history and evidence.">
      <EventTable events={r.events} onOpen={(id) => router.push(`/event/?id=${id}`)} />
      <Explain title="How are changes put together?">
        <p>Each pair of images produces detections (changed patches). A detection joins an existing event when it has the same signal, lies within the distance limit of that kind of change, and the event was seen in the last 400 days (1,200 for building sites); otherwise it starts a new event. Ambiguous matches are flagged for review, not merged silently.</p>
        <p>The evidence score is an uncalibrated heuristic (magnitude, size, cloud-free share), not a probability.</p>
      </Explain>
    </Section>
  );
}

export function EventTable({ events, onOpen }: { events: Results["events"]; onOpen: (id: string) => void }) {
  return (
    <div className="overflow-x-auto">
      <table className="data">
        <thead>
          <tr>
            <th>Event ID</th><th>Region</th><th>Signal <Info term="index" /></th><th>First observed <Info term="first_observed" /></th><th>Last observed</th>
            <th className="text-right">Area (ha) <Info term="affected_area" /></th><th className="text-right">Dates</th><th>Lifecycle</th><th>Review</th>
          </tr>
        </thead>
        <tbody>
          {events.map((e) => (
            <tr key={e.event_id} className="clickable" tabIndex={0} onClick={() => onOpen(e.event_id)} onKeyDown={(k) => k.key === "Enter" && onOpen(e.event_id)}>
              <td className="font-mono text-[12.5px]"><Link href={`/event/?id=${e.event_id}`} onClick={(x) => x.stopPropagation()}>{e.event_id}</Link></td>
              <td>{e.roi_name}</td>
              <td>{e.category_label?.replace(/ \(.*\)$/, "")}</td>
              <td>{fmtDate(e.first_observed_at)}</td>
              <td>{fmtDate(e.last_observed_at)}</td>
              <td className="num text-right">{fmt(e.affected_area_ha, 2)}</td>
              <td className="num text-right">{e.supporting_observation_dates}</td>
              <td><Status value={e.lifecycle_state} /></td>
              <td><Status value={e.review_status} /></td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function Downloads({ r }: { r: Results }) {
  return (
    <div className="space-y-4">
      <Section title="Report" description="A single self-contained page you can share or print.">
        <div className="flex flex-wrap gap-2">
          <LinkButton href={apiUrl(`/api/reports/${r.investigation_id}`)} variant="primary" target="_blank">Open HTML report</LinkButton>
          <LinkButton href={apiUrl(r.export_base_url + "report.html")}>Download HTML</LinkButton>
        </div>
        <p className="caption mt-2">PDF: open the report and use your browser’s Print → Save as PDF. </p>
      </Section>
      <Section title="Data downloads" description="Rasters are in the analysis grid's UTM projection; vectors are in WGS84 longitude/latitude.">
        <table className="data">
          <thead><tr><th>File</th><th>Format</th><th>Contains</th><th className="text-right">Size</th><th /></tr></thead>
          <tbody>
            {r.exports.filter((e) => e.file !== "report.html").map((e) => {
              const info = EXPORT_INFO[e.file];
              return (
                <tr key={e.file}>
                  <td className="font-medium">{info?.label || e.file}<div className="caption font-mono">{e.file}</div></td>
                  <td className="whitespace-nowrap">{info?.format}</td>
                  <td className="max-w-xl text-ink-2">{info?.contains}</td>
                  <td className="num whitespace-nowrap text-right">{fmtBytes(e.bytes)}</td>
                  <td><a href={apiUrl(r.export_base_url + e.file)} className="whitespace-nowrap">Download</a></td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </Section>
      <Button variant="ghost" onClick={() => navigator.clipboard?.writeText(r.investigation_id)}>Copy the number of this analysis</Button>
    </div>
  );
}
