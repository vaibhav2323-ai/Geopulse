"use client";
import Link from "@/components/Link";
import { useRouter } from "next/navigation";
import { useEffect, useMemo, useState } from "react";
import { ChevronDown, Layers, Map as MapIcon, Plus, Satellite } from "lucide-react";
import { EventSheet, QueueTable, QueueTabs, Show, Sort, SORTED } from "@/components/Queue";
import StaticMap, { boxOf, Shape } from "@/components/StaticMap";
import { Evidence, KindTable, TemporalChart } from "@/components/Temporal";
import { partsText, Running } from "@/components/Topbar";
import { Button, ErrorPanel, Info, LinkButton, Loading, Status } from "@/components/ui";
import { degrees, KindSign, Pane, Panes, sizeKm, Tool, toolClass, Values } from "@/components/workspace";
import { api } from "@/lib/api";
import { useCanEdit } from "@/lib/auth";
import { AreaOverview, FAMILIES, Family, familyColor, FoundEvent, openOnMap, SitesFound, YearCount } from "@/lib/explore";
import { fmt, fmtDate, fmtDateTime, fmtInt, humanize } from "@/lib/format";
import { useApi, usePoll } from "@/lib/hooks";
import type { Feed, Insight } from "@/lib/insights";
import type { Bbox, Geometry } from "@/lib/types";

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

