"use client";
import { useRouter, useSearchParams } from "next/navigation";
import { useState } from "react";
import AreaChooser, { Area } from "@/components/AreaChooser";
import ForecastChart from "@/components/ForecastChart";
import JobProgress, { BgJob, isActive } from "@/components/JobProgress";
import Map from "@/components/Map";
import { Button, Empty, ErrorPanel, LinkButton, Loading, Note, PageHeader, Section, Segmented, Status } from "@/components/ui";
import { api, ApiError, apiUrl } from "@/lib/api";
import { useCanEdit } from "@/lib/auth";
import { fmt, fmtDateTime, fmtSigned } from "@/lib/format";
import { useApi } from "@/lib/hooks";
import type { Bbox, Geometry, Layer } from "@/lib/types";

type Horizon = { years_ahead: number; year: number; built_ha: number; low_ha: number; high_ha: number; change_ha: number; tested_horizon: boolean; sectors: { sector: string; new_ha: number }[]; layers: { likelihood: Layer; new_built: Layer; likelihood_top: number } };
type Cover = { classes: { cover: string; trend: boolean; basis: string; history: { year: number; ha: number }[]; horizons: { year: number; ha: number; low_ha: number; high_ha: number; tested_horizon: boolean }[] }[]; turned: { from: string; to: string; ha: number }[]; turned_from: number; turned_to: number };
type Result = { cover?: Cover; status: string; reason: string | null; roi: { name: string; geometry: Geometry; area_km2: number; bbox: Bbox }; history: { year: number; built_ha: number; built_pct: number }[]; horizons: Horizon[]; layers: { built_now: Layer }; source: string; limits: string[]; exports: { key: string; file: string; bytes: number }[] };
type Prediction = BgJob & { layer_base_url: string; export_base_url: string; result: Result | null };

export default function Predictions() {
  const id = useSearchParams().get("id");
  return id ? <View id={id} /> : <Start />;
}

function Start() {
  const router = useRouter();
  const canEdit = useCanEdit();
  const list = useApi<BgJob[]>("/api/predictions");
  const [area, setArea] = useState<Area | null>(null);
  const [years, setYears] = useState<number[]>([1, 3, 5]);
  const [err, setErr] = useState<ApiError | null>(null);
  const [busy, setBusy] = useState(false);
  const start = async () => {
    if (!area) return;
    setBusy(true); setErr(null);
    try {
      const j = await api<BgJob>("/api/predictions", { method: "POST", json: { name: area.name, geometry: area.geometry, horizons: years } });
      router.push(`/predictions/?id=${j.job_id}`);
    } catch (e) { setErr(e as ApiError); setBusy(false); }
  };
  return (
    <div className="space-y-4">
      <PageHeader title="Forecasts" description="How much built-up land, trees, crops, water and bare ground an area may have in the coming years, and where building is most likely. GeoPulse learns from yearly land-cover maps since 2017." />
      {canEdit && <Section title="New forecast">
        <div className="space-y-4">
          <AreaChooser value={area} onChange={setArea} maxKm2={5000} scanned />
          <fieldset><legend className="label mb-1.5">Years ahead</legend><div className="flex flex-wrap gap-3 text-[14.5px]">
            {[1, 2, 3, 5, 10].map((y) => <label key={y} className="inline-flex items-center gap-1.5"><input type="checkbox" checked={years.includes(y)} disabled={years.length === 1 && years.includes(y)} onChange={() => setYears(years.includes(y) ? years.filter((v) => v !== y) : [...years, y].sort((a, b) => a - b))} />{y}</label>)}
          </div><p className="caption mt-1">The method was checked against past years for up to 3 years ahead. Longer horizons are less certain and marked as untested.</p></fieldset>
          <div className="flex flex-wrap items-center gap-3"><Button variant="primary" disabled={busy || !area || area.info.area_km2 > 5000} onClick={start}>{busy ? "Starting…" : "Predict"}</Button>{!area && <span className="caption" role="status">Choose an area first.</span>}</div>
          <ErrorPanel error={err} compact />
        </div>
      </Section>}
      <Section title="Earlier forecasts">
        <ErrorPanel error={list.error} compact />
        {list.data?.length === 0 && <p className="caption">No prediction yet.</p>}
        {!!list.data?.length && <table className="data"><thead><tr><th>Area</th><th>Status</th><th>Started</th></tr></thead><tbody>{list.data.map((j) => <tr key={j.job_id}><td><a href={`/predictions/?id=${j.job_id}`}>{j.name}</a></td><td><Status value={j.status} /></td><td>{fmtDateTime(j.created_at)}</td></tr>)}</tbody></table>}
      </Section>
    </div>
  );
}

