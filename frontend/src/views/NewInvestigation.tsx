"use client";
import { useRouter } from "next/navigation";
import { useMemo, useState } from "react";
import RoiPicker, { RoiValue } from "@/components/RoiPicker";
import { ObservationStrip } from "@/components/Charts";
import DetectorChoice, { Detector } from "@/components/DetectorChoice";
import { Button, ErrorPanel, Explain, Field, Info, Loading, Note, PageHeader, Section } from "@/components/ui";
import { api, ApiError } from "@/lib/api";
import { fmt, fmtDate, fmtInt } from "@/lib/format";
import { useApi } from "@/lib/hooks";
import { setCurrentInvestigation } from "@/lib/mode";
import type { Job, Meta, SearchResult } from "@/lib/types";

const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
const STEPS = ["Area", "Time period", "Data source", "Analysis type", "Review & run"] as const;

function isoDaysAgo(n: number) {
  return new Date(Date.now() - n * 86400000).toISOString().slice(0, 10);
}

export default function NewInvestigation({ advanced = false }: { advanced?: boolean }) {
  const { data: meta, error: metaErr, reload } = useApi<Meta>("/api/meta");
  if (metaErr) return <><PageHeader title="New investigation" /><ErrorPanel error={metaErr} onRetry={reload} /></>;
  if (!meta) return <Loading label="Loading settings from the backend…" />;
  return <Wizard meta={meta} advanced={advanced} />;
}