/** The workspace of one study area: where the changes are, which ones need a look, how they went over the years and where the numbers come from. */
export default function Overview() {
  const canEdit = useCanEdit();
  const router = useRouter();
  const [chosen, setChosen] = useState<string | null>(null);
  const [kinds, setKinds] = useState<Kind[]>([]);
  const [year, setYear] = useState<number | null>(null);
  const all = usePoll<Data>("/api/overview", working, 8000);
  // Without a choice the area with the most changes is shown: two towns far apart make no map together.
  const first = useMemo(() => [...(all.data?.areas || [])].sort((a, b) => b.events - a.events)[0]?.name || "", [all.data?.areas]);
  const region = chosen === ALL ? "" : chosen && all.data?.areas.some((a) => a.name === chosen) ? chosen : first;
  const qs = new URLSearchParams([...(region ? [["region", region]] : []), ...kinds.map((k) => ["family", k]), ...(year ? [["start", `${year}-01-01`], ["end", `${year}-12-31`]] : [])]).toString();
  const some = usePoll<Data>(all.data && qs ? `/api/overview?${qs}` : null, working, 8000);
  const data = qs ? some.data : all.data, error = all.error || some.error, loading = all.loading || some.loading;
  const reload = () => { all.reload(); some.reload(); };
  const run = useApi<{ running: Running[] }>(data?.analyses.open ? "/api/activity" : null);
  const here = data?.areas.find((a) => a.name === region) || null, box = here?.bbox || null;
  const said = useSaid(region, box, kinds, year);

  // the places that need a look: in the table, as numbers on the map, and one of them in the sheet below
  const [show, setShow] = useState<Show>("open");
  const [many, setMany] = useState(12);
  const [sort, setSort] = useState<Sort>("rank");
  const feed = useApi<Feed>(data ? `/api/insights?show=${show}&limit=${many}${qs ? `&${qs}` : ""}` : null);
  const [changed, setChanged] = useState<Record<string, Insight>>({});
  const items = useMemo(() => (feed.data?.items || []).map((i) => changed[i.event_id] || i), [feed.data, changed]);
  const [picked, setPicked] = useState<string | null>(null);
  const sel = items.find((i) => i.event_id === picked) || items[0] || null;

  if (error && !data) return <div className="p-5"><h1 className="mb-4 text-title font-semibold">Overview</h1><ErrorPanel error={error} onRetry={reload} /></div>;
  if (!all.data || !data) return <div className="px-5"><h1 className="sr-only">Overview</h1><Loading label="Counting the stored changes…" /></div>;
  if (!data.areas.length && !data.analyses.latest.length && !data.monitoring.areas) return <First canEdit={canEdit} />;

  const t = data.totals, row = all.data.regions.find((r) => r.name === region), studied = said?.checked.years;
  const narrow = { ...(region && { region }), ...(year && { start: `${year}-01-01`, end: `${year}-12-31` }) };
  const register = (extra: Record<string, string> = {}) => `/events/?${new URLSearchParams({ ...narrow, ...(kinds.length && { family: kinds.join(",") }), ...extra })}`;
  const only = (category: string, extra: Record<string, string> = {}) => `/events/?${new URLSearchParams({ ...narrow, category, ...extra })}`;
  const n = (...c: string[]) => data.categories.filter((x) => c.includes(x.category)).reduce((s, x) => s + x.events, 0);
  const pick = (y: number) => setYear(year === y ? null : y);
  const setRegion = (r: string) => { setChosen(r); setYear(null); setPicked(null); };
  const size = box && sizeKm(box);
  const open = () => (box ? openOnMap({ name: region, bbox: box }, (to) => router.push(to)) : router.push("/"));
  const family = (f: string) => data.categories.filter((c) => c.family === f).reduce((v, c) => v + c.events, 0);
  const sub = (v: number, text: string, href: string) => ({ v, text, href });
  const WATER = "water_increase_signal,water_decrease_signal", ECHO = "radar_backscatter_increase_signal,radar_backscatter_decrease_signal";
  const groups = [
    { name: "Construction", family: "building", v: t.likely_construction + t.possible_construction, href: only("new_construction_signal"), parts: [sub(t.likely_construction, "likely", only("new_construction_signal", { level: "sure" })), sub(t.possible_construction, "possible", only("new_construction_signal", { level: "low" }))] },
    { name: "Vegetation", family: "vegetation", v: n("vegetation_loss_signal", "vegetation_gain_signal"), href: only("vegetation_loss_signal,vegetation_gain_signal"), parts: [sub(n("vegetation_loss_signal"), "lost", only("vegetation_loss_signal")), sub(n("vegetation_gain_signal"), "gained", only("vegetation_gain_signal"))] },
    { name: "Water and radar", family: "water", v: n(...WATER.split(","), ...ECHO.split(",")), href: only(`${WATER},${ECHO}`), parts: [sub(n(...WATER.split(",")), "water", only(WATER)), sub(n(...ECHO.split(",")), "radar", only(ECHO))] },
  ];
  return (
    <div className="mx-auto flex max-w-[1880px] flex-col gap-4 p-4 lg:px-5 2xl:gap-5 2xl:p-6">
      <h1 className="sr-only">Overview</h1>
      <header className="flex flex-wrap items-center justify-between gap-x-8 gap-y-3">
        <div className="min-w-0 max-md:w-full md:flex-1">
          <label className="relative inline-flex max-w-full items-center gap-2 rounded-md hover:text-accent"><span aria-hidden className="truncate text-page font-semibold leading-tight tracking-[-.02em]">{region || "All areas"}</span><ChevronDown aria-hidden className="mt-1 size-5 shrink-0 text-muted" />
            <select aria-label="Area" className="absolute inset-0 cursor-pointer opacity-0" value={region || ALL} onChange={(e) => setRegion(e.target.value)}>{data.areas.map((a) => <option key={a.name} value={a.name}>{a.name}</option>)}<option value={ALL}>All areas</option></select></label>
          <dl className="mt-1 flex flex-wrap gap-x-6 gap-y-1 text-data" aria-label="About this study">
            <Fact name="Period">{studied?.length ? `${studied[0]} to ${studied[studied.length - 1]}` : t.first ? `${t.first.slice(0, 4)} to ${(t.last || "").slice(0, 4)}` : "none"}</Fact>
            {box && size && <><Fact name="Extent">{fmt(size[0], 1)} × {fmt(size[1], 1)} km</Fact><Fact name="Centre" wide>{degrees((box[1] + box[3]) / 2, (box[0] + box[2]) / 2, 3)}</Fact></>}
            <Fact name="Analysed">{row?.analysed_at ? fmtDate(row.analysed_at) : `${t.areas} area${t.areas === 1 ? "" : "s"}`}</Fact>
            <Fact name="Status">{data.analyses.open ? `${data.analyses.open} running` : said ? (said.checked.seen_share >= 0.95 ? "area scanned" : `${Math.round(100 * said.checked.seen_share)} % scanned`) : "no analysis running"}</Fact>
          </dl>
        </div>
        <div className="flex gap-2.5"><Button onClick={open}><MapIcon aria-hidden className="size-[18px]" />Open the map</Button>{canEdit && <LinkButton variant="primary" href="/new/"><Plus aria-hidden className="size-[18px]" />New analysis</LinkButton>}</div>
      </header>
      {error && <ErrorPanel error={error} onRetry={reload} compact />}
      {!!run.data?.running.length && <Link href="/investigations/" className="flex flex-wrap items-baseline gap-x-2 rounded-lg bg-accent-wash px-5 py-3 text-ink no-underline"><strong className="font-semibold">Work in progress.</strong> {run.data.running[0].what}{run.data.running[0].name ? ` ${run.data.running[0].name}` : ""}: {run.data.running[0].tiles ? partsText(run.data.running[0].tiles) : run.data.running[0].message || "waiting"}{run.data.running.length > 1 ? `, and ${run.data.running.length - 1} more` : ""}.</Link>}

      <dl className="grid grid-cols-2 gap-px overflow-hidden rounded-lg border border-line bg-line *:bg-paper max-lg:[&>:first-child]:col-span-2 lg:grid-cols-[1.2fr_1fr_1fr_1fr_1.25fr]" aria-label="What was counted">
        <div className="px-5 py-3.5"><dt className="text-data font-medium text-ink-2">Changes found<Info text={data.note} /></dt><dd className="mt-0.5 flex items-baseline gap-2.5"><Link href={register()} className="num text-[34px] font-semibold leading-none tracking-[-.025em] text-ink no-underline hover:text-accent">{fmtInt(t.events)}</Link><span className="num text-data text-ink-2">{fmtInt(t.area_ha)} ha</span></dd></div>
        {groups.map((g) => <div key={g.name} className="px-5 py-3.5"><dt className="flex items-center gap-2 text-data font-medium text-ink-2"><KindSign family={g.family} />{g.name}</dt><dd className="mt-0.5"><Link href={g.href} className="num text-head font-semibold leading-tight text-ink no-underline hover:text-accent">{fmtInt(g.v)}</Link><span className="block text-note text-muted">{g.parts.map((x, k) => <span key={x.text}>{k ? ", " : ""}<Link href={x.href} className="num text-ink-2 no-underline hover:text-accent">{fmtInt(x.v)} {x.text}</Link></span>)}</span></dd></div>)}
        <div className="px-5 py-3.5"><dt className="text-data font-medium text-ink-2">Waiting for review</dt><dd className="mt-0.5"><Link href={register({ review: "pending", sort: "priority" })} className="num text-head font-semibold leading-tight text-ink no-underline hover:text-accent">{fmtInt(t.waiting_for_review)}</Link><span className="block text-note text-muted"><Link href={register({ review: "confirmed" })} className="num text-ink-2 no-underline hover:text-accent">{fmtInt(t.confirmed)} confirmed by a person</Link></span></dd></div>
      </dl>

      <div role="group" aria-label="Filters" className="flex flex-wrap items-center gap-2">
        <span className="mr-1 text-data font-medium text-ink-2">Show</span>
        {FAMILIES.map((f) => { const on = kinds.includes(f.key); return <button key={f.key} aria-label={f.label} title={`Only ${f.label.toLowerCase()}`} aria-pressed={on} onClick={() => setKinds((v) => (v.includes(f.key) ? v.filter((x) => x !== f.key) : [...v, f.key]))} className={`inline-flex h-9 items-center gap-2 rounded-md border px-3 text-data ${on ? "border-accent bg-accent-wash font-medium text-ink" : "border-line-strong text-ink-2 hover:border-muted hover:text-ink"}`}><KindSign family={f.key} />{f.label}<span className="num text-note text-muted">{fmtInt(family(f.key))}</span></button>; })}
        <label className="ml-2 inline-flex items-center gap-2.5 text-data font-medium text-ink-2">Year<select className="input !h-9 !min-h-9 !w-auto !py-0" value={year || ""} onChange={(e) => setYear(+e.target.value || null)}><option value="">All years</option>{all.data.years.map((y) => <option key={y.year}>{y.year}</option>)}</select></label>
        {(kinds.length > 0 || year) && <button onClick={() => { setKinds([]); setYear(null); }} className={`${toolClass()} !text-accent`}>Clear</button>}
        {loading && <span className="caption px-2" role="status">Counting…</span>}
      </div>

      <Panes className="xl:grid-cols-[minmax(0,1.1fr)_minmax(0,1fr)] min-[1600px]:grid-cols-[minmax(0,1.4fr)_minmax(0,1fr)]">
        <Where data={data} region={region} bbox={box} kinds={kinds} year={year} items={items} selected={sel} onSelect={(i) => setPicked(i.event_id)} />
        <Pane title="Events for review" tools={<QueueTabs value={show} onChange={(s) => { setShow(s); setMany(12); setPicked(null); }} />} body="flex flex-col" className="max-xl:max-h-[640px] xl:h-0 xl:min-h-full">
          {feed.error && <div className="p-5"><ErrorPanel error={feed.error} onRetry={feed.reload} /></div>}
          {!feed.data && !feed.error && <div className="px-5"><Loading label="Ranking the stored changes…" /></div>}
          {feed.data && !items.length && <p className="p-5 text-ink-2">{show === "open" ? "No unreviewed change matches. Scan an area on the map, or remove a filter." : show === "assigned" ? "Nobody asked you to look at a change." : "No change was put aside."}</p>}
          {items.length > 0 && <><div className={`min-h-0 flex-1 overflow-auto ${feed.loading ? "opacity-70" : ""}`}><QueueTable items={items} selected={sel?.event_id || null} onSelect={(i) => setPicked(i.event_id)} sort={sort} onSort={setSort} /></div>
            <div className="flex flex-wrap items-center gap-x-5 gap-y-1 border-t border-line px-5 py-3"><span className="text-note text-muted">{fmtInt(items.length)} of {fmtInt(feed.data?.total || items.length)} places, {SORTED[sort]}</span>{feed.data && feed.data.total > items.length && many < 25 && <button className="ml-auto text-accent" disabled={feed.loading} onClick={() => setMany(25)}>Show 25</button>}<Link href={register({ review: "pending", sort: "priority" })} className={`no-underline ${feed.data && feed.data.total > items.length && many < 25 ? "" : "ml-auto"}`}>Full register</Link></div></>}
        </Pane>
      </Panes>

      {sel && <EventSheet i={sel} onChange={(i) => setChanged((v) => ({ ...v, [i.event_id]: i }))} />}

      <h2 className="pt-2 text-head font-semibold tracking-[-.01em]">Research insights</h2>
      <Panes className="lg:grid-cols-2">
        {said && <Pane title="Findings"><Findings said={said} /></Pane>}
        <Pane title="Changes over the years"><TemporalChart height={230} years={year ? all.data.years.length && !region ? all.data.years : data.years : data.years} picked={year} onPick={pick} /></Pane>
        <Pane title="Kinds of change" body="p-0"><KindTable kinds={data.categories} years={data.years} href={(c) => only(c)} /></Pane>
        {said && <Pane title="Strength of the evidence"><Evidence counts={said.counts} /></Pane>}
      </Panes>

      <h2 className="pt-2 text-head font-semibold tracking-[-.01em]">About this study</h2>
      <Panes className="lg:grid-cols-2">
        {said && <Pane title="Data and method"><Record said={said} data={data} /></Pane>}
        {all.data.areas.length > 1 && <Pane title="Study areas" body="p-0" tools={<Link href="/regions/" className="no-underline">Compare them</Link>}><Areas data={all.data} region={region} onPick={(r) => { setRegion(r); window.scrollTo(0, 0); }} /></Pane>}
        <Pane title="Work in this project" className="lg:col-span-2"><Work data={data} /></Pane>
      </Panes>
    </div>
  );
}

