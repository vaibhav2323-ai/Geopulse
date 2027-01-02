"use client";
import Link from "@/components/Link";
import { useEffect, useMemo, useState } from "react";
import { ChevronDown } from "lucide-react";
import { LookFirst } from "@/components/Insight";
import StaticMap, { boxOf, Shape } from "@/components/StaticMap";
import { partsText, Running } from "@/components/Topbar";
import Trends, { Evidence, Pulse } from "@/components/Trends";
import { ErrorPanel, Info, LinkButton, Loading, PageHeader, Status } from "@/components/ui";
import { api } from "@/lib/api";
import { useCanEdit } from "@/lib/auth";
import { AreaOverview, FAMILIES, Family, familyColor, FoundEvent, openOnMap, SitesFound, YearCount } from "@/lib/explore";
import { fmtDate, fmtDateTime, fmtInt, humanize } from "@/lib/format";
import { useApi, usePoll } from "@/lib/hooks";
import type { Bbox, Geometry } from "@/lib/types";
import { useRouter } from "next/navigation";

type Job = { job_id: string; kind: string; status: string; progress: number; message: string | null; name: string | null; created_at: string; finished_at: string | null };
type Data = {
  totals: { events: number; area_ha: number; first: string | null; last: string | null; waiting_for_review: number; confirmed: number; repeated: number; seen_more_than_once: number; largest_ha: number; likely_construction: number; possible_construction: number; new_in_last_year: number; year_from: string | null; areas: number };
  categories: { category: string; family: Family; name: string; events: number; area_ha: number }[]; years: YearCount[]; spots: { n: number; family: Family; lon: number; lat: number }[];
  regions: { name: string; events: number; area_ha: number; last_observed: string | null; analysed_at: string | null; bbox: Bbox }[]; areas: { name: string; events: number; bbox: Bbox }[]; recent: FoundEvent[]; important: FoundEvent[];
  monitoring: { areas: number; active: number; failing: number; next_check_at: string | null; last_check_at: string | null; alerts: { id: number; created_at: string; title: string; body: string | null; link: string | null }[] };
  analyses: { finished: number; open: number; failed: number; latest: Job[] }; predictions: { finished: number; latest: Job[] };
  reports: { total: number; latest: { report_id: string; kind: string; title: string; status: string; created_at: string }[] }; note: string;
};
type Kind = Exclude<Family, "other">;
type Said = AreaOverview & { checked: AreaOverview["checked"] & { years?: number[] } };
const ALL = "*";
const working = (d: Data | null) => !!d && d.analyses.open > 0;
const boxShape = ([w, s, e, n]: Bbox): Geometry => ({ type: "Polygon", coordinates: [[[w, s], [e, s], [e, n], [w, n], [w, s]]] });