function Wizard({ meta, advanced }: { meta: Meta; advanced: boolean }) {
  const router = useRouter();
  const d = meta.defaults;
  const [step, setStep] = useState(0);
  const [roi, setRoi] = useState<RoiValue | null>(null);
  const [start, setStart] = useState("2022-01-01");
  const [end, setEnd] = useState(isoDaysAgo(1));
  const [sensor, setSensor] = useState<string>(String(d.sensor));
  const [analysis, setAnalysis] = useState(meta.analysis_types[0].key);
  // advanced settings (defaults = backend defaults)
  const [maxCloud, setMaxCloud] = useState(d.max_cloud);
  const [strategy, setStrategy] = useState(d.strategy);
  const [maxObs, setMaxObs] = useState(d.max_observations);
  const [months, setMonths] = useState<number[]>([]);
  const [threshold, setThreshold] = useState(d.threshold);
  const [moderate, setModerate] = useState<string>("");
  const [indexOverride, setIndexOverride] = useState<string>("");
  const [pairMode, setPairMode] = useState(d.pair_mode);
  const [minPixels, setMinPixels] = useState(d.min_pixels);
  const [minClear, setMinClear] = useState(d.min_clear_fraction);
  const [resolution, setResolution] = useState<string>("");
  const [maxGrid, setMaxGrid] = useState(d.max_grid_dimension);
  const [palette, setPalette] = useState(d.palette);
  const [assoc, setAssoc] = useState<Record<string, number | string | boolean | null>>(d.association);
  const [detectors, setDetectors] = useState<Detector[]>(["index"]);
  // search + run
  const [search, setSearch] = useState<SearchResult | null>(null);
  const [searching, setSearching] = useState(false);
  const [selected, setSelected] = useState<string[]>([]);
  const [err, setErr] = useState<ApiError | null>(null);
  const [submitting, setSubmitting] = useState(false);

  const sensorDef = meta.sensors.find((s) => s.key === sensor)!;
  const at = meta.analysis_types.find((a) => a.key === analysis)!;
  const isLC = at.kind === "landcover";
  const isCtx = at.kind === "context";
  const index = indexOverride || at.index;
  const indexDef = meta.indices.find((i) => i.key === index)!;
  const indexOk = sensorDef.supported_indices.includes(index);
  const dateError = end <= start ? "The end date must be after the start date." : end > isoDaysAgo(0) ? "The end date cannot be in the future." : null;
  const spanDays = Math.round((Date.parse(end) - Date.parse(start)) / 86400000);

  const searchKey = JSON.stringify([roi?.geometry, start, end, sensor, maxCloud, strategy, maxObs, months]);
  const [searchedKey, setSearchedKey] = useState("");
  const stale = search !== null && searchedKey !== searchKey;

  const runSearch = async () => {
    if (!roi) return;
    setSearching(true);
    setErr(null);
    try {
      const r = await api<SearchResult>("/api/observations/search", {
        method: "POST",
        json: { geometry: roi.geometry, start, end, sensor, max_cloud: maxCloud, strategy, max_observations: maxObs, season_months: months },
      });
      setSearch(r);
      setSelected(r.auto_selected);
      setSearchedKey(searchKey);
    } catch (e) {
      setSearch(null);
      setErr(e as ApiError);
    } finally {
      setSearching(false);
    }
  };

  const run = async () => {
    if (!roi) return;
    setSubmitting(true);
    setErr(null);
    try {
      const job = await api<Job>("/api/investigations", {
        method: "POST",
        json: {
          roi_name: roi.name, geometry: roi.geometry, start, end, sensor, max_cloud: maxCloud, strategy, max_observations: maxObs,
          season_months: months, index, extra_indices: at.extra_indices, threshold, moderate_threshold: moderate ? Number(moderate) : null,
          resolution_m: resolution ? Number(resolution) : null, pair_mode: pairMode, min_pixels: minPixels, min_clear_fraction: minClear,
          max_grid_dimension: maxGrid, search_id: search && !stale && !isLC ? search.search_id : null, selected_ids: search && !stale && !isLC ? selected : null,
          association: assoc, detectors: isLC ? ["index"] : detectors, palette, analysis_type: analysis,
        },
      });
      setCurrentInvestigation(job.investigation_id);
      router.push(`/investigation/?id=${job.investigation_id}`);
    } catch (e) {
      setErr(e as ApiError);
      setSubmitting(false);
    }
  };

  const go = (n: number) => {
    setStep(n);
    if (n === 4 && roi && !isLC && (search === null || stale) && !searching) runSearch();
  };

  const canNext = [!!roi, !dateError, true, indexOk && !isCtx, true][step];

  const stepBody = [
    // 1. ROI
    <div key="roi">
      <p className="mb-3 max-w-3xl text-ink-2">Choose the place you want to study. GeoPulse analyses only the pixels inside this outline, so a tighter area gives faster and more focused results.</p>
      <RoiPicker meta={meta} value={roi} onChange={setRoi} advanced={advanced} />
    </div>,
    // 2. Time
    <div key="time" className="max-w-3xl space-y-4">
      <p className="text-ink-2">
        Pick the period to search. This is a <strong>search window</strong>: satellites pass every few days, but clouds hide many passes, so the actual image dates are shown after the catalogue search.
      </p>
      <div className="grid grid-cols-2 gap-4 sm:max-w-md">
        <Field label="Start date" term="period" htmlFor="start">
          <input id="start" type="date" className="input" value={start} max={end} onChange={(e) => setStart(e.target.value)} />
        </Field>
        <Field label="End date" htmlFor="end" error={dateError}>
          <input id="end" type="date" className="input" value={end} max={isoDaysAgo(0)} onChange={(e) => setEnd(e.target.value)} />
        </Field>
      </div>
      {!dateError && <div className="caption">{fmtInt(spanDays)} days ({fmt(spanDays / 365.25, 1)} years). Sentinel-2 images start in 2017, and Landsat images in 1982.</div>}
      <Field label="Compare the same season each year (optional)" term="season_months" help="Recommended for vegetation: choosing dry-season months (e.g. Nov–Feb in Pune) avoids mistaking monsoon greening for change.">
        <div className="flex flex-wrap gap-1">
          {MONTHS.map((m, i) => {
            const on = months.includes(i + 1);
            return (
              <button key={m} type="button" aria-pressed={on} onClick={() => setMonths(on ? months.filter((x) => x !== i + 1) : [...months, i + 1].sort((a, b) => a - b))}
                className={`rounded-[3px] border px-2 py-0.5 text-[12.5px] ${on ? "border-accent bg-accent text-on-accent" : "border-line-strong bg-paper text-ink-2 hover:border-accent"}`}>
                {m}
              </button>
            );
          })}
          {months.length > 0 && <button className="ml-2 text-[12.5px] text-accent" onClick={() => setMonths([])}>Clear</button>}
        </div>
      </Field>
    </div>,
    // 3. Sensor
    <div key="sensor" className="space-y-3">
      <p className="max-w-3xl text-ink-2">Choose which satellite archive to search. Only sources that are implemented and tested are listed.</p>
      <div className="grid grid-cols-1 gap-3 lg:grid-cols-3" role="radiogroup" aria-label="Data source">
        {meta.sensors.map((s) => (
          <button key={s.key} role="radio" aria-checked={sensor === s.key} onClick={() => setSensor(s.key)}
            className={`rounded-[4px] border p-3 text-left ${sensor === s.key ? "border-accent ring-1 ring-accent" : "border-line hover:border-line-strong"}`}>
            <div className="flex items-center justify-between">
              <span className="font-semibold">{s.short || s.display_name}</span>
              <span className="caption">{s.provider_label}</span>
            </div>
            <dl className="mt-2 space-y-0.5 text-[12.5px] text-ink-2">
              <div><dt className="inline text-muted">Sensor: </dt><dd className="inline">{s.sensor_type}</dd></div>
              <div><dt className="inline text-muted">Pixel size: </dt><dd className="inline">{s.native_resolution_m} m (SWIR {Math.max(...s.bands.map((b) => b.resolution_m))} m)</dd></div>
              <div><dt className="inline text-muted">Coverage: </dt><dd className="inline">{s.coverage}</dd></div>
              <div><dt className="inline text-muted">Bands used: </dt><dd className="inline">{s.bands.map((b) => b.role.toUpperCase()).join(", ")}</dd></div>
              <div><dt className="inline text-muted">Access: </dt><dd className="inline">{s.auth}</dd></div>
              <div><dt className="inline text-muted">Status: </dt><dd className="inline">{s.status_note}</dd></div>
            </dl>
          </button>
        ))}
      </div>
      <Explain title="Known limitations of this source">
        <ul className="list-disc space-y-1 pl-5">{sensorDef.notes.map((n) => <li key={n}>{n}</li>)}</ul>
      </Explain>
    </div>,
    // 4. Analysis type
    <div key="analysis" className="space-y-3">
      <p className="max-w-3xl text-ink-2">Choose what kind of change to look for. Each option says what it measures, which data it uses and what it cannot tell you. None of them identifies the cause of a change.</p>
      <div className="grid grid-cols-1 gap-3 md:grid-cols-2" role="radiogroup" aria-label="Analysis type">
        {meta.analysis_types.map((a) => {
          const kind = a.kind || "spectral";
          const ok = kind === "spectral" ? sensorDef.supported_indices.includes(a.index) : kind === "context" ? !!meta.context_available?.ohsome : true;
          const idx = meta.indices.find((i) => i.key === a.index)!;
          return (
            <button key={a.key} role="radio" aria-checked={analysis === a.key} onClick={() => { setAnalysis(a.key); setIndexOverride(""); }}
              className={`rounded-[4px] border p-3 text-left ${!ok ? "opacity-60" : ""} ${analysis === a.key ? "border-accent ring-1 ring-accent" : "border-line hover:border-line-strong"}`}>
              <div className="flex items-start justify-between gap-2">
                <span className="font-semibold">{a.label}</span>
                {!ok && <span className="caption whitespace-nowrap">{kind === "context" ? "not configured" : `not with ${sensorDef.short}`}</span>}
              </div>
              {kind === "spectral" && <div className="mt-0.5 font-mono text-[11.5px] text-ink-2">{idx.label}: {idx.formula}</div>}
              <p className="mt-1.5 text-[13px] text-ink-2">{a.measures}</p>
              <dl className="mt-1.5 space-y-0.5 text-[12.5px] text-ink-2">
                {a.sources && <div><dt className="inline text-muted">Data: </dt><dd className="inline">{a.sources}</dd></div>}
                {a.bands && <div><dt className="inline text-muted">Bands: </dt><dd className="inline">{a.bands}</dd></div>}
                {a.output && <div><dt className="inline text-muted">You get: </dt><dd className="inline">{a.output}</dd></div>}
              </dl>
              <p className="mt-1 text-[12.5px] text-muted">Does not: {a.not}</p>
            </button>
          );
        })}
      </div>
      {!indexOk && !isLC && !isCtx && <Note tone="warn">{indexDef.label} cannot be computed from {sensorDef.short}: it lacks the required bands.</Note>}
      {!isLC && !isCtx && <DetectorChoice value={detectors} onChange={setDetectors} />}
      {isLC && <Note>Land-cover transition uses annual maps, not the data source chosen in step 3. The years are taken from your start and end dates and clamped to the years the product covers.</Note>}
      {isCtx && (
        <Note tone="warn">
          OpenStreetMap context is a lookup rather than a full investigation. {meta.context_available?.ohsome
            ? <>Open <a href="/advanced/context/">Advanced › Context</a> to run it for this area.</>
            : <>It needs a free ohsome API key in the backend <code>.env</code> (OHSOME_API_KEY), which is not set. See DEPLOYMENT_GUIDE.md.</>}
        </Note>
      )}
    </div>,
    // 5. Review
    isLC ? <LandcoverReview key="review" roi={roi} start={start} end={end} /> : <ReviewStep key="review" {...{ roi, start, end, sensorDef, at, indexDef, threshold, search, searching, stale, runSearch, selected, setSelected, advanced, strategy, maxObs, months }} />,
  ];

  const advancedPanel = (
    <details open={advanced} className="panel mt-4 p-4">
      <summary className="text-[14px] font-semibold">Advanced settings <span className="caption font-normal">(defaults suit a first run; every value is explained)</span></summary>
      <div className="mt-4 grid grid-cols-1 gap-x-6 gap-y-4 md:grid-cols-2 xl:grid-cols-3">
        <Field label="Maximum scene cloud cover (%)" term="max_cloud" help="0–100. Default 30.">
          <input type="number" className="input num" min={0} max={100} step={5} value={maxCloud} onChange={(e) => setMaxCloud(+e.target.value)} />
        </Field>
        <Field label="Sampling strategy" term="strategy" help={meta.strategies.find((s) => s.key === strategy)?.help}>
          <select className="input" value={strategy} onChange={(e) => setStrategy(e.target.value)}>
            {meta.strategies.map((s) => <option key={s.key} value={s.key}>{s.label}</option>)}
          </select>
        </Field>
        <Field label="Maximum observations" term="max_observations" help="2–40. Default 8. Each image adds roughly 5–30 s of processing.">
          <input type="number" className="input num" min={2} max={40} value={maxObs} onChange={(e) => setMaxObs(+e.target.value)} />
        </Field>
        <Field label="Spectral index used for detection" term="index" help="Overrides the analysis type's index.">
          <select className="input" value={indexOverride} onChange={(e) => setIndexOverride(e.target.value)}>
            <option value="">{at.index.toUpperCase()} (from analysis type)</option>
            {meta.indices.filter((i) => sensorDef.supported_indices.includes(i.key)).map((i) => <option key={i.key} value={i.key}>{i.label}</option>)}
          </select>
        </Field>
        <Field label="Change threshold (|Δ index|)" term="threshold" help="0.05–0.5 typical. Default 0.20.">
          <input type="number" className="input num" min={0.01} max={2} step={0.01} value={threshold} onChange={(e) => setThreshold(+e.target.value)} />
        </Field>
        <Field label="Moderate level (optional)" term="moderate_threshold" help="Must be below the threshold, e.g. 0.10. Empty = off." error={moderate && Number(moderate) >= threshold ? "Must be smaller than the threshold." : null}>
          <input type="number" className="input num" min={0.01} max={2} step={0.01} value={moderate} placeholder="off" onChange={(e) => setModerate(e.target.value)} />
        </Field>
        <Field label="Comparison strategy" term="pair_mode" help={meta.pair_modes.find((p) => p.key === pairMode)?.help}>
          <select className="input" value={pairMode} onChange={(e) => setPairMode(e.target.value)}>
            {meta.pair_modes.map((p) => <option key={p.key} value={p.key}>{p.label}</option>)}
          </select>
        </Field>
        <Field label="Minimum clear fraction" term="clear_fraction" help="0–1. Default 0.30. Dates with fewer clear ROI pixels are skipped.">
          <input type="number" className="input num" min={0} max={1} step={0.05} value={minClear} onChange={(e) => setMinClear(+e.target.value)} />
        </Field>
        <Field label="Minimum patch size (pixels)" term="min_pixels" help="Default 6.">
          <input type="number" className="input num" min={1} max={10000} value={minPixels} onChange={(e) => setMinPixels(+e.target.value)} />
        </Field>
        <Field label="Analysis cell size (m)" term="analysis_cell" help={`Empty = native (${sensorDef.native_resolution_m} m). Larger = faster, less detail.`}>
          <input type="number" className="input num" min={5} max={1000} value={resolution} placeholder={String(sensorDef.native_resolution_m)} onChange={(e) => setResolution(e.target.value)} />
        </Field>
        <Field label="Maximum grid size (pixels per side)" help="Default 1000. Larger ROIs get coarser cells to stay within this.">
          <input type="number" className="input num" min={100} max={4000} step={100} value={maxGrid} onChange={(e) => setMaxGrid(+e.target.value)} />
        </Field>
        <Field label="Change colour scheme" help="Colour-blind-safe option available.">
          <select className="input" value={palette} onChange={(e) => setPalette(e.target.value)}>
            {Object.keys(meta.palettes).map((p) => <option key={p}>{p}</option>)}
          </select>
        </Field>
      </div>
      <div className="mt-5">
        <div className="label mb-2 flex items-center">How change patches are linked into events <Info term="association" /></div>
        <div className="mb-3 flex flex-wrap items-center gap-5 text-[13px]">
          <label className="flex items-center gap-2">Method <select className="input !w-auto" value={String(assoc.method)} onChange={(e) => setAssoc({ ...assoc, method: e.target.value })}><option value="distance">Distance limit per kind of change (recommended)</option><option value="geometry">Overlap, shape and area</option><option value="confidence">Learned link confidence</option><option value="rules">Fixed rules (version 0.6)</option></select></label>
          {(assoc.method === "distance" || assoc.method === "geometry") && <label className="flex items-center gap-2">One event is <select className="input !w-auto" value={String(assoc.place)} onChange={(e) => setAssoc({ ...assoc, place: e.target.value })}><option value="building">one building (5 m)</option><option value="site">one construction site (45 m)</option></select></label>}
          {assoc.method !== "rules" && <label className="flex items-center gap-2">When a patch joins two events <select className="input !w-auto" value={assoc.auto_merge == null ? "" : String(assoc.auto_merge)} onChange={(e) => setAssoc({ ...assoc, auto_merge: e.target.value === "" ? null : e.target.value === "true" })}><option value="">merge construction sites only (recommended)</option><option value="true">always merge them</option><option value="false">never merge them</option></select></label>}
        </div>
        <div className="grid grid-cols-2 gap-3 md:grid-cols-3 xl:grid-cols-6">
          {(assoc.method === "rules" ? ([["min_iou", "Min IoU", 0.01], ["min_overlap_of_smaller", "Min overlap of smaller", 0.05], ["adjacency_m", "Adjacency (m)", 5], ["max_gap_days", "Max gap (days)", 10], ["ambiguity_margin", "Ambiguity margin", 0.01], ["simplify_m", "Simplify (m)", 1]] as const)
            : assoc.method === "distance" ? ([["max_extent_m", "Largest event size (m)", 100], ["max_gap_days", "Max gap (days)", 10], ["ambiguity_margin", "Ambiguity margin", 0.01]] as const)
            : assoc.method === "geometry" ? ([["min_geometry_score", "Lowest agreement", 0.05], ["max_extent_m", "Largest event size (m)", 100], ["max_gap_days", "Max gap (days)", 10], ["ambiguity_margin", "Ambiguity margin", 0.01]] as const)
            : ([["min_link_confidence", "Lowest link confidence", 0.01], ["search_m", "Search distance (m)", 5], ["max_extent_m", "Largest event size (m)", 100], ["max_gap_days", "Max gap (days)", 10], ["ambiguity_margin", "Ambiguity margin", 0.01], ["merge_confidence", "Merge confidence", 0.01]] as const)).map(([k, l, s]) => (
            <Field key={k} label={l}>
              <input type="number" className="input num" step={s} placeholder={k === "max_gap_days" ? "automatic" : undefined} value={assoc[k] == null ? "" : Number(assoc[k])} onChange={(e) => setAssoc({ ...assoc, [k]: e.target.value === "" && k === "max_gap_days" ? null : +e.target.value })} />
            </Field>
          ))}
        </div>
      </div>
    </details>
  );

  return (
    <div>
      <PageHeader
        kicker={advanced ? "Advanced Workspace" : "Guided mode"}
        title={advanced ? "Configure analysis" : "New analysis"}
        description={advanced ? "All implemented analysis settings. Same backend pipeline as the guided workflow." : "Five short steps. Works anywhere on land. Advanced settings are optional."}
      />
      <ol className="mb-4 flex flex-wrap gap-1" aria-label="Steps">
        {STEPS.map((s, i) => (
          <li key={s}>
            <button disabled={!(i <= step || (i === step + 1 && canNext))} onClick={() => go(i)} aria-current={i === step ? "step" : undefined}
              className={`flex items-center gap-2 rounded-[4px] px-2.5 py-1.5 text-[13px] ${i === step ? "bg-paper font-semibold text-ink ring-1 ring-line-strong" : i < step ? "text-accent hover:bg-paper" : "text-muted disabled:cursor-default"}`}>
              <span className={`inline-flex h-5 w-5 items-center justify-center rounded-full text-[11px] ${i < step ? "bg-accent text-on-accent" : i === step ? "border border-accent text-accent" : "border border-line-strong"}`}>{i < step ? "✓" : i + 1}</span>
              {s}
            </button>
          </li>
        ))}
      </ol>
      <Section title={`Step ${step + 1} · ${STEPS[step]}`}>
        {stepBody[step]}
        <div className="mt-5 flex items-center justify-between border-t border-line pt-4">
          <Button variant="ghost" onClick={() => go(step - 1)} disabled={step === 0}>Back</Button>
          {step < 4 ? (
            <Button variant="primary" onClick={() => go(step + 1)} disabled={!canNext}>Continue</Button>
          ) : (
            <Button variant="primary" onClick={run} disabled={submitting || !roi || !!dateError || isCtx || (!isLC && (!indexOk || (search !== null && !stale && selected.length < 2)))}>
              {submitting ? "Starting…" : "Run analysis"}
            </Button>
          )}
        </div>
        {err && <div className="mt-3"><ErrorPanel error={err} /></div>}
      </Section>
      {(step >= 3 || advanced) && advancedPanel}
    </div>
  );
}