const Fact = ({ name, children, wide }: { name: string; children: React.ReactNode; /** only where there is room */ wide?: boolean }) => <div className={`gap-1.5 whitespace-nowrap ${wide ? "hidden min-[1500px]:flex" : "flex"}`}><dt className="text-muted">{name}</dt><dd className="num">{children}</dd></div>;

/** The places on the ground, with coordinates and a scale. */
function Where({ data, region, bbox, kinds, year, items, selected, onSelect }: { data: Data; region: string; bbox: Bbox | null; kinds: Kind[]; year: number | null; items: Insight[]; selected: Insight | null; onSelect: (i: Insight) => void }) {
  const [base, setBase] = useState<"satellite" | "map">("satellite");
  const [outlines, setOutlines] = useState(true);
  const [sites, setSites] = useState<SitesFound | null>(null);
  const ask = bbox ? JSON.stringify({ geometry: boxShape(bbox), limit: 50, ...(kinds.length && { families: kinds }), ...(year && { start: `${year}-01-01`, end: `${year}-12-31` }) }) : "";
  useEffect(() => { if (!ask) return; let alive = true; api<SitesFound>("/api/events/sites", { method: "POST", body: ask, headers: { "Content-Type": "application/json" } }).then((s) => alive && setSites(s)).catch(() => undefined); return () => { alive = false; }; }, [ask]);
  const view = useMemo<Bbox | null>(() => bbox || (data.areas.length ? boxOf(data.areas.map((a) => a.bbox)) : null), [bbox, data.areas]);
  const shapes = useMemo<Shape[]>(() => (bbox ? [{ geometry: boxShape(bbox), color: "#f2f4f2", dashed: true }, ...(outlines ? (sites?.sites || []).map((s) => ({ geometry: s.outline, color: familyColor(s.family), fill: true })) : []), ...(selected ? [{ geometry: selected.geometry, fill: true, on: true }] : [])] : []), [sites, bbox, outlines, selected]);
  const dots = useMemo(() => (bbox ? [...items].reverse().map((i) => ({ lon: i.lon, lat: i.lat, family: i.family, rank: i.rank, pick: () => onSelect(i), on: i.event_id === selected?.event_id, label: `${i.rank}. ${i.headline}, ${i.where || i.area}` })) : data.spots.map((s) => ({ ...s, label: `${fmtInt(s.n)} ${s.n === 1 ? "change" : "changes"}` }))), [items, bbox, data.spots, onSelect, selected]);
  const drawn = sites?.sites.length || 0;
  return (
    <Pane title="Spatial distribution" note={bbox ? drawn ? `${drawn} of ${fmtInt(sites?.total_sites || drawn)} places outlined` : undefined : "changes added up"} body="relative h-[clamp(440px,calc(100dvh-340px),760px)]" tools={<><Tool icon={Satellite} label="Satellite background" on={base === "satellite"} onClick={() => setBase(base === "map" ? "satellite" : "map")} />{bbox && <Tool icon={Layers} label="Outlines of the changes" on={outlines} onClick={() => setOutlines(!outlines)} />}</>}>
      {view ? <StaticMap frame bbox={view} base={base} shapes={shapes} dots={dots} label={`Map of ${region || "the areas"} with the places that matter most`} maxZoom={15} pad={10} className="h-full" /> : <p className="p-4 text-ink-2">Nothing to show for this choice.</p>}
    </Pane>
  );
}

