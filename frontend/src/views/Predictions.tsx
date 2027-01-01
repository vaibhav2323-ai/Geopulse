"use client";
import Link from "@/components/Link";
import { useRouter, useSearchParams } from "next/navigation";
import { useState } from "react";
import AreaChooser, { Area } from "@/components/AreaChooser";
import ForecastChart from "@/components/ForecastChart";
import JobProgress, { BgJob, isActive } from "@/components/JobProgress";
import Map from "@/components/Map";
import StaticMap from "@/components/StaticMap";
import { Bar, Button, Empty, ErrorPanel, LinkButton, Loading, Note, PageHeader, Section, Segmented, Status } from "@/components/ui";
import { api, ApiError, apiUrl } from "@/lib/api";
import { useCanEdit } from "@/lib/auth";
import { waiting } from "@/lib/explore";
import { fmt, fmtDateTime, fmtInt, fmtSigned } from "@/lib/format";
import { useApi, usePoll } from "@/lib/hooks";
import type { Bbox, Geometry, Layer } from "@/lib/types";

type Horizon = { years_ahead: number; year: number; built_ha: number; low_ha: number; high_ha: number; change_ha: number; tested_horizon: boolean; sectors: { sector: string; new_ha: number }[]; layers: { likelihood: Layer; new_built: Layer; likelihood_top: number } };
type Cover = { classes: { cover: string; trend: boolean; basis: string; history: { year: number; ha: number }[]; horizons: { year: number; ha: number; low_ha: number; high_ha: number; tested_horizon: boolean }[] }[]; turned: { from: string; to: string; ha: number }[]; turned_from: number; turned_to: number };
type Result = { cover?: Cover; status: string; reason: string | null; roi: { name: string; geometry: Geometry; area_km2: number; bbox: Bbox }; history: { year: number; built_ha: number; built_pct: number }[]; horizons: Horizon[]; layers: { built_now: Layer }; source: string; limits: string[]; exports: { key: string; file: string; bytes: number }[] };
type Outlook = { reason?: string; area_km2?: number; from_year?: number; from_ha?: number; to_year?: number; to_ha?: number; low_ha?: number; high_ha?: number; tested?: boolean };
type Prediction = BgJob & { layer_base_url: string; export_base_url: string; result: Result | null };

export default function Predictions() {
  const id = useSearchParams().get("id");
  return id ? <View id={id} /> : <Start />;
}

function Start() {
  const router = useRouter();
  const canEdit = useCanEdit();
  const list = usePoll<(BgJob & { outlook: Outlook | null })[]>("/api/predictions", (d) => !!d?.some((j) => isActive(j.status)), 4000);
  const [adding, setAdding] = useState(false);
  const [handed] = useState(waiting);      // an area chosen on the map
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
      <PageHeader title="Forecasts" description="How much of an area may be built up in the coming years, and where building is most likely. The model continues what yearly land-cover maps have shown since 2017. It is a calculation, not an observation." actions={canEdit && !adding && !!list.data?.length ? <Button variant="primary" onClick={() => setAdding(true)}>New forecast</Button> : undefined} />
      {canEdit && (adding || handed || list.data?.length === 0) && <Section title="New forecast">
        <div className="space-y-4">
          <AreaChooser value={area} onChange={setArea} maxKm2={5000} />
          <fieldset><legend className="label mb-1.5">Years ahead</legend><div className="flex flex-wrap gap-3 text-[13.5px]">
            {[1, 2, 3, 5, 10].map((y) => <label key={y} className="inline-flex items-center gap-1.5"><input type="checkbox" checked={years.includes(y)} disabled={years.length === 1 && years.includes(y)} onChange={() => setYears(years.includes(y) ? years.filter((v) => v !== y) : [...years, y].sort((a, b) => a - b))} />{y}</label>)}
          </div><p className="caption mt-1">The method was checked against past years for up to 3 years ahead. Longer horizons are less certain and marked as untested.</p></fieldset>
          <Button variant="primary" disabled={busy || !area || area.info.area_km2 > 5000} onClick={start}>{busy ? "Starting…" : "Calculate the forecast"}</Button>
          <ErrorPanel error={err} compact />
        </div>
      </Section>}
      <ErrorPanel error={list.error} onRetry={list.reload} compact />
      {!list.data && !list.error && <Loading />}
      {!!list.data?.length && <ul className="panel divide-y divide-line">{list.data.map((j) => <Row key={j.job_id} j={j} />)}</ul>}
    </div>
  );
}