function LandcoverReview({ roi, start, end }: { roi: RoiValue | null; start: string; end: string }) {
  const ya = Math.min(Math.max(+start.slice(0, 4), 2017), 2025);
  let yb = Math.min(Math.max(+end.slice(0, 4), 2017), 2025);
  if (yb <= ya) yb = Math.min(ya + 1, 2025);
  return (
    <div className="max-w-3xl space-y-3 text-[13.5px]">
      <div className="grid grid-cols-1 gap-x-8 md:grid-cols-2">
        {[
          ["Area", roi ? `${roi.name} · ${fmt(roi.info.area_km2, 2)} km²` : "—"],
          ["Requested period", `${fmtDate(start)} – ${fmtDate(end)}`],
          ["Maps compared (expected)", `${ya} → ${yb}`],
          ["Source", "Impact Observatory / Esri 10 m annual land cover"],
        ].map(([k, v]) => (
          <div key={k} className="flex justify-between gap-3 border-b border-line py-1.5"><span className="text-ink-2">{k}</span><span className="text-right font-medium">{v}</span></div>
        ))}
      </div>
      <p className="caption">The backend checks the years the catalogue really offers (2017–2025) and uses the closest two different years inside your period. No satellite images are downloaded for this option; the two classified maps are read for your area only.</p>
    </div>
  );
}