/** One study area on its satellite picture, what was found in it, how sure that is and where it comes from. Every number leads to the changes behind it. */
export default function Overview() {
  const canEdit = useCanEdit();
  const [chosen, setChosen] = useState<string | null>(null);
  const [kinds, setKinds] = useState<Kind[]>([]);
  const [year, setYear] = useState<number | null>(null);
  const all = usePoll<Data>("/api/overview", working, 8000);
  // Without a choice the area with the most changes is shown: two towns far apart make no picture together.
  const first = useMemo(() => [...(all.data?.areas || [])].sort((a, b) => b.events - a.events)[0]?.name || "", [all.data?.areas]);
  const region = chosen === ALL ? "" : chosen && all.data?.areas.some((a) => a.name === chosen) ? chosen : first;
  const qs = new URLSearchParams([...(region ? [["region", region]] : []), ...kinds.map((k) => ["family", k]), ...(year ? [["start", `${year}-01-01`], ["end", `${year}-12-31`]] : [])]).toString();
  const some = usePoll<Data>(all.data && qs ? `/api/overview?${qs}` : null, working, 8000);
  const data = qs ? some.data : all.data, error = all.error || some.error, loading = all.loading || some.loading;
  const reload = () => { all.reload(); some.reload(); };
  const run = useApi<{ running: Running[] }>(data?.analyses.open ? "/api/activity" : null);

  if (error && !data) return <div className="p-6"><PageHeader title="Overview" /><ErrorPanel error={error} onRetry={reload} /></div>;
  if (!all.data || !data) return <div className="on-image flex min-h-[560px] items-end bg-wash p-8"><div><h1 className="sr-only">Overview</h1><Loading label="Counting the stored changes…" /></div></div>;
  if (!data.areas.length && !data.analyses.latest.length && !data.monitoring.areas) return <First canEdit={canEdit} />;

  const t = data.totals;
  const narrow = { ...(region && { region }), ...(year && { start: `${year}-01-01`, end: `${year}-12-31` }) };
  const register = (extra: Record<string, string> = {}) => `/events/?${new URLSearchParams({ ...narrow, ...(kinds.length && { family: kinds.join(",") }), ...extra })}`;
  const only = (category: string, extra: Record<string, string> = {}) => `/events/?${new URLSearchParams({ ...narrow, category, ...extra })}`;
  const n = (...c: string[]) => data.categories.filter((x) => c.includes(x.category)).reduce((s, x) => s + x.events, 0);
  const pick = (y: number) => setYear(year === y ? null : y);
  const here = data.areas.find((a) => a.name === region);
  return (
    <div>
      <Hero key={region} data={data} whole={all.data} region={region} bbox={here?.bbox || null} kinds={kinds} year={year} loading={loading} canEdit={canEdit}
        onRegion={(r) => { setChosen(r); setYear(null); }} onKind={(k) => setKinds((v) => (v.includes(k) ? v.filter((x) => x !== k) : [...v, k]))} onYear={pick} onClear={() => { setKinds([]); setYear(null); }} />

      <div className="mx-auto max-w-[1480px] px-5 pb-24 sm:px-8 xl:px-12">
        {error && <div className="pt-6"><ErrorPanel error={error} onRetry={reload} compact /></div>}
        {!!run.data?.running.length && <Link href="/investigations/" className="mt-6 flex flex-wrap items-baseline gap-x-2 rounded-[6px] bg-accent-wash px-4 py-3 text-ink no-underline"><strong className="font-semibold">Work in progress.</strong> {run.data.running[0].what}{run.data.running[0].name ? ` ${run.data.running[0].name}` : ""}: {run.data.running[0].tiles ? partsText(run.data.running[0].tiles) : run.data.running[0].message || "waiting"}{run.data.running.length > 1 ? `, and ${run.data.running.length - 1} more` : ""}.</Link>}

        <dl className="grid gap-x-10 gap-y-8 py-10 lg:grid-cols-[minmax(0,1.25fr)_repeat(4,minmax(0,1fr))]" aria-label="What was counted">
          <div><dt className="text-ink-2">Changes found<Info text={data.note} /></dt><dd><Link href={register()} className="num block text-[64px] font-semibold leading-none tracking-[-.04em] text-ink no-underline hover:text-accent">{fmtInt(t.events)}</Link><span className="mt-2 block text-[14px] text-ink-2">{fmtInt(t.area_ha)} ha added up. {fmtInt(t.new_in_last_year)} new since {fmtDate(t.year_from)}.</span></dd></div>
          <Group name="Construction" color={familyColor("building")} rows={[["Likely", t.likely_construction, "more than one sign", only("new_construction_signal", { level: "sure" })], ["Possible", t.possible_construction, "one sign", only("new_construction_signal", { level: "low" })]]} />
          <Group name="Environment" color={familyColor("vegetation")} rows={[["Plants lost", n("vegetation_loss_signal"), "", only("vegetation_loss_signal")], ["Plants gained", n("vegetation_gain_signal"), "", only("vegetation_gain_signal")], ["Water changed", n("water_increase_signal", "water_decrease_signal"), "", only("water_increase_signal,water_decrease_signal")]]} />
          <Group name="Radar" color={familyColor("radar")} rows={[["Only radar", n("radar_backscatter_increase_signal", "radar_backscatter_decrease_signal"), "cause is open", only("radar_backscatter_increase_signal,radar_backscatter_decrease_signal")]]} />
          <Group name="Checked by a person" rows={[["Confirmed", t.confirmed, "", register({ review: "confirmed" })], ["Not checked yet", t.waiting_for_review, "", register({ review: "pending", sort: "priority" })]]} />
        </dl>

        <div className="border-t border-line pt-12"><LookFirst key={qs} query={qs} /></div>

        <section className="mt-20" aria-label="How the area changed"><h2 className="mb-2 text-[24px] font-semibold leading-tight tracking-[-.015em]">How {region || "the areas"} changed{year ? ` in ${year}` : ""}</h2><Trends years={data.years} kinds={data.categories} href={(c) => only(c)} picked={year} onPick={pick} /></section>

        {region && here && <Study region={region} bbox={here.bbox} data={data} kinds={kinds} year={year} />}
        {all.data.areas.length > 1 && <Areas data={all.data} region={region} onPick={(r) => { setChosen(r); setYear(null); document.getElementById("main")?.scrollIntoView(); }} />}
        <Work data={data} />
      </div>
    </div>
  );
}