function Row({ j }: { j: BgJob & { outlook: Outlook | null } }) {
  const o = j.outlook, more = o?.to_ha !== undefined ? o.to_ha - o.from_ha! : null;
  return (
    <li className="grid gap-x-6 gap-y-1 px-4 py-3 md:grid-cols-[minmax(0,1fr)_minmax(0,1.6fr)]">
      <div><h2 className="text-[14.5px] font-semibold"><Link href={`/predictions/?id=${j.job_id}`} className="text-ink no-underline hover:text-accent">{j.name}</Link></h2><p className="caption">{o?.area_km2 != null && `${fmt(o.area_km2, 0)} km², `}made {fmtDateTime(j.created_at)}</p></div>
      <div className="text-[13.5px]">{more !== null && o ? <><p>Built-up land may {more >= 0 ? "grow" : "shrink"} from <strong className="num font-semibold">{fmtInt(o.from_ha)} ha</strong> ({o.from_year}) to about <strong className="num font-semibold">{fmtInt(o.to_ha)} ha</strong> by {o.to_year}.</p><p className="caption">80 % range {fmtInt(o.low_ha)} to {fmtInt(o.high_ha)} ha{o.tested ? "" : ". This far ahead the method is untested"}</p></>
        : isActive(j.status) ? <div className="space-y-1.5"><p className="flex justify-between gap-3"><span>{j.message}</span><span className="num">{Math.round(j.progress * 100)} %</span></p><Bar share={j.progress} /></div>
          : o?.reason ? <p className="text-ink-2">No forecast is possible here: {o.reason}.</p> : <p><Status value={j.status} /> <span className="text-ink-2">{j.error?.message}</span></p>}</div>
    </li>
  );
}