/** What the server says about an area in words. Counted from the stored changes, not written by a language model. */
function useSaid(region: string, bbox: Bbox | null, kinds: Kind[] = [], year: number | null = null) {
  const key = bbox && region ? JSON.stringify({ geometry: boxShape(bbox), name: region, ...(kinds.length && { families: kinds }), ...(year && { start: `${year}-01-01`, end: `${year}-12-31` }) }) : "";
  const [got, setGot] = useState<{ key: string; said: Said } | null>(null);
  useEffect(() => { if (!key) return; let alive = true; api<Said>("/api/events/overview", { method: "POST", body: key, headers: { "Content-Type": "application/json" } }).then((said) => alive && setGot({ key, said })).catch(() => undefined); return () => { alive = false; }; }, [key]);
  return got && got.key === key ? got.said : null;
}

function Findings({ said: o }: { said: Said }) {
  return <ul className="max-w-[72ch] space-y-3 text-data">
    <li className="text-lead font-semibold leading-snug">{o.headline}</li>
    {o.said.map((x) => <li key={x}>{x}</li>)}
    {o.together.map((x) => <li key={x.text} className="border-t border-line pt-3">{x.text} <span className="text-ink-2">{x.why}</span> <Link href={`/?event=${x.event_ids[0]}`}>Show on the map</Link></li>)}
  </ul>;
}