/** What the server says about an area in words. Counted from the stored changes, not written by a language model. */
function useSaid(region: string, bbox: Bbox | null, kinds: Kind[] = [], year: number | null = null) {
  const key = bbox && region ? JSON.stringify({ geometry: boxShape(bbox), name: region, ...(kinds.length && { families: kinds }), ...(year && { start: `${year}-01-01`, end: `${year}-12-31` }) }) : "";
  const [got, setGot] = useState<{ key: string; said: Said } | null>(null);
  useEffect(() => { if (!key) return; let alive = true; api<Said>("/api/events/overview", { method: "POST", body: key, headers: { "Content-Type": "application/json" } }).then((said) => alive && setGot({ key, said })).catch(() => undefined); return () => { alive = false; }; }, [key]);
  return got && got.key === key ? got.said : null;
}

function Hero({ data, whole, region, bbox, kinds, year, loading, canEdit, onRegion, onKind, onYear, onClear }: { data: Data; whole: Data; region: string; bbox: Bbox | null; kinds: Kind[]; year: number | null; loading: boolean; canEdit: boolean; onRegion: (r: string) => void; onKind: (k: Kind) => void; onYear: (y: number) => void; onClear: () => void }) {
  const router = useRouter();
  const t = data.totals, said = useSaid(region, bbox, kinds, year);
  const [sites, setSites] = useState<SitesFound | null>(null);
  const ask = bbox ? JSON.stringify({ geometry: boxShape(bbox), limit: 50, ...(kinds.length && { families: kinds }), ...(year && { start: `${year}-01-01`, end: `${year}-12-31` }) }) : "";
  useEffect(() => { if (!ask) return; let alive = true; api<SitesFound>("/api/events/sites", { method: "POST", body: ask, headers: { "Content-Type": "application/json" } }).then((s) => alive && setSites(s)).catch(() => undefined); return () => { alive = false; }; }, [ask]);
  const wide = useWide();
  const inset = useMemo<[number, number, number, number]>(() => (wide ? [0, 210, 130, 470] : [0, 0, 0, 0]), [wide]);
  const view = useMemo<Bbox | null>(() => bbox || (data.areas.length ? boxOf(data.areas.map((a) => a.bbox)) : null), [bbox, data.areas]);
  const shapes = useMemo<Shape[]>(() => (bbox ? [...(sites?.sites || []).map((s) => ({ geometry: s.outline, color: familyColor(s.family), fill: true }))] : []), [sites, bbox]);
  const dots = useMemo(() => (bbox ? (sites?.sites || []).slice(0, 5).map((s) => ({ lon: s.lon, lat: s.lat, family: s.family, rank: s.rank, href: `/event/?id=${s.event_id}`, label: `${s.rank}. ${s.headline}, ${s.where || region}` })) : data.spots.map((s) => ({ ...s, label: `${fmtInt(s.n)} ${s.n === 1 ? "change" : "changes"}` }))), [sites, bbox, data.spots, region]);
  const row = whole.regions.find((r) => r.name === region), years = said?.checked.years;
  const statement = said?.headline.replace(/^.*?\d{4}( to \d{4})?: /, "") || (t.events ? `${fmtInt(t.events)} changes in ${t.areas} scanned area${t.areas === 1 ? "" : "s"}, seen from ${fmtDate(t.first)} to ${fmtDate(t.last)}.` : "No change matches this choice.");
  const cap = statement.charAt(0).toUpperCase() + statement.slice(1);
  const open = () => (bbox ? openOnMap({ name: region, bbox }, (to) => router.push(to)) : router.push("/"));
  return (
    <section aria-label="Study area" className="on-image relative isolate overflow-hidden bg-wash lg:min-h-[min(calc(100dvh-48px),820px)]">
      {view && <StaticMap bbox={view} base="satellite" shapes={shapes} dots={dots} inset={inset} label={`Satellite picture of ${region || "the areas"} with the places that matter most`} maxZoom={15} pad={wide ? 20 : 12} className="inset-0 max-lg:h-[300px] lg:!absolute" />}
      <div aria-hidden className="pointer-events-none absolute inset-0 hidden bg-[linear-gradient(90deg,#0e1111_0,rgb(14_17_17/.88)_280px,rgb(14_17_17/.5)_450px,transparent_600px),linear-gradient(0deg,rgb(14_17_17/.94)_0,rgb(14_17_17/.72)_100px,transparent_190px)] lg:block" />
      <div className="pointer-events-none relative flex flex-col lg:min-h-[min(calc(100dvh-48px),820px)] [&_a]:pointer-events-auto [&_button]:pointer-events-auto [&_select]:pointer-events-auto">
        <div className="flex flex-1 flex-col gap-6 px-5 pb-8 pt-7 sm:px-8 lg:flex-row lg:items-start lg:justify-between xl:px-12 xl:pt-10">
          <div className="max-w-[420px]">
            <h1 className="sr-only">Overview</h1>
            <p className="text-[15px] text-ink-2">Study area</p>
            <label className="group relative mt-1 inline-flex max-w-full items-center gap-2">
              <span aria-hidden className="truncate text-[44px] font-semibold leading-[1.05] tracking-[-.035em] xl:text-[54px]">{region || "All areas"}</span>{data.areas.length > 1 && <ChevronDown aria-hidden className="mt-2 size-6 shrink-0 text-ink-2 group-hover:text-ink" />}
              <select aria-label="Area" className="absolute inset-0 cursor-pointer opacity-0" value={region || ALL} onChange={(e) => onRegion(e.target.value)}>{data.areas.map((a) => <option key={a.name} value={a.name}>{a.name}</option>)}<option value={ALL}>All areas</option></select>
            </label>
            <p className="mt-2 text-[14px] text-ink-2">{years?.length ? `Images from ${years[0]} to ${years[years.length - 1]}` : t.first ? `Changes from ${fmtDate(t.first)} to ${fmtDate(t.last)}` : ""}{row?.analysed_at ? `. Last analysed ${fmtDate(row.analysed_at)}` : ""}{year ? `. Showing ${year}` : ""}</p>
            <p className="mt-7 font-serif text-[25px] leading-[1.28] xl:text-[28px]">{cap}</p>
            {said && <p className="mt-3 max-w-[46ch] text-[15px] text-ink-2">{said.said.slice(0, 2).join(" ")}</p>}
            <div className="mt-6 flex flex-wrap gap-2.5"><button onClick={open} className="inline-flex items-center rounded-[6px] bg-ink px-4 py-2.5 font-semibold text-wash hover:bg-white">Explore on the map</button>{canEdit && <Link href="/new/" className="inline-flex items-center rounded-[6px] border border-ink/45 bg-wash/60 px-4 py-2.5 font-medium text-ink no-underline hover:border-ink hover:text-ink">New analysis</Link>}</div>
          </div>
          <div role="group" aria-label="Filters" className="pointer-events-auto w-full max-w-[420px] rounded-[8px] bg-wash/85 p-1.5 lg:w-[188px]">
            {FAMILIES.map((f) => { const on = kinds.includes(f.key), count = whole.categories.length && data.categories.filter((c) => c.family === f.key).reduce((s, c) => s + c.events, 0); return <button key={f.key} aria-label={f.label} title={`${fmtInt(count)} changes`} aria-pressed={on} onClick={() => onKind(f.key)} className={`flex w-full items-center gap-2.5 rounded-[5px] px-2.5 py-2 text-left text-[15px] ${on ? "bg-ink text-wash" : "hover:bg-rail-2"} ${kinds.length && !on ? "opacity-60" : ""}`}><i aria-hidden className="size-3 rounded-[3px]" style={{ background: f.color }} /><span className="flex-1">{f.label}</span><span className="num">{fmtInt(count)}</span></button>; })}
            {(kinds.length > 0 || year) && <button onClick={onClear} className="w-full rounded-[5px] px-2.5 py-2 text-left text-[15px] text-accent hover:bg-rail-2">Clear</button>}
            {loading && <span className="block px-2.5 py-1 text-[13px] text-ink-2" role="status">Counting…</span>}
          </div>
        </div>
        {!!data.years.length && <div className="pointer-events-auto px-5 pb-4 sm:px-8 xl:px-12"><div className="flex items-end gap-8"><p className="hidden w-[150px] shrink-0 pb-7 text-[14px] leading-snug text-ink-2 lg:block">Changes seen in each year. Choose one to look at it alone.</p><div className="min-w-0 flex-1"><Pulse years={year ? (whole.years.length ? whole.years : data.years) : data.years} picked={year} onPick={onYear} /></div></div></div>}
        <a href="https://www.esri.com" target="_blank" rel="noreferrer" className="absolute right-3 top-2 hidden text-[12px] text-ink no-underline [text-shadow:0_0_4px_#000] lg:block">Picture © Esri, Maxar, Earthstar Geographics. Day unknown</a>
      </div>
    </section>
  );
}

