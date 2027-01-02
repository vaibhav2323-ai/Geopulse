"use client";
import dynamic from "next/dynamic";
import Link from "@/components/Link";
import { useRouter } from "next/navigation";
import { useEffect, useMemo, useRef, useState } from "react";
import Columns from "@/components/Columns";
import { EventLine } from "@/components/EventLine";
import { Pictures } from "@/components/explore/EventPictures";
import type { Fit } from "@/components/explore/ExploreMap";
import { ErrorPanel, Info, LinkButton, Loading, PageHeader, Section, Segmented, Status } from "@/components/ui";
import { useCanEdit } from "@/lib/auth";
import { FAMILIES, Family, familyColor, filterQuery, FoundEvent, LEVEL, NO_FILTER, YearCount } from "@/lib/explore";
import { fmt, fmtDate, fmtDateTime, fmtInt, humanize } from "@/lib/format";
import { usePoll } from "@/lib/hooks";
import type { Bbox } from "@/lib/types";

const ExploreMap = dynamic(() => import("@/components/explore/ExploreMap"), { ssr: false, loading: () => <div className="absolute inset-0 flex items-center justify-center text-[14px] text-muted">Loading the map…</div> });

type Job = { job_id: string; kind: string; status: string; progress: number; message: string | null; name: string | null; created_at: string; finished_at: string | null };
type Data = {
  totals: { events: number; area_ha: number; first: string | null; last: string | null; waiting_for_review: number; confirmed: number; repeated: number; seen_more_than_once: number; largest_ha: number; new_in_last_year: number; year_from: string | null; areas: number };
  categories: { category: string; family: Family; name: string; events: number; area_ha: number }[]; years: YearCount[];
  regions: { name: string; events: number; area_ha: number; last_observed: string | null; analysed_at: string | null; bbox: Bbox }[]; areas: { name: string; events: number; bbox: Bbox }[]; recent: FoundEvent[]; important: FoundEvent[];
  monitoring: { areas: number; active: number; failing: number; next_check_at: string | null; last_check_at: string | null; alerts: { id: number; created_at: string; title: string; body: string | null; link: string | null }[] };
  analyses: { finished: number; open: number; failed: number; latest: Job[] }; predictions: { finished: number; latest: Job[] };
  reports: { total: number; latest: { report_id: string; kind: string; title: string; status: string; created_at: string }[] }; note: string;
};
type Kind = Exclude<Family, "other">;