/** What one has to know before quoting a number. */
function Record({ said: o, data }: { said: Said; data: Data }) {
  const radar = data.categories.some((c) => c.family === "radar"), t = data.totals, y = o.checked.years;
  return <Values rows={[
    ["Satellite data", `Sentinel-2, optical, 10 m per cell${radar ? ". Sentinel-1, radar" : ""}`], ["Images compared", y?.length ? `${y[0]} to ${y[y.length - 1]}, one clear image per year` : "no full scan is stored"], ["Changes dated", t.first ? `${fmtDate(t.first)} to ${fmtDate(t.last)}` : "none"],
    ["Detection", <>Difference of colour indices, building network{radar ? ", radar echo" : ""}. <Link href="/help/">Method</Link></>], ["Coverage", o.checked.text],
    ["Validation", t.confirmed ? `${fmtInt(t.confirmed)} of ${fmtInt(t.events)} changes confirmed by a person. Not checked on the ground.` : "None yet. These are detections, not proven facts."], ["Limits", o.limits],
  ]} />;
}

function Areas({ data, region, onPick }: { data: Data; region: string; onPick: (r: string) => void }) {
  return <><div className="overflow-x-auto"><table className="data"><thead><tr><th>Area</th><th className="!text-right">Changes</th><th className="!text-right">Area, ha</th><th>Newest image</th><th>Analysed</th></tr></thead><tbody>{data.regions.slice(0, 8).map((r) => <tr key={r.name} className={region === r.name ? "picked" : ""}><td><button aria-pressed={region === r.name} className="font-medium hover:text-accent" onClick={() => onPick(r.name)}>{r.name}</button></td><td className="num text-right"><Link href={`/events/?region=${encodeURIComponent(r.name)}`} className="no-underline">{fmtInt(r.events)}</Link></td><td className="num text-right">{fmtInt(r.area_ha)}</td><td className="num whitespace-nowrap">{fmtDate(r.last_observed)}</td><td className="num whitespace-nowrap">{fmtDate(r.analysed_at)}</td></tr>)}</tbody></table></div>
    {data.areas.length > 8 && <p className="border-t border-line px-5 py-3"><Link href="/regions/">All {fmtInt(data.areas.length)} areas</Link></p>}</>;
}