const WIDE = "(min-width: 1024px)";
function useWide() {
  const [wide, set] = useState(() => typeof window === "undefined" || window.matchMedia(WIDE).matches);
  useEffect(() => { const m = window.matchMedia(WIDE), on = () => set(m.matches); m.addEventListener("change", on); return () => m.removeEventListener("change", on); }, []);
  return wide;
}

type GroupRow = [label: string, value: number, note: string, href: string];
function Group({ name, color, rows }: { name: string; color?: string; rows: GroupRow[] }) {
  return <div className="min-w-0"><dt className="flex items-center gap-2 font-semibold">{color && <i aria-hidden className="size-2.5 rounded-[2px]" style={{ background: color }} />}{name}</dt>{rows.map(([l, v, note, href]) => <dd key={l} className="mt-2"><Link href={href} className="group flex items-baseline gap-2.5 text-ink no-underline hover:text-accent"><span className="num text-[24px] font-semibold leading-tight tracking-[-.02em]">{fmtInt(v)}</span><span className="text-[14px] text-ink-2 group-hover:text-accent">{l}{note && <span className="text-muted">, {note}</span>}</span></Link></dd>)}</div>;
}

/** What one may conclude: the patterns, how sure they are, and the record of the study. */
function Study({ region, bbox, data, kinds, year }: { region: string; bbox: Bbox; data: Data; kinds: Kind[]; year: number | null }) {
  const o = useSaid(region, bbox, kinds, year);
  if (!o) return null;
  const radar = data.categories.some((c) => c.family === "radar"), t = data.totals;
  const record: [string, React.ReactNode][] = [
    ["Satellite", <>Sentinel-2, optical, 10 m per cell{radar ? ". Sentinel-1, radar" : ""}</>],
    ["Years compared", o.checked.years?.length ? `${o.checked.years[0]} to ${o.checked.years[o.checked.years.length - 1]}, one clear image per year` : "No full scan is stored"],
    ["Changes dated", t.first ? `${fmtDate(t.first)} to ${fmtDate(t.last)}` : "None"],
    ["Method", <>Difference of colour indices, a building network{radar ? ", and radar echo" : ""}. <Link href="/help/">How it works</Link></>],
    ["Coverage", o.checked.text],
    ["Validation", t.confirmed ? `${fmtInt(t.confirmed)} of ${fmtInt(t.events)} changes were confirmed by a person. Nobody went there to check.` : `No change was checked by a person yet. These are detections, not proven facts.`],
    ["Limits", o.limits],
  ];
  return (
    <div className="mt-20 grid gap-x-16 gap-y-14 lg:grid-cols-2">
      <div className="space-y-14">
        {o.together.length > 0 && <section><h2 className="text-[24px] font-semibold leading-tight tracking-[-.015em]">What belongs together</h2><ul className="mt-5 space-y-6">{o.together.map((x) => <li key={x.text}><p className="font-serif text-[20px] leading-[1.35]">{x.text}</p><p className="mt-1.5 text-ink-2">{x.why} <Link href={`/?event=${x.event_ids[0]}`}>Show on the map</Link></p></li>)}</ul></section>}
        <section><h2 className="text-[24px] font-semibold leading-tight tracking-[-.015em]">How sure this is</h2><p className="mb-5 mt-1 text-ink-2">{fmtInt(o.counts.places)} places, grouped by the evidence for them. This counts signs. It is not a probability.</p><Evidence counts={o.counts} /></section>
      </div>
      <section><h2 className="text-[24px] font-semibold leading-tight tracking-[-.015em]">Where this comes from</h2><dl className="mt-4 divide-y divide-line border-y border-line">{record.map(([k, v]) => <div key={k} className="grid gap-x-6 gap-y-0.5 py-3.5 sm:grid-cols-[140px_minmax(0,1fr)]"><dt className="text-ink-2">{k}</dt><dd>{v}</dd></div>)}</dl></section>
    </div>
  );
}