export default function Overview() {
  const router = useRouter();
  const canEdit = useCanEdit();
  const [region, setRegion] = useState("");
  const [kinds, setKinds] = useState<Kind[]>([]);
  const [year, setYear] = useState<number | null>(null);
  const [list, setList] = useState<"important" | "recent">("important");
  const [basemap, setBasemap] = useState<"map" | "satellite">("map");
  const qs = new URLSearchParams([...(region ? [["region", region]] : []), ...kinds.map((k) => ["family", k]), ...(year ? [["start", `${year}-01-01`], ["end", `${year}-12-31`]] : [])]).toString();
  const { data, error, loading, reload } = usePoll<Data>(`/api/overview${qs ? `?${qs}` : ""}`, (d) => !!d && d.analyses.open > 0, 5000);
  const query = useMemo(() => filterQuery({ ...NO_FILTER, families: kinds, from: year, to: year }), [kinds, year]);
  const fit = useMemo<Fit | null>(() => {
    const on = data?.areas.filter((a) => !region || a.name === region) || [];
    if (!on.length) return null;
    const b = on.map((a) => a.bbox), bbox: Bbox = [Math.min(...b.map((x) => x[0])), Math.min(...b.map((x) => x[1])), Math.max(...b.map((x) => x[2])), Math.max(...b.map((x) => x[3]))];
    return { bbox, key: Math.round((bbox[0] + bbox[1] * 7 + bbox[2] * 13 + bbox[3] * 31) * 1e5) };
  }, [data?.areas, region]);
  const filtered = !!qs;

  if (error && !data) return <><PageHeader title="Overview" /><ErrorPanel error={error} onRetry={reload} /></>;
  if (!data) return <><PageHeader title="Overview" /><Loading label="Counting the stored changes…" /></>;
  const t = data.totals;
  if (!data.areas.length && !data.analyses.latest.length && !data.monitoring.areas) return <First canEdit={canEdit} />;
  const register = (extra: Record<string, string> = {}) => `/events/?${new URLSearchParams({ ...(region && { region }), ...(year && { start: `${year}-01-01`, end: `${year}-12-31` }), ...(kinds.length && { family: kinds.join(",") }), ...extra })}`;
  const toggle = (k: Kind) => setKinds((v) => (v.includes(k) ? v.filter((x) => x !== k) : [...v, k]));
  const most = Math.max(...data.categories.map((c) => c.events), 1);
  return (
    <div>
      <PageHeader title="Overview" description={t.events ? `Changes found in ${t.areas} analysed area${t.areas === 1 ? "" : "s"}, from images between ${fmtDate(t.first)} and ${fmtDate(t.last)}.` : "No change matches this choice."}
        actions={<><LinkButton href="/">Open the map</LinkButton>{canEdit && <LinkButton href="/new/" variant="primary">New analysis</LinkButton>}</>} />

      <div className="mb-4 flex flex-wrap items-center gap-2" role="group" aria-label="Filters">
        <select className="input !w-56" aria-label="Area" value={region} onChange={(e) => setRegion(e.target.value)}><option value="">All areas</option>{data.areas.map((a) => <option key={a.name} value={a.name}>{a.name}</option>)}</select>
        {FAMILIES.map((f) => <button key={f.key} aria-pressed={kinds.includes(f.key)} onClick={() => toggle(f.key)} className={`inline-flex items-center gap-1.5 rounded-full border bg-white px-3 py-1 text-[14px] ${kinds.includes(f.key) ? "border-ink font-semibold" : "border-line-strong text-ink-2 hover:border-ink"}`}><span aria-hidden className="h-2.5 w-2.5 rounded-full" style={{ background: f.color }} />{f.label}</button>)}
        {year && <button onClick={() => setYear(null)} className="rounded-full border border-ink bg-white px-3 py-1 text-[14px] font-semibold" aria-label={`Year ${year}, remove`}>{year} ×</button>}
        {filtered && <button className="text-[14px] text-accent" onClick={() => { setRegion(""); setKinds([]); setYear(null); }}>Clear</button>}
        {loading && <span className="caption" role="status">Counting…</span>}
      </div>
      <ErrorPanel error={error} onRetry={reload} compact />

      <dl className="panel mb-5 grid grid-cols-2 lg:grid-cols-4 [&>div]:border-line max-lg:[&>div:nth-child(-n+2)]:border-b [&>div:nth-child(odd)]:border-r lg:[&>div:nth-child(2)]:border-r">
        <Figure label="Changes" value={fmtInt(t.events)} note={`${fmtInt(t.new_in_last_year)} first seen since ${fmtDate(t.year_from)}`} href={register()} />
        <Figure label="Changed area, added up" value={`${fmtInt(t.area_ha)} ha`} note={`Largest: ${fmt(t.largest_ha, 1)} ha`} info={data.note} href={register({ sort: "largest" })} />
        <Figure label="Seen on several dates" value={fmtInt(t.seen_more_than_once)} note={t.events ? `${fmt((100 * t.seen_more_than_once) / t.events, 0)} % of all. These are the more certain ones.` : ""} href={register({ sort: "evidence" })} />
        <Figure label="Waiting for your review" value={fmtInt(t.waiting_for_review)} note={`${fmtInt(t.confirmed)} confirmed as real`} href={register({ review: "pending", sort: "priority" })} />
      </dl>

      <div className="grid grid-cols-1 gap-5 xl:grid-cols-[minmax(0,1.65fr)_minmax(0,1fr)]">
        <div className="panel relative h-[520px] overflow-hidden">
          <ExploreMap query={query} version={0} basemap={basemap} draw="none" onDrawn={NOTHING} onEvent={(id) => router.push(`/?event=${id}`)} onView={NOTHING} onEmpty={NOTHING} start={START} fit={fit} area={null} selected={null} pictures={null} swipe="after" predictions={NONE} boxes={NONE} panel={false} hideEvents={false} sites={null} hovered={null} bare />
          <div className="absolute right-3 top-3"><Segmented label="Background" value={basemap} onChange={setBasemap} options={[{ key: "map", label: "Map" }, { key: "satellite", label: "Satellite" }]} /></div>
        </div>
        <section className="panel flex h-[520px] flex-col">
          <div className="flex items-center justify-between gap-2 px-4 pb-2 pt-3.5"><h2 className="text-[17px] font-semibold">Changes to look at</h2><Segmented label="Order" value={list} onChange={setList} options={[{ key: "important", label: "Important" }, { key: "recent", label: "Newest" }]} /></div>
          <ul className="min-h-0 flex-1 overflow-y-auto border-t border-line px-4">{data[list].map((e) => <EventLine key={e.event_id} e={e} href={`/?event=${e.event_id}`} />)}
            {!data[list].length && <li className="caption py-3">Nothing matches this choice.</li>}</ul>
          <Link href={register({ sort: list === "recent" ? "newest" : "priority" })} className="border-t border-line px-4 py-2.5 text-[14px] no-underline">All {fmtInt(t.events)} changes</Link>
        </section>

        <Section title="Changes per year" description="A change that went on counts in every year it was seen. Click a year to look at it alone."><Columns years={data.years} picked={year} onPick={(y) => setYear(year === y ? null : y)} /></Section>
        <Section title="Kinds of change">
          <ul className="space-y-3">{data.categories.map((c) => <li key={c.category}><Link href={register({ category: c.category })} className="block text-ink no-underline hover:text-accent"><span className="flex justify-between gap-3 text-[14px]"><span>{c.name}</span><span className="num">{fmtInt(c.events)}</span></span><span aria-hidden className="mt-1 block h-2 rounded-r-[6px]" style={{ width: `${Math.max(1, (100 * c.events) / most)}%`, background: familyColor(c.family) }} /><span className="caption num">{fmtInt(c.area_ha)} ha</span></Link></li>)}</ul>
          {!data.categories.length && <p className="caption">Nothing matches this choice.</p>}
        </Section>

        {data.important[0] && <Section title="Before and after" description="The most important change of this choice, in real satellite pictures." className="xl:col-span-2"
          actions={<Link className="text-[14px]" href={`/?event=${data.important[0].event_id}`}>Open this change</Link>}><Lead key={data.important[0].event_id} e={data.important[0]} /></Section>}

        <Section title="Areas" className="xl:col-span-2">
          <table className="data"><thead><tr><th>Area</th><th className="!text-right">Changes</th><th className="!text-right">Added up (ha)</th><th>Newest change</th><th>Last analysed</th><th /></tr></thead>
            <tbody>{data.regions.map((r) => <tr key={r.name}><td className="font-medium">{r.name}</td><td className="num text-right">{fmtInt(r.events)}</td><td className="num text-right">{fmt(r.area_ha, 1)}</td><td className="whitespace-nowrap">{fmtDate(r.last_observed)}</td><td className="whitespace-nowrap">{fmtDate(r.analysed_at)}</td><td className="whitespace-nowrap text-right">{region !== r.name && <button className="text-accent" onClick={() => { setRegion(r.name); window.scrollTo({ top: 0, behavior: "smooth" }); }}>Show only this</button>}<Link className="ml-4" href={`/events/?region=${encodeURIComponent(r.name)}`}>List</Link></td></tr>)}</tbody></table>
        </Section>
      </div>

      <h2 className="mb-2 mt-6 text-[17px] font-semibold">Work in this project</h2>
      <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
        <Section title="Analyses" actions={<Link className="text-[14px]" href="/investigations/">All analyses</Link>}>
          <p className="mb-2 text-[14.5px]">{fmtInt(data.analyses.finished)} finished{data.analyses.open ? `, ${data.analyses.open} running or waiting` : ""}{data.analyses.failed ? `, ${data.analyses.failed} failed` : ""}.</p>
          <Jobs items={data.analyses.latest} href={(j) => (j.kind === "large_area" ? "/large-areas/" : `/investigation/?id=${j.job_id}`)} none="No analysis was started yet." />
        </Section>
        <Section title="Monitoring" actions={<Link className="text-[14px]" href="/monitoring/">Open monitoring</Link>}>
          {!data.monitoring.areas ? <p className="caption">No area is watched yet. A watched area is checked for new images by itself.</p> : <p className="text-[14.5px]">{data.monitoring.active} of {data.monitoring.areas} watched area{data.monitoring.areas === 1 ? "" : "s"} active{data.monitoring.failing ? `, ${data.monitoring.failing} with a failed check` : ""}. Last check {fmtDateTime(data.monitoring.last_check_at)}, next {fmtDateTime(data.monitoring.next_check_at)}.</p>}
          {!!data.monitoring.alerts.length && <ul className="mt-2 divide-y divide-line text-[14px]">{data.monitoring.alerts.map((a) => <li key={a.id} className="py-1.5">{a.link ? <Link href={a.link}>{a.title}</Link> : a.title}<span className="caption block">{fmtDateTime(a.created_at)}</span></li>)}</ul>}
        </Section>
        <Section title="Forecasts" description="Model results about the future, not observations." actions={<Link className="text-[14px]" href="/predictions/">All forecasts</Link>}>
          <Jobs items={data.predictions.latest} href={(j) => `/predictions/?id=${j.job_id}`} none="No forecast was calculated yet." />
        </Section>
        <Section title="Reports and investigations" actions={<Link className="text-[14px]" href="/reports/">All reports</Link>}>
          {!data.reports.latest.length ? <p className="caption">None yet. Let the agent investigate a change, or make a report from the map.</p> : <ul className="divide-y divide-line text-[14px]">{data.reports.latest.map((r) => <li key={r.report_id} className="flex items-start justify-between gap-3 py-1.5"><Link href={r.kind === "agent" ? `/agent/?id=${r.report_id}` : "/reports/"}>{r.title}</Link><Status value={r.status} /></li>)}</ul>}
        </Section>
      </div>
    </div>
  );
}

