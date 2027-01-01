"use client";
import Link from "@/components/Link";
import { useMemo, useState } from "react";
import Columns from "@/components/Columns";
import { LookFirst } from "@/components/Insight";
import StaticMap, { boxOf } from "@/components/StaticMap";
import { partsText, Running } from "@/components/Topbar";
import { ErrorPanel, Info, LinkButton, Loading, PageHeader, Section, Status } from "@/components/ui";
import { useCanEdit } from "@/lib/auth";
import { FAMILIES, Family, familyColor, FoundEvent, YearCount } from "@/lib/explore";
import { fmtDate, fmtDateTime, fmtInt, humanize } from "@/lib/format";
import { useApi, usePoll } from "@/lib/hooks";
import type { Bbox } from "@/lib/types";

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

/** What is happening, where, what is new, what needs a look and what to do next. Every number leads to the changes behind it. */
export default function Overview() {
  const canEdit = useCanEdit();
  const [region, setRegion] = useState("");
  const [kinds, setKinds] = useState<Kind[]>([]);
  const [year, setYear] = useState<number | null>(null);
  const [satellite, setSatellite] = useState(false);
  const qs = new URLSearchParams([...(region ? [["region", region]] : []), ...kinds.map((k) => ["family", k]), ...(year ? [["start", `${year}-01-01`], ["end", `${year}-12-31`]] : [])]).toString();
  const { data, error, loading, reload } = usePoll<Data>(`/api/overview${qs ? `?${qs}` : ""}`, (d) => !!d && d.analyses.open > 0, 8000);
  const run = useApi<{ running: Running[] }>(data?.analyses.open ? "/api/activity" : null);
  const box = useMemo<Bbox | null>(() => { const on = data?.areas.filter((a) => (region ? a.name === region : a.events)) || []; return on.length ? boxOf(on.map((a) => a.bbox)) : null; }, [data?.areas, region]);
  if (error && !data) return <><PageHeader title="Overview" /><ErrorPanel error={error} onRetry={reload} /></>;
  if (!data) return <><PageHeader title="Overview" /><Loading label="Counting the stored changes…" /></>;
  const t = data.totals;
  if (!data.areas.length && !data.analyses.latest.length && !data.monitoring.areas) return <First canEdit={canEdit} />;
  const register = (extra: Record<string, string> = {}) => `/events/?${new URLSearchParams({ ...(region && { region }), ...(year && { start: `${year}-01-01`, end: `${year}-12-31` }), ...(kinds.length && { family: kinds.join(",") }), ...extra })}`;
  const only = (category: string, extra: Record<string, string> = {}) => `/events/?${new URLSearchParams({ ...(region && { region }), ...(year && { start: `${year}-01-01`, end: `${year}-12-31` }), category, ...extra })}`;
  const toggle = (k: Kind) => setKinds((v) => (v.includes(k) ? v.filter((x) => x !== k) : [...v, k]));
  const n = (...c: string[]) => data.categories.filter((x) => c.includes(x.category)).reduce((s, x) => s + x.events, 0);
  const most = Math.max(...data.categories.map((c) => c.events), 1);
  const dots = data.spots.map((s) => ({ ...s, label: `${fmtInt(s.n)} ${s.n === 1 ? "change" : "changes"}, mostly ${FAMILIES.find((f) => f.key === s.family)?.label.toLowerCase() || "other"}` }));
  return (
    <div>
      <PageHeader title="Overview" description={t.events ? <>{fmtInt(t.events)} changes in {t.areas} scanned area{t.areas === 1 ? "" : "s"}, seen on images from {fmtDate(t.first)} to {fmtDate(t.last)}. {fmtInt(t.new_in_last_year)} of them are new since {fmtDate(t.year_from)}.</> : "No change matches this choice."}
        actions={<><LinkButton href="/">Open the map</LinkButton>{canEdit && <LinkButton href="/new/" variant="primary">New analysis</LinkButton>}</>} />

      <div className="mb-4 flex flex-wrap items-center gap-2" role="group" aria-label="Filters">
        <select className="input !w-48" aria-label="Area" value={region} onChange={(e) => setRegion(e.target.value)}><option value="">All areas</option>{data.areas.map((a) => <option key={a.name} value={a.name}>{a.name}</option>)}</select>
        {FAMILIES.map((f) => <button key={f.key} aria-pressed={kinds.includes(f.key)} onClick={() => toggle(f.key)} className={`inline-flex items-center gap-1.5 rounded-full border bg-paper px-3 py-1 text-[13px] ${kinds.includes(f.key) ? "border-ink font-semibold" : "border-line-strong text-ink-2 hover:border-ink"}`}><span aria-hidden className="h-2.5 w-2.5 rounded-full" style={{ background: f.color }} />{f.label}</button>)}
        {year && <button onClick={() => setYear(null)} className="rounded-full border border-ink bg-paper px-3 py-1 text-[13px] font-semibold" aria-label={`Year ${year}, remove`}>{year} ×</button>}
        {qs && <button className="text-[13px] text-accent" onClick={() => { setRegion(""); setKinds([]); setYear(null); }}>Clear</button>}
        {loading && <span className="caption" role="status">Counting…</span>}
      </div>
      <ErrorPanel error={error} onRetry={reload} compact />
      {!!run.data?.running.length && <Link href="/investigations/" className="mb-4 flex flex-wrap items-baseline gap-x-2 rounded-[6px] bg-accent-wash px-4 py-2.5 text-[13.5px] text-ink no-underline"><strong className="font-semibold">Work in progress.</strong> {run.data.running[0].what}{run.data.running[0].name ? ` ${run.data.running[0].name}` : ""}: {run.data.running[0].tiles ? partsText(run.data.running[0].tiles) : run.data.running[0].message || "waiting"}{run.data.running.length > 1 ? `, and ${run.data.running.length - 1} more` : ""}.</Link>}

      <dl className="panel mb-4 grid grid-cols-2 overflow-hidden sm:grid-cols-4 min-[1440px]:grid-cols-8">
        <Figure label="All changes" value={t.events} note={`${fmtInt(t.area_ha)} ha added up`} info={data.note} href={register()} />
        <Figure label="Likely new building" value={t.likely_construction} note="more than one sign" href={only("new_construction_signal", { level: "sure" })} />
        <Figure label="Possible new building" value={t.possible_construction} note="one sign, look first" href={only("new_construction_signal", { level: "low" })} />
        <Figure label="Plants lost" value={n("vegetation_loss_signal")} note="cleared, cut or dry" href={only("vegetation_loss_signal")} />
        <Figure label="Plants gained" value={n("vegetation_gain_signal")} note="grown or planted" href={only("vegetation_gain_signal")} />
        <Figure label="Water changed" value={n("water_increase_signal", "water_decrease_signal")} note={`${fmtInt(n("water_increase_signal"))} more, ${fmtInt(n("water_decrease_signal"))} less`} href={only("water_increase_signal,water_decrease_signal")} />
        <Figure label="Only radar" value={n("radar_backscatter_increase_signal", "radar_backscatter_decrease_signal")} note="cause is open" href={only("radar_backscatter_increase_signal,radar_backscatter_decrease_signal")} />
        <Figure label="Not checked yet" value={t.waiting_for_review} note={`${fmtInt(t.confirmed)} confirmed as real`} href={register({ review: "pending", sort: "priority" })} />
      </dl>

      <div className="grid grid-cols-1 items-start gap-4 xl:grid-cols-[minmax(0,1.45fr)_minmax(0,1fr)]">
        <LookFirst key={qs} query={qs} />
        <div className="space-y-4">
          <section className="panel overflow-hidden" aria-label="Where the changes are">
            <div className="flex items-center justify-between px-4 py-2.5"><h2 className="text-[15px] font-semibold">Where</h2><span className="flex gap-3 text-[12.5px]"><button className="text-accent" aria-pressed={satellite} onClick={() => setSatellite(!satellite)}>{satellite ? "Street map" : "Satellite"}</button><Link href="/" className="no-underline">Open the map</Link></span></div>
            {box ? <StaticMap bbox={box} dots={dots} base={satellite ? "satellite" : "map"} label={`Map with ${fmtInt(t.events)} changes`} className="h-[270px]" maxZoom={15} /> : <p className="caption px-4 pb-4">Nothing to show for this choice.</p>}
            <ul className="divide-y divide-line border-t border-line">{data.regions.slice(0, 6).map((r) => <li key={r.name} className="flex items-baseline gap-3 px-4 py-2 text-[13px]"><button aria-pressed={region === r.name} className={`min-w-0 flex-1 truncate text-left hover:text-accent ${region === r.name ? "font-semibold" : ""}`} onClick={() => setRegion(region === r.name ? "" : r.name)}>{r.name}</button><span className="caption max-sm:hidden">newest {fmtDate(r.last_observed)}</span><Link href={`/events/?region=${encodeURIComponent(r.name)}`} className="num w-24 text-right no-underline">{fmtInt(r.events)} changes</Link></li>)}</ul>
            {data.areas.length > 6 && <Link href="/regions/" className="block border-t border-line px-4 py-2 text-[13px] no-underline">All {fmtInt(data.areas.length)} areas</Link>}
          </section>
          <Section title="Over time" description="A change that went on counts in every year it was seen. Click a year to look at it alone."><Columns years={data.years} picked={year} onPick={(y) => setYear(year === y ? null : y)} /></Section>
          <Section title="Kinds of change">
            <ul className="space-y-2.5">{data.categories.map((c) => <li key={c.category}><Link href={only(c.category)} className="block text-ink no-underline hover:text-accent"><span className="flex justify-between gap-3 text-[13px]"><span>{c.name}</span><span className="num">{fmtInt(c.events)}<span className="caption ml-2 inline-block w-16 text-right">{fmtInt(c.area_ha)} ha</span></span></span><span aria-hidden className="mt-1 block h-1.5 rounded-r-[3px]" style={{ width: `${Math.max(1, (100 * c.events) / most)}%`, background: familyColor(c.family) }} /></Link></li>)}</ul>
            {!data.categories.length && <p className="caption">Nothing matches this choice.</p>}
          </Section>
        </div>
      </div>

      <h2 className="mb-2 mt-7 text-[16px] font-semibold">Work in this project</h2>
      <div className="panel grid grid-cols-1 md:grid-cols-2 xl:grid-cols-4 [&>section]:border-line max-md:[&>section+section]:border-t md:max-xl:[&>section:nth-child(n+3)]:border-t md:max-xl:[&>section:nth-child(even)]:border-l xl:[&>section+section]:border-l">
        <Box title="Analyses" href="/investigations/">
          <p className="mb-1.5 text-[13px] text-ink-2">{fmtInt(data.analyses.finished)} finished{data.analyses.open ? `, ${data.analyses.open} running or waiting` : ""}{data.analyses.failed ? `, ${data.analyses.failed} failed` : ""}</p>
          <Jobs items={data.analyses.latest.slice(0, 4)} href={(j) => (j.kind === "large_area" ? `/large-areas/?id=${j.job_id}` : `/investigation/?id=${j.job_id}`)} none="No analysis was started yet." />
        </Box>
        <Box title="Monitoring" href="/monitoring/">
          {!data.monitoring.areas ? <p className="text-[13px] text-ink-2">No area is checked regularly yet. Choose one, and alerts arrive by themselves.</p> : <p className="text-[13px] text-ink-2">{data.monitoring.active} of {data.monitoring.areas} area{data.monitoring.areas === 1 ? "" : "s"} active{data.monitoring.failing ? `, ${data.monitoring.failing} with a failed check` : ""}. Last check {fmtDateTime(data.monitoring.last_check_at)}, next {fmtDateTime(data.monitoring.next_check_at)}.</p>}
          {!!data.monitoring.alerts.length && <ul className="mt-1.5 divide-y divide-line text-[13px]">{data.monitoring.alerts.slice(0, 3).map((a) => <li key={a.id} className="py-1.5">{a.link ? <Link href={a.link}>{a.title}</Link> : a.title}<span className="caption block">{fmtDateTime(a.created_at)}</span></li>)}</ul>}
        </Box>
        <Box title="Forecasts" href="/predictions/"><Jobs items={data.predictions.latest.slice(0, 4)} href={(j) => `/predictions/?id=${j.job_id}`} none="No forecast was calculated yet. Forecasts are model results, not observations." /></Box>
        <Box title="Reports" href="/reports/">
          {!data.reports.latest.length ? <p className="text-[13px] text-ink-2">None yet. Make one from the map or from a change.</p> : <ul className="divide-y divide-line text-[13px]">{data.reports.latest.slice(0, 4).map((r) => <li key={r.report_id} className="flex items-start justify-between gap-3 py-1.5"><Link href={r.kind === "agent" ? `/agent/?id=${r.report_id}` : "/reports/"}>{r.title}</Link><Status value={r.status} /></li>)}</ul>}
        </Box>
      </div>
    </div>
  );
}