function Areas({ data, region, onPick }: { data: Data; region: string; onPick: (r: string) => void }) {
  return (
    <section className="mt-20"><div className="mb-3 flex items-baseline justify-between"><h2 className="text-[24px] font-semibold leading-tight tracking-[-.015em]">Study areas</h2><Link href="/regions/">Compare them</Link></div>
      <ul className="grid gap-5 sm:grid-cols-2 xl:grid-cols-3">{data.regions.slice(0, 6).map((r) => <li key={r.name}><button aria-pressed={region === r.name} onClick={() => onPick(r.name)} className={`group block w-full overflow-hidden rounded-[8px] text-left outline-offset-4 ${region === r.name ? "outline-2 outline-ink" : ""}`}>
        <StaticMap bbox={r.bbox} base="satellite" label={`Satellite picture of ${r.name}`} className="pointer-events-none h-[180px]" pad={0} maxZoom={14} />
        <span className="flex items-baseline justify-between gap-3 bg-paper px-4 pt-3"><span className="text-[18px] font-semibold group-hover:text-accent">{r.name}</span><span className="num">{fmtInt(r.events)} changes</span></span><span className="block bg-paper px-4 pb-3.5 text-[14px] text-ink-2">Newest image with a change: {fmtDate(r.last_observed)}</span></button></li>)}</ul>
      {data.areas.length > 6 && <p className="mt-4"><Link href="/regions/">All {fmtInt(data.areas.length)} areas</Link></p>}
    </section>
  );
}