const START = { lon: 40, lat: 22, zoom: 1.4 }, NONE: never[] = [], NOTHING = () => undefined;

function Figure({ label, value, note, href, info }: { label: string; value: string; note: string; href: string; info?: string }) {
  return <div className="px-5 py-4"><dt className="text-[14px] text-ink-2">{label}{info && <Info text={info} />}</dt><dd><Link href={href} className="text-[30px] font-semibold leading-tight text-ink no-underline hover:text-accent">{value}</Link><span className="caption block">{note}</span></dd></div>;
}

/** The pictures are read from the archive only when they come into view. */
function Lead({ e }: { e: FoundEvent }) {
  const box = useRef<HTMLDivElement>(null);
  const [near, setNear] = useState(false);
  useEffect(() => {
    if (!box.current) return;
    const o = new IntersectionObserver((x) => { if (x.some((v) => v.isIntersecting)) { setNear(true); o.disconnect(); } }, { rootMargin: "200px" });
    o.observe(box.current);
    return () => o.disconnect();
  }, []);
  return (
    <div ref={box} className="grid grid-cols-1 gap-6 lg:grid-cols-[minmax(0,620px)_minmax(0,1fr)]">
      <div className="min-h-[360px]">{near && <Pictures id={e.event_id} />}</div>
      <div><p className="flex items-center gap-2 text-[18px] font-semibold"><span aria-hidden className="h-3 w-3 rounded-full" style={{ background: familyColor(e.family) }} />{e.name}</p>
        <dl className="mt-3 max-w-md text-[15px] [&>div]:flex [&>div]:justify-between [&>div]:gap-4 [&>div]:border-b [&>div]:border-line [&>div]:py-2">
          {e.place && <div><dt className="text-ink-2">Place</dt><dd className="text-right">{e.place}</dd></div>}
          <div><dt className="text-ink-2">Changed area</dt><dd className="num">{fmt(e.area_ha, 1)} ha</dd></div>
          <div><dt className="text-ink-2">First seen</dt><dd className="num">{fmtDate(e.first)}</dd></div>
          <div><dt className="text-ink-2">Last seen</dt><dd className="num">{fmtDate(e.last)}</dd></div>
          <div><dt className="text-ink-2">Image dates with the change</dt><dd className="num">{e.dates}</dd></div>
          {e.level && <div><dt className="text-ink-2">Evidence</dt><dd>{LEVEL[e.level]}</dd></div>}
        </dl>
        <p className="mt-3 max-w-md text-[14px] text-ink-2">The satellite shows that the ground changed. It does not show the reason, the owner or a permit.</p>
      </div>
    </div>
  );
}