function View({ id }: { id: string }) {
  const { data: p, error, reload } = useApi<Prediction>(`/api/predictions/${id}`);
  const [i, setI] = useState(0);
  const [kind, setKind] = useState<"likelihood" | "new_built">("likelihood");
  if (error) return <ErrorPanel error={error} onRetry={reload} />;
  if (!p) return <Loading />;
  const r = p.result;
  const head = <PageHeader kicker="Prediction, not an observation" title={p.name || "Prediction"} description={r ? `${fmt(r.roi.area_km2, 1)} km² · made ${fmtDateTime(p.created_at)}` : undefined} actions={<LinkButton href="/predictions/" size="sm">All predictions</LinkButton>} />;
  if (!r) return <div>{head}{p.status === "cancelled" ? <Empty title="This prediction was cancelled" /> : <Section><JobProgress id={id} onDone={reload} /></Section>}{!isActive(p.status) && p.status !== "cancelled" && <JobProgress id={id} onDone={() => undefined} />}</div>;
  if (r.status !== "ok" || !r.horizons.length) return <div>{head}<Note tone="warn">No prediction is possible here: {r.reason}.</Note></div>;
  const h = r.horizons[Math.min(i, r.horizons.length - 1)];
  const last = r.history[r.history.length - 1];
  const layer = h.layers[kind];
  return (
    <div className="space-y-4">
      {head}
      <Section title="Built-up land over time" description={`Observed until ${last.year} on yearly land-cover maps, then the model forecast.`}>
        <ForecastChart name="Built-up land" unit="ha" digits={last.built_ha < 100 ? 1 : 0} history={r.history.map((y) => ({ x: String(y.year), value: y.built_ha }))} forecast={r.horizons.map((y) => ({ x: String(y.year), value: y.built_ha, low: y.low_ha, high: y.high_ha }))} />
        <table className="data mt-3"><thead><tr><th>Year</th><th className="text-right">Predicted (ha)</th><th className="text-right">80 % range (ha)</th><th className="text-right">Change from {last.year} (ha)</th><th>Checked on past years</th></tr></thead><tbody>
          {r.horizons.map((y) => <tr key={y.year}><td>{y.year}</td><td className="num text-right">{fmt(y.built_ha, 1)}</td><td className="num text-right">{fmt(y.low_ha, 1)} to {fmt(y.high_ha, 1)}</td><td className="num text-right">{fmtSigned(y.change_ha, 1)}</td><td>{y.tested_horizon ? "yes" : "no, this far ahead is untested"}</td></tr>)}
        </tbody></table>
      </Section>
      <Section title={`Where growth is most likely by ${h.year}`} actions={<Segmented label="Year" value={String(i)} onChange={(v) => setI(+v)} options={r.horizons.map((y, k) => ({ key: String(k), label: String(y.year) }))} />}>
        <div className="grid gap-4 xl:grid-cols-[1.7fr_1fr]">
          <Map height={500} bbox={r.roi.bbox} roi={r.roi.geometry} overlays={[{ id: "built", url: apiUrl(p.layer_base_url + r.layers.built_now.file), coordinates: r.layers.built_now.coordinates, opacity: 0.55 }, { id: "pred", url: apiUrl(p.layer_base_url + layer.file), coordinates: layer.coordinates, opacity: 0.9 }]} ariaLabel="Prediction map" />
          <div className="space-y-4">
            <Segmented label="Map layer" value={kind} onChange={setKind} options={[{ key: "likelihood", label: "Likelihood" }, { key: "new_built", label: "Most likely new land" }]} />
            {kind === "likelihood" ? <div className="flex items-center gap-2 text-[13px] text-muted"><span>less likely</span><span className="h-2.5 w-36 rounded-[2px] border border-line" style={{ background: "linear-gradient(90deg,rgba(255,255,204,0),rgba(255,237,160,.5),rgb(253,141,60),rgb(177,0,38))" }} /><span>more likely</span></div>
              : <p className="caption">The cells with the highest likelihood that add up to the predicted amount.</p>}
            <p className="caption"><span className="mr-1.5 inline-block h-3 w-3 rounded-[2px] align-[-2px]" style={{ background: "rgba(70,70,80,.6)" }} />built-up in {last.year}</p>
            <table className="data"><thead><tr><th>Part of the area</th><th className="text-right">Predicted new (ha)</th></tr></thead><tbody>{h.sectors.slice(0, 5).map((s) => <tr key={s.sector}><td>{s.sector}</td><td className="num text-right">{fmt(s.new_ha, 1)}</td></tr>)}</tbody></table>
          </div>
        </div>
      </Section>
      {r.cover && <CoverOutlook c={r.cover} />}
      <Section title="Assumptions and limits"><ul className="list-disc space-y-1 pl-5 text-[14.5px] text-ink-2">{r.limits.map((l) => <li key={l}>{l}</li>)}</ul><p className="caption mt-2">Source: {r.source}</p></Section>
      <Section title="Downloads"><ul className="space-y-1 text-[14.5px]">{r.exports.map((e) => <li key={e.key}><a href={apiUrl(p.export_base_url + e.file)} download>{e.file}</a> <span className="caption">{fmt(e.bytes / 1024, 0)} KB</span></li>)}</ul></Section>
    </div>
  );
}