function View({ id }: { id: string }) {
  const { data: p, error, reload } = useApi<Prediction>(`/api/predictions/${id}`);
  const [i, setI] = useState(0);
  const [moving, setMoving] = useState(false);
  const [kind, setKind] = useState<"likelihood" | "new_built">("likelihood");
  if (error) return <ErrorPanel error={error} onRetry={reload} />;
  if (!p) return <Loading />;
  const r = p.result;
  const head = <PageHeader kicker="Forecast, not an observation" title={p.name || "Forecast"} description={r ? `${fmt(r.roi.area_km2, 1)} km² · made ${fmtDateTime(p.created_at)}` : undefined} actions={<LinkButton href="/predictions/" size="sm">All forecasts</LinkButton>} />;
  if (!r) return <div>{head}{p.status === "cancelled" ? <Empty title="This forecast was cancelled" /> : <Section><JobProgress id={id} onDone={reload} /></Section>}{!isActive(p.status) && p.status !== "cancelled" && <JobProgress id={id} onDone={() => undefined} />}</div>;
  if (r.status !== "ok" || !r.horizons.length) return <div>{head}<Note tone="warn">No forecast is possible here: {r.reason}.</Note></div>;
  const h = r.horizons[Math.min(i, r.horizons.length - 1)];
  const last = r.history[r.history.length - 1];
  const layer = h.layers[kind];
  const end = r.horizons[r.horizons.length - 1];
  const back = r.history.length >= 4 ? r.history[r.history.length - 4] : null, pace = back ? (last.built_ha - back.built_ha) / (last.year - back.year) : null;
  return (
    <div className="space-y-4">
      {head}
      <section className="panel p-4">
        <p className="max-w-3xl text-[16px] leading-relaxed">Built-up land may {end.change_ha >= 0 ? "grow" : "shrink"} from <strong className="num font-semibold">{fmtInt(last.built_ha)} ha</strong> in {last.year} to about <strong className="num font-semibold">{fmtInt(end.built_ha)} ha</strong> by {end.year}{end.sectors[0]?.new_ha > 0 && <>, most of it in the {end.sectors[0].sector.toLowerCase()}</>}.</p>
        <p className="mt-1 max-w-3xl text-[13.5px] text-ink-2">In 8 of 10 cases the true value should lie between {fmtInt(end.low_ha)} and {fmtInt(end.high_ha)} ha. {end.tested_horizon ? "The method was checked on past years this far ahead." : `More than three years ahead is untested, so read ${end.year} as a direction only.`}</p>
      </section>
      <Section title="Built-up land over time" description={`Observed until ${last.year} on yearly land-cover maps. After that, the model.`}>
        <ForecastChart name="Built-up land" unit="ha" digits={last.built_ha < 100 ? 1 : 0} history={r.history.map((y) => ({ x: String(y.year), value: y.built_ha }))} forecast={r.horizons.map((y) => ({ x: String(y.year), value: y.built_ha, low: y.low_ha, high: y.high_ha }))} />
        <div className="overflow-x-auto"><table className="data mt-3"><thead><tr><th>Year</th><th className="!text-right">Forecast (ha)</th><th className="!text-right">80 % range (ha)</th><th className="!text-right">Change from {last.year} (ha)</th>{pace !== null && <th className="!text-right">Same pace as before (ha)</th>}<th>Checked on past years</th></tr></thead><tbody>
          {r.horizons.map((y) => <tr key={y.year}><td>{y.year}</td><td className="num text-right font-medium">{fmt(y.built_ha, 1)}</td><td className="num text-right">{fmt(y.low_ha, 1)} to {fmt(y.high_ha, 1)}</td><td className="num text-right">{fmtSigned(y.change_ha, 1)}</td>{pace !== null && <td className="num text-right text-ink-2">{fmt(last.built_ha + pace * (y.year - last.year), 1)}</td>}<td>{y.tested_horizon ? "yes" : "no, untested"}</td></tr>)}
        </tbody></table></div>
        {pace !== null && <p className="caption mt-2">For comparison, “same pace as before” adds the average change of {back!.year} to {last.year}, {fmtSigned(pace, 1)} ha a year, without any model. Where both agree, the forecast says little more than that the past goes on.</p>}
      </Section>
      <Section title={`Where growth is most likely by ${h.year}`} actions={<Segmented label="Year" value={String(i)} onChange={(v) => setI(+v)} options={r.horizons.map((y, k) => ({ key: String(k), label: String(y.year) }))} />}>
        <div className="grid gap-4 xl:grid-cols-[1.7fr_1fr]">
          {moving ? <Map height={480} bbox={r.roi.bbox} roi={r.roi.geometry} overlays={[{ id: "built", url: apiUrl(p.layer_base_url + r.layers.built_now.file), coordinates: r.layers.built_now.coordinates, opacity: 0.55 }, { id: "pred", url: apiUrl(p.layer_base_url + layer.file), coordinates: layer.coordinates, opacity: 0.9 }]} ariaLabel="Forecast map" />
            : <div className="relative"><StaticMap className="h-[480px] rounded-[4px] border border-line" pad={10} bbox={r.roi.bbox} shapes={[{ geometry: r.roi.geometry }]} images={[{ url: apiUrl(p.layer_base_url + r.layers.built_now.file), coordinates: r.layers.built_now.coordinates, opacity: 0.55 }, { url: apiUrl(p.layer_base_url + layer.file), coordinates: layer.coordinates, opacity: 0.9 }]} label={`Forecast map for ${h.year}`} /><Button size="sm" className="absolute right-2 top-2" onClick={() => setMoving(true)}>Move and zoom</Button></div>}
          <div className="space-y-4">
            <Segmented label="Map layer" value={kind} onChange={setKind} options={[{ key: "likelihood", label: "Likelihood" }, { key: "new_built", label: "Most likely new land" }]} />
            {kind === "likelihood" ? <div className="flex items-center gap-2 text-[12px] text-ink-2"><span>less likely</span><span className="h-2.5 w-36 rounded-[2px] border border-line" style={{ background: "linear-gradient(90deg,rgba(255,255,204,0),rgba(255,237,160,.5),rgb(253,141,60),rgb(177,0,38))" }} /><span>more likely</span></div>
              : <p className="caption">The cells with the highest likelihood that add up to the forecast amount.</p>}
            <p className="caption"><span className="mr-1.5 inline-block h-3 w-3 rounded-[2px] align-[-2px]" style={{ background: "rgba(70,70,80,.6)" }} />built-up in {last.year}</p>
            <table className="data"><thead><tr><th>Part of the area</th><th className="!text-right">New by {h.year} (ha)</th></tr></thead><tbody>{h.sectors.slice(0, 5).map((s) => <tr key={s.sector}><td>{s.sector}</td><td className="num text-right">{fmt(s.new_ha, 1)}</td></tr>)}</tbody></table>
            <p className="caption">Likely places are a pattern, not plans. Check the local development plan before you rely on one of them.</p>
          </div>
        </div>
      </Section>
      {r.cover && <CoverOutlook c={r.cover} />}
      <Section title="How far you can trust this"><ul className="list-disc space-y-1 pl-5 text-[13.5px] text-ink-2">{r.limits.map((l) => <li key={l}>{l}</li>)}</ul><p className="caption mt-2">Source: {r.source}</p></Section>
      <Section title="Downloads"><ul className="space-y-1 text-[13.5px]">{r.exports.map((e) => <li key={e.key}><a href={apiUrl(p.export_base_url + e.file)} download>{e.file}</a> <span className="caption">{fmt(e.bytes / 1024, 0)} KB</span></li>)}</ul></Section>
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
          <p className={`mt-2 text-[13px] ${x.trend ? "text-ink-2" : "text-warn"}`}>{x.basis}{x.horizons.some((y) => !y.tested_horizon) && " More than three years ahead is untested."}</p>
        </div>
        <div>
          <p className="mb-1 text-[13px] font-semibold">What became what, {c.turned_from} to {c.turned_to} (observed)</p>
          <table className="data"><thead><tr><th>Before</th><th>After</th><th className="text-right">Area (ha)</th></tr></thead><tbody>{c.turned.map((t) => <tr key={t.from + t.to}><td>{cap(t.from)}</td><td>{cap(t.to)}</td><td className="num text-right">{fmt(t.ha, 1)}</td></tr>)}</tbody></table>
          <p className="caption mt-2">Part of this is noise between the yearly maps, above all between grass, crops and trees.</p>
        </div>
      </div>
    </Section>
  );
}