function Jobs({ items, href, none }: { items: Job[]; href: (j: Job) => string; none: string }) {
  if (!items.length) return <p className="caption">{none}</p>;
  return <ul className="divide-y divide-line text-[14px]">{items.map((j) => <li key={j.job_id} className="flex items-start justify-between gap-3 py-1.5"><span className="min-w-0"><Link href={href(j)}>{j.name || j.job_id}</Link><span className="caption block">{j.status === "running" ? j.message : fmtDateTime(j.finished_at || j.created_at)}</span></span><Status value={j.status} label={j.status === "running" ? `${Math.round(j.progress * 100)} %` : humanize(j.status)} /></li>)}</ul>;
}

function First({ canEdit }: { canEdit: boolean }) {
  return (
    <div className="max-w-2xl"><PageHeader title="Overview" />
      <h2 className="text-[20px] font-semibold">This project is still empty</h2>
      <p className="mt-1 text-[15px] text-ink-2">{canEdit ? "Choose a place on the map and press “Scan the whole area”. GeoPulse reads the free Sentinel satellite images of that place and stores every change it finds here." : "Nobody has analysed an area in this project yet."}</p>
      {canEdit && <div className="mt-4 flex flex-wrap gap-2"><LinkButton href="/" variant="primary">Choose a place on the map</LinkButton><LinkButton href="/new/">Set up an analysis step by step</LinkButton></div>}
    </div>
  );
}