function Work({ data }: { data: Data }) {
  const m = data.monitoring;
  return (
    <section className="mt-20"><h2 className="mb-5 text-[24px] font-semibold leading-tight tracking-[-.015em]">Work in this project</h2>
      <div className="grid gap-x-10 gap-y-9 border-t border-line pt-6 md:grid-cols-2 xl:grid-cols-4">
        <Box title="Analyses" href="/investigations/"><p className="mb-1.5 text-ink-2">{fmtInt(data.analyses.finished)} finished{data.analyses.open ? `, ${data.analyses.open} running or waiting` : ""}{data.analyses.failed ? `, ${data.analyses.failed} failed` : ""}</p>
          <Jobs items={data.analyses.latest.slice(0, 4)} href={(j) => (j.kind === "large_area" ? `/large-areas/?id=${j.job_id}` : `/investigation/?id=${j.job_id}`)} none="No analysis was started yet." /></Box>
        <Box title="Monitoring" href="/monitoring/">{!m.areas ? <p className="text-ink-2">No area is checked regularly yet. Choose one, and alerts arrive by themselves.</p> : <p className="text-ink-2">{m.active} of {m.areas} area{m.areas === 1 ? "" : "s"} active{m.failing ? `, ${m.failing} with a failed check` : ""}. Last check {fmtDateTime(m.last_check_at)}, next {fmtDateTime(m.next_check_at)}.</p>}
          {!!m.alerts.length && <ul className="mt-1.5 divide-y divide-line">{m.alerts.slice(0, 3).map((a) => <li key={a.id} className="py-2">{a.link ? <Link href={a.link}>{a.title}</Link> : a.title}<span className="caption block">{fmtDateTime(a.created_at)}</span></li>)}</ul>}</Box>
        <Box title="Forecasts" href="/predictions/"><Jobs items={data.predictions.latest.slice(0, 4)} href={(j) => `/predictions/?id=${j.job_id}`} none="No forecast was calculated yet. Forecasts are model results, not observations." /></Box>
        <Box title="Reports" href="/reports/">{!data.reports.latest.length ? <p className="text-ink-2">None yet. Make one from the map or from a change.</p> : <ul className="divide-y divide-line">{data.reports.latest.slice(0, 4).map((r) => <li key={r.report_id} className="flex items-start justify-between gap-3 py-2"><Link href={r.kind === "agent" ? `/agent/?id=${r.report_id}` : "/reports/"}>{r.title}</Link><Status value={r.status} /></li>)}</ul>}</Box>
      </div>
    </section>
  );
}
const Box = ({ title, href, children }: { title: string; href: string; children: React.ReactNode }) => <section className="min-w-0"><h3 className="mb-1.5 text-[17px] font-semibold"><Link href={href} className="text-ink no-underline hover:text-accent">{title}</Link></h3>{children}</section>;