function Work({ data }: { data: Data }) {
  const m = data.monitoring;
  return (
      <div className="grid gap-x-8 gap-y-5 md:grid-cols-2 xl:grid-cols-4">
        <Box title="Analyses" href="/investigations/"><p className="mb-1.5 text-ink-2">{fmtInt(data.analyses.finished)} finished{data.analyses.open ? `, ${data.analyses.open} running or waiting` : ""}{data.analyses.failed ? `, ${data.analyses.failed} failed` : ""}</p>
          <Jobs items={data.analyses.latest.slice(0, 4)} href={(j) => (j.kind === "large_area" ? `/large-areas/?id=${j.job_id}` : `/investigation/?id=${j.job_id}`)} none="No analysis was started yet." /></Box>
        <Box title="Monitoring" href="/monitoring/">{!m.areas ? <p className="text-ink-2">No area is checked regularly yet. Choose one, and alerts arrive by themselves.</p> : <p className="text-ink-2">{m.active} of {m.areas} area{m.areas === 1 ? "" : "s"} active{m.failing ? `, ${m.failing} with a failed check` : ""}. Last check {fmtDateTime(m.last_check_at)}, next {fmtDateTime(m.next_check_at)}.</p>}
          {!!m.alerts.length && <ul className="mt-1.5 divide-y divide-line">{m.alerts.slice(0, 3).map((a) => <li key={a.id} className="py-2">{a.link ? <Link href={a.link}>{a.title}</Link> : a.title}<span className="caption block">{fmtDateTime(a.created_at)}</span></li>)}</ul>}</Box>
        <Box title="Forecasts" href="/predictions/"><Jobs items={data.predictions.latest.slice(0, 4)} href={(j) => `/predictions/?id=${j.job_id}`} none="No forecast was calculated yet. Forecasts are model results, not observations." /></Box>
        <Box title="Reports" href="/reports/">{!data.reports.latest.length ? <p className="text-ink-2">None yet. Make one from the map or from a change.</p> : <ul className="divide-y divide-line">{data.reports.latest.slice(0, 4).map((r) => <li key={r.report_id} className="flex items-start justify-between gap-3 py-2"><Link href={r.kind === "agent" ? `/agent/?id=${r.report_id}` : "/reports/"}>{r.title}</Link><Status value={r.status} /></li>)}</ul>}</Box>
      </div>
  );
}
const Box = ({ title, href, children }: { title: string; href: string; children: React.ReactNode }) => <section className="min-w-0"><h3 className="mb-2 text-body font-semibold"><Link href={href} className="text-ink no-underline hover:text-accent">{title}</Link></h3>{children}</section>;