const Box = ({ title, href, children }: { title: string; href: string; children: React.ReactNode }) => <section className="min-w-0 px-4 py-3.5"><h3 className="mb-1 flex items-baseline justify-between text-[14px] font-semibold">{title}<Link href={href} className="text-[12.5px] font-normal no-underline">Open</Link></h3>{children}</section>;

function Figure({ label, value, note, href, info }: { label: string; value: number; note: string; href: string; info?: string }) {
  return <div className="-mb-px -mr-px border-b border-r border-line px-3.5 py-3"><dt className="whitespace-nowrap text-[12.5px] text-ink-2">{label}{info && <Info text={info} />}</dt><dd><Link href={href} className="num text-[21px] font-semibold leading-tight text-ink no-underline hover:text-accent">{fmtInt(value)}</Link><span className="caption block truncate" title={note}>{note}</span></dd></div>;
}

function Jobs({ items, href, none }: { items: Job[]; href: (j: Job) => string; none: string }) {
  if (!items.length) return <p className="caption">{none}</p>;
  return <ul className="divide-y divide-line text-[13px]">{items.map((j) => <li key={j.job_id} className="flex items-start justify-between gap-3 py-1.5"><span className="min-w-0"><Link href={href(j)}>{j.name || j.job_id}</Link><span className="caption block">{j.status === "running" ? j.message : fmtDateTime(j.finished_at || j.created_at)}</span></span><Status value={j.status} label={j.status === "running" ? `${Math.round(j.progress * 100)} %` : humanize(j.status)} /></li>)}</ul>;
}

function First({ canEdit }: { canEdit: boolean }) {
  return (
    <div className="max-w-2xl"><PageHeader title="Overview" />
      <h2 className="text-[17px] font-semibold">This project is still empty</h2>
      <p className="mt-1 text-[14px] text-ink-2">{canEdit ? "Choose a place on the map and press “Scan the whole area”. GeoPulse reads the free Sentinel satellite images of that place and stores every change it finds here." : "Nobody has analysed an area in this project yet."}</p>
      {canEdit && <div className="mt-4 flex flex-wrap gap-2"><LinkButton href="/" variant="primary">Choose a place on the map</LinkButton><LinkButton href="/new/">Set up an analysis step by step</LinkButton></div>}
    </div>
  );
}