const cap = (s: string) => s[0].toUpperCase() + s.slice(1);

/** Amounts of the other land-cover classes. Classes without a tested trend say so instead of showing an invented one. */
function CoverOutlook({ c }: { c: Cover }) {
  const [k, setK] = useState(0);
  const x = c.classes[Math.min(k, c.classes.length - 1)];
  if (!x) return null;
  const big = x.history[x.history.length - 1].ha >= 100;
  return (
    <Section title="Plants, water and other land" description="From the same yearly land-cover maps. Built-up land is above.">
      <div className="grid gap-6 xl:grid-cols-[1.7fr_1fr]">
        <div>
          <div className="mb-3 overflow-x-auto"><Segmented label="Land cover" value={String(k)} onChange={(v) => setK(+v)} options={c.classes.map((y, i) => ({ key: String(i), label: cap(y.cover) }))} /></div>
          <ForecastChart name={cap(x.cover)} unit="ha" digits={big ? 0 : 1} history={x.history.map((y) => ({ x: String(y.year), value: y.ha }))} forecast={x.horizons.map((y) => ({ x: String(y.year), value: y.ha, low: y.low_ha, high: y.high_ha }))} />
          <p className={`mt-2 text-[14px] ${x.trend ? "text-ink-2" : "text-warn"}`}>{x.basis}{x.horizons.some((y) => !y.tested_horizon) && " More than three years ahead is untested."}</p>
        </div>
        <div>
          <p className="mb-1 text-[14px] font-semibold">What became what, {c.turned_from} to {c.turned_to} (observed)</p>
          <table className="data"><thead><tr><th>Before</th><th>After</th><th className="text-right">Area (ha)</th></tr></thead><tbody>{c.turned.map((t) => <tr key={t.from + t.to}><td>{cap(t.from)}</td><td>{cap(t.to)}</td><td className="num text-right">{fmt(t.ha, 1)}</td></tr>)}</tbody></table>
          <p className="caption mt-2">Part of this is noise between the yearly maps, above all between grass, crops and trees.</p>
        </div>
      </div>
    </Section>
  );
}