function ReviewStep(p: {
  roi: RoiValue | null; start: string; end: string; sensorDef: Meta["sensors"][number]; at: Meta["analysis_types"][number]; indexDef: Meta["indices"][number];
  threshold: number; search: SearchResult | null; searching: boolean; stale: boolean; runSearch: () => void; selected: string[]; setSelected: (s: string[]) => void;
  advanced: boolean; strategy: string; maxObs: number; months: number[];
}) {
  const { search, selected } = p;
  const chosen = useMemo(() => (search ? search.observations.filter((o) => selected.includes(o.item_id)) : []), [search, selected]);
  const timeline = useMemo(() => {
    if (!search) return [];
    return [
      ...search.observations.map((o) => ({ date: o.date, status: selected.includes(o.item_id) ? "processed" : "not selected", cloud_cover_pct: o.cloud_cover_pct })),
      ...search.gaps_quarter.map((g) => {
        const [y, q] = g.split("-Q");
        return { date: `${y}-${String((+q - 1) * 3 + 2).padStart(2, "0")}-15`, status: "no observation in quarter", note: g };
      }),
    ];
  }, [search, selected]);
  return (
    <div className="space-y-4">
      <div className="grid grid-cols-1 gap-x-8 gap-y-1 text-[13.5px] md:grid-cols-2">
        {[
          ["Area", p.roi ? `${p.roi.name} · ${fmt(p.roi.info.area_km2, 2)} km²` : "—"],
          ["Search period", `${fmtDate(p.start)} – ${fmtDate(p.end)}`],
          ["Data source", `${p.sensorDef.short} (${p.sensorDef.native_resolution_m} m)`],
          ["Analysis", `${p.at.label} · ${p.indexDef.label}, threshold ${p.threshold}`],
          ["Sampling", `${p.strategy.replace(/_/g, " ")}, up to ${p.maxObs} images${p.months.length ? `, months ${p.months.join(", ")}` : ""}`],
        ].map(([k, v]) => (
          <div key={k} className="flex justify-between gap-3 border-b border-line py-1.5">
            <span className="text-ink-2">{k}</span>
            <span className="text-right font-medium">{v}</span>
          </div>
        ))}
      </div>

      <div>
        <div className="mb-2 flex items-center justify-between">
          <h3 className="text-[14px] font-semibold">Available satellite images</h3>
          <Button size="sm" onClick={p.runSearch} disabled={p.searching}>{p.searching ? "Searching…" : search ? "Search again" : "Search catalogue"}</Button>
        </div>
        {p.searching && <Loading label="Searching the satellite catalogue (usually 5–20 seconds)…" />}
        {p.stale && <Note tone="warn">Settings changed after the last search. Search again so the analysis uses matching images.</Note>}
        {search && !p.searching && (
          <div className="space-y-3">
            <p className="text-[13.5px]">
              The catalogue returned <strong className="num">{search.catalogue_count}</strong> items; after removing{" "}
              <span className="num">{search.removed.length}</span> duplicates, <strong className="num">{search.unique_count}</strong> unique acquisitions remain.
              GeoPulse selected <strong className="num">{selected.length}</strong> for analysis
              {chosen.length > 0 && <> from {fmtDate(chosen[0].date)} to {fmtDate(chosen[chosen.length - 1].date)}</>}.
              {search.gaps_quarter.length > 0 && <> {search.gaps_quarter.length} quarter(s) had no image.</>}
              {search.truncated && <> The catalogue list was truncated at the search limit.</>}
            </p>
            <ObservationStrip rows={timeline} start={p.start} end={p.end} />
            <table className="data">
              <thead>
                <tr>
                  {p.advanced && <th>Use</th>}
                  <th>Acquisition date</th>
                  <th>Satellite</th>
                  <th className="text-right">Scene cloud %</th>
                  <th className="text-right">ROI coverage %</th>
                  <th>Tile</th>
                </tr>
              </thead>
              <tbody>
                {(p.advanced ? search.observations : chosen).map((o) => (
                  <tr key={o.item_id}>
                    {p.advanced && (
                      <td>
                        <input type="checkbox" aria-label={`Use image ${o.date}`} checked={selected.includes(o.item_id)}
                          onChange={(e) => p.setSelected(e.target.checked ? [...selected, o.item_id] : selected.filter((x) => x !== o.item_id))} />
                      </td>
                    )}
                    <td>{fmtDate(o.date)}</td>
                    <td>{o.platform}</td>
                    <td className="num text-right">{fmt(o.cloud_cover_pct, 1)}</td>
                    <td className="num text-right">{fmt(o.roi_coverage_pct, 0)}</td>
                    <td className="caption">{o.tile_id || "—"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
            {selected.length < 2 && <Note tone="warn">At least two images are needed. Widen the period or raise the cloud limit.</Note>}
            <p className="caption">{search.note} {p.advanced ? "Tick or untick images to override the automatic selection." : "Switch to Advanced Workspace to choose images manually."}</p>
          </div>
        )}
        {!search && !p.searching && <p className="caption">Search the catalogue to see the actual image dates before running. You can also run directly; the backend will search with the same settings.</p>}
      </div>
      <Explain title="What happens when I press Run?">
        <ol className="list-decimal space-y-1 pl-5">
          <li>Each selected image is read for your area only (cloud-optimised range reads), cloud and shadow pixels are masked, and reflectance is scaled correctly.</li>
          <li>The spectral indices are computed for every image on one common grid.</li>
          <li>Consecutive images are compared pixel by pixel; pixels that changed by more than the threshold become polygons (detections).</li>
          <li>Detections are linked to existing Change Events in the same place, or start new events. Every decision is stored.</li>
          <li>Maps, statistics and downloadable reports are prepared. A typical 5-image Sentinel-2 run over Akurdi takes about one to two minutes.</li>
        </ol>
      </Explain>
    </div>
  );
}