function Jobs({ items, href, none }: { items: Job[]; href: (j: Job) => string; none: string }) {
  if (!items.length) return <p className="text-ink-2">{none}</p>;
  return <ul className="divide-y divide-line">{items.map((j) => <li key={j.job_id} className="flex items-start justify-between gap-3 py-2"><span className="min-w-0"><Link href={href(j)}>{j.name || j.job_id}</Link><span className="caption block">{j.status === "running" ? j.message : fmtDateTime(j.finished_at || j.created_at)}</span></span><Status value={j.status} label={j.status === "running" ? `${Math.round(j.progress * 100)} %` : humanize(j.status)} /></li>)}</ul>;
}

function First({ canEdit }: { canEdit: boolean }) {
  return (
    <div className="mx-auto max-w-[760px] px-6 py-16"><h1 className="sr-only">Overview</h1>
      <h2 className="text-page font-semibold">This project is still empty</h2>
      <p className="mt-2 max-w-[64ch] text-body text-ink-2">{canEdit ? "Choose a place on the map and press “Scan the whole area”. GeoPulse reads the free Sentinel satellite images of that place and stores every change it finds here." : "Nobody has analysed an area in this project yet."}</p>
      {canEdit && <div className="mt-5 flex flex-wrap gap-2"><LinkButton href="/" variant="primary">Choose a place on the map</LinkButton><LinkButton href="/new/">Set up an analysis step by step</LinkButton></div>}
    </div>
  );
}