function Jobs({ items, href, none }: { items: Job[]; href: (j: Job) => string; none: string }) {
  if (!items.length) return <p className="text-ink-2">{none}</p>;
  return <ul className="divide-y divide-line">{items.map((j) => <li key={j.job_id} className="flex items-start justify-between gap-3 py-2"><span className="min-w-0"><Link href={href(j)}>{j.name || j.job_id}</Link><span className="caption block">{j.status === "running" ? j.message : fmtDateTime(j.finished_at || j.created_at)}</span></span><Status value={j.status} label={j.status === "running" ? `${Math.round(j.progress * 100)} %` : humanize(j.status)} /></li>)}</ul>;
}

function First({ canEdit }: { canEdit: boolean }) {
  return (
    <div className="mx-auto max-w-[760px] px-6 py-20"><h1 className="sr-only">Overview</h1>
      <h2 className="font-serif text-[40px] leading-[1.12]">This project is still empty</h2>
      <p className="mt-4 max-w-[60ch] text-[17px] text-ink-2">{canEdit ? "Choose a place on the map and press “Scan the whole area”. GeoPulse reads the free Sentinel satellite images of that place and stores every change it finds here." : "Nobody has analysed an area in this project yet."}</p>
      {canEdit && <div className="mt-7 flex flex-wrap gap-2.5"><LinkButton href="/" variant="primary">Choose a place on the map</LinkButton><LinkButton href="/new/">Set up an analysis step by step</LinkButton></div>}
    </div>
  );
}
