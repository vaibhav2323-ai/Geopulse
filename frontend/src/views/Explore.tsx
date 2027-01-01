"use client";
import { useSpeed } from "@/lib/prefs";
import dynamic from "next/dynamic";
import { useSearchParams } from "next/navigation";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import Assistant, { MapWish } from "@/components/explore/Assistant";
import Suggestions from "@/components/Suggestions";
import AreaPanel from "@/components/explore/AreaPanel";
import EventPanel from "@/components/explore/EventPanel";
import Sites from "@/components/explore/Sites";
import type { DrawMode, Fit, Prediction, Swipe, View } from "@/components/explore/ExploreMap";
import YearBar from "@/components/explore/YearBar";
import type { BgJob } from "@/components/JobProgress";
import PlaceSearch, { Place } from "@/components/PlaceSearch";
import { Button, ErrorPanel, Loading, Segmented } from "@/components/ui";
import { api, ApiError, apiUrl } from "@/lib/api";
import { takeOver, FAMILIES, Family, filterBody, filterCount, filterQuery, Filters, familyColor, Found, MapPictures, NO_FILTER, PickedArea, PictureFrame, PictureImage, Site, SitesFound, span } from "@/lib/explore";
import { fmt, fmtDate, fmtInt } from "@/lib/format";
import { useCrumb } from "@/lib/crumb";
import { useApi } from "@/lib/hooks";
import { useActivity, Work } from "@/components/Topbar";
import type { Bbox, Geometry, GeometryInfo, Layer } from "@/lib/types";

type PredResult = { layer_base_url: string; result: { roi: { bbox: Bbox; geometry: Geometry }; layers: { built_now: Layer }; horizons: { year: number; built_ha: number; low_ha: number; high_ha: number; tested_horizon: boolean; layers: { likelihood: Layer } }[]; history: { year: number }[] } | null };
type Tool = "none" | "filters" | "dates" | "layers";
// The map library is half of all the code of the website. Loaded by itself, the other pages no longer fetch it along with their link to this page.
const loadMap = () => import("@/components/explore/ExploreMap");
if (typeof window !== "undefined") void loadMap().catch(() => undefined);
const ExploreMap = dynamic(loadMap, { ssr: false, loading: () => <div className="absolute inset-0 flex items-center justify-center text-[13px] text-muted">Loading the map…</div> });

const VIEW = "geopulse.view";
const PANEL = 408, TOOLS_HEIGHT = 130, BAR_HEIGHT = 130;

function savedView() {
  try { const v = JSON.parse(window.localStorage.getItem(VIEW) || ""); if (Number.isFinite(v.lon) && Number.isFinite(v.lat) && Number.isFinite(v.zoom)) return v as { lon: number; lat: number; zoom: number }; } catch { /* first visit */ }
  return null;
}

export default function Explore() {
  const params = useSearchParams();
  const [start] = useState(() => (typeof window === "undefined" ? null : savedView()) || { lon: 40, lat: 22, zoom: 2.1 });
  const [first] = useState(() => (typeof window === "undefined" ? true : !savedView()));
  const [view, setView] = useState<View | null>(null);
  const [filters, setFilters] = useState<Filters>(NO_FILTER);
  const [area, setArea] = useState<PickedArea | null>(null);
  const [event, setEvent] = useState<{ id: string; geometry: Geometry | null } | null>(() => (params.get("event") ? { id: params.get("event")!, geometry: null } : null));
  const [draw, setDraw] = useState<DrawMode>("none");
  const [tool, setTool] = useState<Tool>("none");
  const [basemap, setBasemap] = useState<"map" | "satellite">("map");
  const [fit, setFit] = useState<Fit | null>(null);
  const [pictures, setPictures] = useState<(MapPictures & { from: "event" | "dates" }) | null>(null);
  const [swipe, setSwipe] = useState<Swipe>("swipe");
  const [hideEvents, setHideEvents] = useState(false);
  const [version, setVersion] = useState(0);
  const [pred, setPred] = useState<Shown | null>(null);
  const [error, setError] = useState<ApiError | null>(null);
  const [open, setOpen] = useState(true);
  const [tab, setTab] = useState<"changes" | "assistant">("changes");
  const [hovered, setHovered] = useState<string | null>(null);
  const [boxes, setBoxes] = useState<{ name: string; bbox: Bbox }[]>([]);
  const [wait, setWait] = useState<string | null>(null);
  const key = useRef(0);
  const zoomTo = useCallback((bbox: Bbox) => setFit({ bbox, key: ++key.current }), []);

  // the list and the year counts follow the map (or the chosen area) and the filters
  const [found, setFound] = useState<Found | null>(null);
  const [busy, setBusy] = useState(false);
  const where = area ? { geometry: area.geometry } : view ? (view.zoom < 3 ? {} : { bbox: uncovered(view.bbox, open) }) : null;
  const ask = where ? JSON.stringify({ ...where, ...filterBody(filters), limit: 40 }) : "";
  // counts per year ignore the chosen years, so that the bar always shows what else is there
  const askYears = where ? JSON.stringify({ ...where, ...filterBody({ ...filters, from: null, to: null }), limit: 1 }) : "";
  const [years, setYears] = useState<Found["years"]>([]);
  const calm = useSpeed() === "light" ? 600 : 220;      // how long the map must rest before the lists are asked for
  useEffect(() => {
    if (!ask) return;
    let alive = true;
    const stop = new AbortController(), signal = stop.signal;      // a list that nobody waits for any more is not finished
    const t = setTimeout(() => {
      setBusy(true);
      Promise.all([api<Found>("/api/events/find", { method: "POST", body: ask, signal, headers: { "Content-Type": "application/json" } }), ask === askYears ? null : api<Found>("/api/events/find", { method: "POST", body: askYears, signal, headers: { "Content-Type": "application/json" } })])
        .then(([f, y]) => { if (alive) { setFound(f); setYears((y || f).years); setError(null); } })
        .catch((e: ApiError) => alive && setError(e)).finally(() => alive && setBusy(false));
    }, calm);
    return () => { alive = false; clearTimeout(t); stop.abort(); };
  }, [ask, askYears, version, calm]);

  // the numbered places. While one is open the list stays as it was, so that going back leads to the same list.
  const [mode, setMode] = useState<"top" | "all">("top");
  const [missing, setMissing] = useState<Geometry | null>(null);      // the part of the chosen area that nobody scanned
  const [many, setMany] = useState(10);
  const [sites, setSites] = useState<SitesFound | null>(null);
  const [sitesBusy, setSitesBusy] = useState(false);
  const back = useRef<View | null>(null);
  const askSites = where && mode === "top" ? JSON.stringify({ ...where, ...filterBody(filters), limit: many }) : "";
  const reading = !!event;
  useEffect(() => {
    if (!askSites || reading) return;
    let alive = true;
    const stop = new AbortController();
    const t = setTimeout(() => {
      setSitesBusy(true);
      api<SitesFound>("/api/events/sites", { method: "POST", body: askSites, signal: stop.signal, headers: { "Content-Type": "application/json" } }).then((f) => { if (alive) setSites(f); })
        .catch((e: ApiError) => { if (!alive) return; if (e.code === "saved_copy") setMode("all"); else setError(e); }).finally(() => alive && setSitesBusy(false));
    }, calm);
    return () => { alive = false; clearTimeout(t); stop.abort(); };
  }, [askSites, reading, version, calm]);

  const onView = useCallback((v: View) => { setView(v); window.localStorage.setItem(VIEW, JSON.stringify({ lon: v.lon, lat: v.lat, zoom: v.zoom })); }, []);
  const select = useCallback((id: string | null) => {
    setEvent(id ? { id, geometry: null } : null);
    setPictures((p) => (p?.from === "event" ? null : p));
    if (id) { setOpen(true); setTab("changes"); }
    setHovered(null);
    window.history.replaceState(null, "", id ? `?event=${id}` : window.location.pathname);
  }, []);
  const refresh = useCallback(() => setVersion((v) => v + 1), []);
  const openEvent = (id: string) => { if (!event) back.current = view; select(id); };
  const closeEvent = () => {
    select(null);
    const v = back.current;
    back.current = null;
    if (v) setFit({ bbox: v.bbox, key: ++key.current, at: { lon: v.lon, lat: v.lat, zoom: v.zoom } });
  };

  const pickArea = async (name: string, g: { geometry?: Geometry; bbox?: Bbox }, country = false) => {
    setError(null);
    try {
      const i = await api<GeometryInfo>("/api/geometry/validate", { method: "POST", json: g });
      setArea({ name, geometry: i.geometry, bbox: i.bbox, km2: i.area_km2, country });
      // an area starts with everything that changed there. Filters of an earlier look would hide changes without a word.
      setFilters(NO_FILTER); setMode("all");
      select(null); setOpen(true); setTab("changes"); setBoxes([]); zoomTo(i.bbox);
    } catch (e) { setError(e as ApiError); }
  };
  // on the first visit the map opens where changes are stored
  useEffect(() => {
    const a = takeOver();        // an area handed over by another page
    if (a) { const t = setTimeout(() => pickArea(a.name, { geometry: a.geometry })); return () => clearTimeout(t); }
    if (!first || params.get("event")) return;
    api<Found>("/api/events/find", { method: "POST", json: { limit: 1 } }).then((f) => {
      const e = f.events[0];
      if (e) zoomTo([e.lon - 0.05, e.lat - 0.035, e.lon + 0.05, e.lat + 0.035]);
    }).catch(() => undefined);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const pickRef = useRef(pickArea);
  useEffect(() => { pickRef.current = pickArea; });
  useEffect(() => {        // the search in the top bar chose an area while the map is open
    const f = (e: Event) => { const d = (e as CustomEvent<{ name: string; geometry: Geometry }>).detail; takeOver(); void pickRef.current(d.name, { geometry: d.geometry }); };
    window.addEventListener("geopulse:area", f);
    return () => window.removeEventListener("geopulse:area", f);
  }, []);
  const wanted = params.get("event");
  const [asked, setAsked] = useState(wanted);
  if (wanted !== asked) { setAsked(wanted); if (wanted && wanted !== event?.id) setEvent({ id: wanted, geometry: null }); }
  useCrumb(area?.name);
  const activity = useActivity();
  const scan = activity.data?.running.find((j) => j.kind === "large_area" || j.kind === "investigation");
  const whole = useRef<HTMLDivElement>(null);
  const [full, setFull] = useState(false);
  useEffect(() => { const f = () => setFull(!!document.fullscreenElement); document.addEventListener("fullscreenchange", f); return () => document.removeEventListener("fullscreenchange", f); }, []);

  const onPlace = (p: Place) => pickArea(p.label.split(",")[0].slice(0, 100), p.geometry ? { geometry: p.geometry } : { bbox: p.bbox }, p.kind === "country");
  const onDrawn = async (geometry: Geometry) => {
    setDraw("none");
    const c = (geometry.coordinates as number[][][])[0];
    const lon = c.reduce((s, x) => s + x[0], 0) / c.length, lat = c.reduce((s, x) => s + x[1], 0) / c.length;
    const near = await api<{ place: Place | null }>(`/api/places/reverse?lat=${lat.toFixed(4)}&lon=${lon.toFixed(4)}`).catch(() => null);
    pickArea(near?.place ? `Area near ${near.place.name}` : "Drawn area", { geometry });
  };

  // what the assistant found is shown on the map the same way as if it had been clicked
  const onWish = async (w: MapWish) => {
    setBoxes(w.boxes || []);
    if (w.filters) setFilters((f) => ({ ...f, families: w.filters!.families, from: w.filters!.from, to: w.filters!.to }));
    if (w.area && w.area.bbox.join() !== area?.bbox.join()) { setArea(w.area); setEvent(null); setPictures(null); zoomTo(w.area.bbox); }
    if (w.boxes?.length && !w.area) zoomTo([Math.min(...w.boxes.map((b) => b.bbox[0])), Math.min(...w.boxes.map((b) => b.bbox[1])), Math.max(...w.boxes.map((b) => b.bbox[2])), Math.max(...w.boxes.map((b) => b.bbox[3]))]);
    try {
      if (w.prediction) { setPictures(null); setPred(await loadPrediction(w.prediction.job_id, w.prediction.year)); }
      if (w.event_pictures) {
        const p = w.event_pictures, u = (d: string) => `/api/events/${p.event_id}/image?sensor=${p.sensor}&date=${d}`;
        setPictures({ frame: p.frame, before: { url: u(p.before), date: p.before }, after: { url: u(p.after), date: p.after }, label: "Satellite picture", from: "dates" }); setSwipe("swipe"); zoomTo(p.frame.bbox);
      }
      if (w.compare) {
        setWait("Reading the satellite archive…");
        const { pictures: p } = await loadPictures(w.compare.bbox, w.compare.a, w.compare.b);
        setPred(null); setPictures({ ...p, from: "dates" }); setSwipe("swipe");
      }
    } catch (e) { setError(e as ApiError); } finally { setWait(null); }
  };

  const active = filterCount(filters);
  const toggle = (f: Exclude<Family, "other">) => setFilters((v) => ({ ...v, families: v.families.includes(f) ? v.families.filter((x) => x !== f) : [...v.families, f] }));
  const query = useMemo(() => filterQuery(filters), [filters]);
  const predictions = pred?.layers || [];

  return (
    <div ref={whole} className={`relative w-full overflow-hidden bg-paper ${open ? "md:[--panel:340px] lg:[--panel:408px]" : ""} ${full ? "h-dvh" : "h-[calc(100dvh-100px)] md:h-[calc(100dvh-48px)]"}`}>
      <ExploreMap query={query} version={version} basemap={basemap} draw={draw} onDrawn={onDrawn} onEvent={openEvent} onView={onView} onEmpty={() => setTool("none")} start={start} fit={fit} area={area?.geometry || null} selected={event}
        pictures={pictures} swipe={swipe} predictions={predictions} boxes={boxes} missing={area ? missing : null} panel={open} hideEvents={hideEvents} sites={mode === "top" ? sites?.sites || NO_SITES : null} hovered={hovered} />

      {/* search, kinds and tools */}
      <div className="pointer-events-none absolute inset-x-3 top-3 z-30 flex flex-col gap-2 md:right-[calc(var(--panel,0px)+12px)] md:items-start md:[&>*]:max-w-[min(430px,100%)]">
        <div className="pointer-events-auto rounded-[6px] border border-line-strong bg-paper md:w-full shadow-[0_1px_4px_rgba(22,33,46,.12)]"><PlaceSearch hideLabel label="Search any place on Earth" placeholder="Search a city, village, country or coordinates" onPick={onPlace} /></div>
        <div className={`pointer-events-auto flex items-center gap-1.5 overflow-x-auto [scrollbar-width:none] md:flex-wrap [&>*]:shrink-0 ${open ? "md:!max-w-full" : "md:!max-w-[calc(100%-150px)]"}`}>
          <Segmented label="How many changes to show" value={mode} onChange={setMode} options={[{ key: "top", label: `Top ${many}` }, { key: "all", label: "All changes" }]} />
          <Tab2 on={filters.sure} set={() => setFilters((v) => ({ ...v, sure: !v.sure }))} title="Possible changes have weak evidence. They are drawn as rings.">Hide possible ones</Tab2>
          {FAMILIES.map((f) => { const on = filters.families.length === 0 || filters.families.includes(f.key); return (
            <button key={f.key} aria-pressed={filters.families.includes(f.key)} onClick={() => toggle(f.key)} className={`inline-flex items-center gap-1.5 rounded-full border bg-paper px-2.5 py-1 text-[12.5px] ${filters.families.includes(f.key) ? "border-ink font-semibold text-ink" : "border-line-strong text-ink-2 hover:border-ink"}`}><span aria-hidden className="h-2.5 w-2.5 rounded-full" style={{ background: on ? f.color : "transparent", boxShadow: `inset 0 0 0 1.5px ${f.color}` }} />{f.label}</button>); })}
          <Tab on={tool === "filters"} set={() => setTool(tool === "filters" ? "none" : "filters")}>Filters{active ? ` (${active})` : ""}</Tab>
          <Tab on={tool === "dates"} set={() => setTool(tool === "dates" ? "none" : "dates")}>Compare dates</Tab>
          <Tab on={tool === "layers"} set={() => setTool(tool === "layers" ? "none" : "layers")}>Layers</Tab>
        </div>
        {tool === "filters" && <FilterBox filters={filters} onChange={setFilters} />}
        {tool === "dates" && <DateBox view={view} area={area} onReady={(p) => { setPictures({ ...p, from: "dates" }); setSwipe("swipe"); }} clear={() => setPictures(null)} on={pictures?.from === "dates"} />}
        {tool === "layers" && <LayerBox basemap={basemap} setBasemap={setBasemap} hideEvents={hideEvents} setHideEvents={setHideEvents} pred={pred} setPred={(p) => { setPred(p); if (p) setPictures(null); }} zoomTo={zoomTo} />}
        {scan && <div role="status" className="pointer-events-auto w-full rounded-[6px] border border-line-strong bg-paper px-3 py-2 text-[12.5px] md:w-[430px]"><Work job={scan} /></div>}
        {wait && <div className="pointer-events-none w-fit rounded-[4px] bg-shade px-2.5 py-1 text-[12.5px] text-white" role="status">{wait}</div>}
        {error && <div className="pointer-events-auto rounded-[4px] bg-paper"><ErrorPanel error={error} compact /></div>}
      </div>

      {/* drawing */}
      <div className={`absolute left-3 z-20 flex ${open ? "max-md:hidden" : ""} bottom-[104px] flex-col overflow-hidden rounded-[6px] border border-line-strong bg-paper md:bottom-[116px]`} role="group" aria-label="Choose an area on the map">
        <Draw label="Draw a rectangle" on={draw === "rectangle"} set={() => setDraw(draw === "rectangle" ? "none" : "rectangle")}><rect x="4" y="6" width="16" height="12" /></Draw>
        <Draw label="Draw any shape" on={draw === "polygon"} set={() => setDraw(draw === "polygon" ? "none" : "polygon")}><path d="M5 9 L12 4 L20 10 L16 19 L7 18 Z" /></Draw>
        {typeof document !== "undefined" && document.fullscreenEnabled && <Draw label={full ? "Leave full screen" : "Full screen"} on={full} set={() => { if (full) void document.exitFullscreen(); else void whole.current?.requestFullscreen(); }}><path d="M4 9V4h5M15 4h5v5M20 15v5h-5M9 20H4v-5" /></Draw>}
      </div>

      {/* pictures on the map */}
      {pictures && <div className={`absolute left-1/2 z-20 flex -translate-x-1/2 flex-wrap items-center justify-center gap-2 rounded-[6px] border border-line-strong bg-paper px-2.5 py-1.5 text-[12.5px] max-md:top-[96px] max-md:w-max max-md:max-w-[calc(100%-24px)] md:bottom-[116px] ${open ? "xl:left-[calc(50%-204px)]" : ""}`}>
        <Segmented label="Which picture" value={swipe} onChange={setSwipe} options={[{ key: "before", label: fmtDate(pictures.before.date) }, { key: "swipe", label: "Compare" }, { key: "after", label: fmtDate(pictures.after.date) }]} />
        <button className="text-accent" onClick={() => setPictures(null)}>Remove</button>
      </div>}
      {pred && <div className="absolute left-3 top-[140px] z-10 max-w-[300px] rounded-[4px] border-l-[3px] border-accent bg-paper px-3 py-2 text-[12.5px] shadow-[0_1px_4px_rgba(22,33,46,.12)] max-md:hidden" role="note" hidden={tool !== "none"}><strong>Prediction, not an observation.</strong> Red shows where {pred.name} may be built up by {pred.year}. Grey is built-up land in {pred.from}.{!pred.tested && " This far ahead is untested."} <button className="text-accent" onClick={() => setPred(null)}>Remove</button></div>}

      <div className={`pointer-events-none absolute inset-x-0 bottom-9 z-20 flex justify-center px-3 ${open ? "md:right-[var(--panel)] max-md:hidden" : ""}`}><div className="max-w-full overflow-x-auto"><YearBar years={years} filters={filters} onChange={setFilters} /></div></div>

      {/* side panel */}
      {open ? (
        <aside className="absolute z-30 flex flex-col border-line-strong bg-paper max-md:inset-x-0 max-md:bottom-0 max-md:h-[52%] max-md:border-t md:inset-y-0 md:right-0 md:w-[var(--panel)] md:border-l" aria-label="Details">
          <div className="flex items-stretch border-b border-line pr-2"><div role="tablist" aria-label="Panel" className="flex">
            {([["changes", "Changes"], ["assistant", "Assistant"]] as const).map(([k, l]) => <button key={k} role="tab" aria-selected={tab === k} onClick={() => setTab(k)} className={`-mb-px border-b-2 px-4 py-2.5 text-[14px] ${tab === k ? "border-accent font-semibold text-ink" : "border-transparent text-ink-2 hover:text-accent"}`}>{l}</button>)}</div>
            <button onClick={() => setOpen(false)} className="my-auto ml-auto rounded-[3px] px-2 text-[18px] leading-7 text-muted hover:bg-wash hover:text-ink" aria-label="Close the panel">×</button>
          </div>
          <div className={`min-h-0 flex-1 ${tab === "assistant" ? "" : "hidden"}`}><Assistant area={area} eventId={event?.id || null} view={view && view.zoom > 8 ? view.bbox : null} onWish={onWish} onEvent={select} onChanged={() => setVersion((v) => v + 1)} /></div>
          <div className={`min-h-0 flex-1 overflow-y-auto overscroll-contain ${tab === "changes" ? "" : "hidden"}`}>
            {event ? <EventPanel key={event.id} id={event.id} site={sites?.sites.find((s) => s.event_id === event.id) || null} onReviewed={() => setVersion((v) => v + 1)} onClose={closeEvent} onSelect={select} shown={pictures?.from === "event"}
              onMapPictures={(p) => { setPictures(p ? { ...p, from: "event" } : null); setSwipe("swipe"); if (p) zoomTo(p.frame.bbox); }}
              onLoaded={(id, geometry, bbox) => { setEvent((v) => (v?.id === id ? { id, geometry } : v)); if (bbox && !inside(view, bbox)) zoomTo(grow(bbox)); }} />
              : <>
                {area && <AreaPanel key={`${area.bbox}`} area={area} version={version} onRename={(name) => setArea({ ...area, name })} onClear={() => { setArea(null); setMode("top"); }} onChanged={refresh} onCompare={() => setTool("dates")} onMissing={setMissing} onSelect={openEvent} />}
                {mode === "top" && <Sites found={sites} busy={sitesBusy} area={!!area} filtered={!!query} limit={many} onMore={() => setMany((n) => n + 10)} onSelect={(s: Site) => openEvent(s.event_id)} onHover={setHovered} onAll={() => setMode("all")} onReset={() => setFilters(NO_FILTER)} />}
                {!area && !query && <section className="border-b border-line px-4 pb-1 pt-3"><h2 className="text-[15px] font-semibold">Worth a look</h2><Suggestions limit={3} onLook={(s) => {
                  if (s.action.event_id) return select(s.action.event_id);
                  pickArea(s.action.area!.name, { geometry: s.action.area!.geometry });
                  if (s.action.do === "look") setFilters((f) => ({ ...f, families: s.action.families || [], from: s.action.from ?? null, to: s.action.to ?? null }));
                }} /><a className="mb-2 inline-block text-[12.5px]" href="/monitoring/?tab=suggestions">All suggestions</a></section>}
                {mode === "all" && <List found={found} busy={busy} area={!!area} filtered={!!query} onSelect={openEvent} onReset={() => setFilters(NO_FILTER)} />}
              </>}
          </div>
        </aside>
      ) : <button onClick={() => setOpen(true)} className="absolute right-3 top-[120px] z-20 rounded-[6px] border border-line-strong bg-paper px-3 py-1.5 text-[13px] text-ink md:top-3">{event ? "Show the change" : `${found ? fmtInt(found.total) : ""} changes here`}</button>}
    </div>
  );
}

const NO_SITES: Site[] = [];
/** The part of the map that the panel does not cover. On a phone the panel stands below the map. */
const uncovered = (b: Bbox, panel: boolean): Bbox => {
  const top = b[3] - (b[3] - b[1]) * Math.min(0.3, TOOLS_HEIGHT / window.innerHeight);       // search box and filter buttons lie over the upper edge
  const bottom = b[1] + (b[3] - b[1]) * Math.min(0.3, BAR_HEIGHT / window.innerHeight);      // and the bar with the years over the lower one
  return [b[0], bottom, panel && window.innerWidth >= 768 ? b[0] + (b[2] - b[0]) * Math.max(0.2, 1 - (window.innerWidth < 1024 ? 340 : PANEL) / (window.innerWidth - 104)) : b[2], top];
};
const grow = (b: Bbox): Bbox => { const w = Math.max(b[2] - b[0], 0.006), h = Math.max(b[3] - b[1], 0.006); return [b[0] - w, b[1] - h, b[2] + w, b[3] + h]; };
/** True when the change is already visible and large enough to see, so that the map does not jump. */
const inside = (v: View | null, b: Bbox) => !!v && v.zoom > 12.5 && b[0] > v.bbox[0] && b[2] < v.bbox[0] + (v.bbox[2] - v.bbox[0]) * 0.68 && b[1] > v.bbox[1] && b[3] < v.bbox[3];

function Tab({ on, set, children }: { on: boolean; set: () => void; children: React.ReactNode }) {
  return <button aria-expanded={on} onClick={set} className={`rounded-full border px-2.5 py-1 text-[12.5px] ${on ? "border-accent bg-accent text-on-accent" : "border-line-strong bg-paper text-ink-2 hover:border-ink"}`}>{children}</button>;
}
function Tab2({ on, set, title, children }: { on: boolean; set: () => void; title: string; children: React.ReactNode }) {
  return <button aria-pressed={on} title={title} onClick={set} className={`rounded-full border bg-paper px-2.5 py-1 text-[12.5px] ${on ? "border-ink font-semibold text-ink" : "border-line-strong text-ink-2 hover:border-ink"}`}>{children}</button>;
}
function Draw({ label, on, set, children }: { label: string; on: boolean; set: () => void; children: React.ReactNode }) {
  return <button aria-label={label} title={label} aria-pressed={on} onClick={set} className={`flex h-9 w-9 items-center justify-center border-b border-line last:border-b-0 ${on ? "bg-accent text-on-accent" : "text-ink hover:bg-wash"}`}><svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinejoin="round" aria-hidden>{children}</svg></button>;
}
const Box = ({ children }: { children: React.ReactNode }) => <div className="pointer-events-auto rounded-[6px] border border-line-strong bg-paper p-3.5 shadow-[0_1px_4px_rgba(22,33,46,.12)]">{children}</div>;

function List({ found, busy, area, filtered, onSelect, onReset }: { found: Found | null; busy: boolean; area: boolean; filtered: boolean; onSelect: (id: string) => void; onReset: () => void }) {
  if (!found) return <div className="px-4"><Loading label="Loading changes…" /></div>;
  if (!found.total) return <div className="border-t border-line px-4 py-6 text-[13.5px] text-ink-2"><p className="font-semibold text-ink">No changes {area ? "in this area" : "in this view"}</p><p className="mt-1">{filtered ? "Nothing matches the filters." : area ? "This area has not been scanned yet, or nothing changed there. See above." : "Only analysed areas have changes. Search a place or draw an area, then look for changes there."}</p>{filtered && <Button size="sm" className="mt-3" onClick={onReset}>Remove filters</Button>}</div>;
  return (
    <div className={area ? "border-t border-line" : ""}>
      <div className="px-4 pb-2 pt-3">
        <h2 className="text-[15px] font-semibold">{fmtInt(found.total)} change{found.total === 1 ? "" : "s"} {area ? "in this area" : "in this view"}{busy && <span className="caption ml-2 font-normal">updating…</span>}</h2>
        <p className="caption">{fmtDate(found.first)} to {fmtDate(found.last)}. The most important come first. Rings on the map, and the word “possible” here, mark weak evidence.</p>
      </div>
      <ul className="pb-4">
        {found.events.map((e) => (
          <li key={e.event_id}><button onClick={() => onSelect(e.event_id)} className="grid w-full grid-cols-[10px_1fr_auto] items-baseline gap-2.5 border-t border-line px-4 py-2.5 text-left hover:bg-wash">
            <span aria-hidden className="h-2.5 w-2.5 self-start rounded-full mt-[5px]" style={{ background: familyColor(e.family) }} />
            <span className="min-w-0"><span className="block truncate text-[13.5px] font-medium">{e.name}</span><span className="caption block">{e.place && `${e.place}, `}{fmt(e.area_ha, e.area_ha < 10 ? 1 : 0)} ha, {e.dates > 1 ? `seen over ${span(e.span_days)}` : fmtDate(e.first)}{e.level === "low" ? ", possible" : ""}{e.episodes > 1 ? ", repeated" : ""}{e.review !== "pending" ? `, ${e.review.replace(/_/g, " ")}` : ""}</span></span>
            <span className="num text-[13px] text-ink-2" title="Priority from 0 to 100">{Math.round(e.priority)}</span>
          </button></li>))}
      </ul>
      {found.total > found.events.length && <p className="caption border-t border-line px-4 py-3">The first {found.events.length} of {fmtInt(found.total)}. Zoom in or use the filters to see others.</p>}
    </div>
  );
}

function FilterBox({ filters, onChange }: { filters: Filters; onChange: (f: Filters) => void }) {
  return (
    <Box>
      <label className="block text-[13px]"><span className="flex justify-between"><span>Lowest priority</span><span className="num">{filters.minPriority || "any"}</span></span>
        <input type="range" min={0} max={90} step={10} value={filters.minPriority} onChange={(e) => onChange({ ...filters, minPriority: +e.target.value })} className="mt-1 w-full accent-accent" /></label>
      <div className="mt-2 flex items-center justify-between text-[13px]"><span>Found by at least</span><Segmented label="Number of methods" value={String(filters.minDetectors)} onChange={(v) => onChange({ ...filters, minDetectors: +v })} options={[{ key: "1", label: "1" }, { key: "2", label: "2" }, { key: "3", label: "3 methods" }]} /></div>
      <label className="mt-3 flex items-center gap-2 text-[13px]"><input type="checkbox" checked={filters.repeated} onChange={(e) => onChange({ ...filters, repeated: e.target.checked })} />Only places that changed again after a break</label>
      <button className="mt-3 text-[13px] text-accent" onClick={() => onChange(NO_FILTER)}>Remove all filters</button>
    </Box>
  );
}

const day = (years: number) => { const d = new Date(Date.now() - 86400000 * 3); d.setUTCFullYear(d.getUTCFullYear() - years); return d.toISOString().slice(0, 10); };
type PictureAnswer = { frame: PictureFrame; image: PictureImage };
/** Looks up the clearest images near two dates and waits until both pictures are ready. */
async function loadPictures(box: Bbox, a: string, b: string): Promise<{ pictures: MapPictures; a: PictureImage; b: PictureImage }> {
  const q = (d: string) => `bbox=${box.map((v) => v.toFixed(5)).join(",")}&date=${d}`, u = (d: string) => `/api/map/picture.jpg?${q(d)}`;
  const [x, y] = await Promise.all([a, b].map((d) => api<PictureAnswer>(`/api/map/picture?${q(d)}`)));
  await Promise.all([a, b].map((d) => fetch(apiUrl(u(d))).then((r) => { if (!r.ok) throw new ApiError(r.status, { code: "no_picture", message: "The satellite archive did not answer. Try again in a minute." }); return r.blob(); })));
  return { pictures: { frame: x.frame, before: { url: u(a), date: x.image.date }, after: { url: u(b), date: y.image.date }, label: "Satellite picture" }, a: x.image, b: y.image };
}

type Shown = { layers: Prediction[]; name: string; year: number; from: number; id: string; tested: boolean; years: number[]; bbox: Bbox };
async function loadPrediction(id: string, year?: number): Promise<Shown> {
  const p = await api<PredResult & { name: string | null }>(`/api/predictions/${id}`);
  const h = p.result?.horizons.find((x) => x.year === year) || p.result?.horizons[p.result.horizons.length - 1];
  if (!p.result || !h) throw new ApiError(404, { code: "none", message: "This prediction has no map." });
  const u = (l: Layer) => ({ url: apiUrl(p.layer_base_url + l.file), coordinates: l.coordinates });
  return { id, name: p.name || "this area", year: h.year, from: p.result.history[p.result.history.length - 1].year, layers: [u(p.result.layers.built_now), u(h.layers.likelihood)], tested: h.tested_horizon, years: p.result.horizons.map((x) => x.year), bbox: p.result.roi.bbox };
}

function DateBox({ view, area, onReady, clear, on }: { view: View | null; area: PickedArea | null; onReady: (p: MapPictures) => void; clear: () => void; on: boolean }) {
  const [a, setA] = useState(day(6));
  const [b, setB] = useState(day(0));
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<ApiError | null>(null);
  const [got, setGot] = useState<{ a: PictureImage; b: PictureImage } | null>(null);
  const load = async () => {
    if (!view) return;
    const [w, s, e, n] = view.bbox;
    const visible = window.innerWidth > 760 ? 1 - PANEL / window.innerWidth : 1;      // the panel hides the right part of the map
    const box = area && area.km2 < 3000 ? area.bbox : [w, s, w + (e - w) * visible, n];
    setBusy(true); setErr(null); setGot(null);
    try {
      const r = await loadPictures(box as Bbox, a, b);
      setGot({ a: r.a, b: r.b });
      onReady(r.pictures);
    } catch (e) { setErr(e as ApiError); } finally { setBusy(false); }
  };
  return (
    <Box>
      <p className="text-[13px] text-ink-2">Shows real Sentinel-2 pictures of {area && area.km2 < 3000 ? area.name : "this view"} near two dates. The clearest image within 45 days is used.</p>
      <div className="mt-2.5 grid grid-cols-2 gap-2"><label className="text-[12px]">Earlier<input type="date" className="input mt-0.5" min="2017-01-01" max={b} value={a} onChange={(e) => setA(e.target.value)} /></label><label className="text-[12px]">Later<input type="date" className="input mt-0.5" min={a} max={day(0)} value={b} onChange={(e) => setB(e.target.value)} /></label></div>
      <div className="mt-3 flex items-center gap-2"><Button size="sm" variant="primary" disabled={busy || !a || !b || a >= b} onClick={load}>{busy ? "Reading the archive…" : "Show both"}</Button>{on && <Button size="sm" onClick={() => { clear(); setGot(null); }}>Remove</Button>}</div>
      {busy && <p className="caption mt-2" role="status">This takes about 10 to 20 seconds the first time.</p>}
      {got && on && <p className="caption mt-2">Images from {fmtDate(got.a.date)} ({fmt(got.a.cloud_pct, 0)} % cloud) and {fmtDate(got.b.date)} ({fmt(got.b.cloud_pct, 0)} % cloud).</p>}
      <div className="mt-2"><ErrorPanel error={err} compact /></div>
    </Box>
  );
}

function LayerBox({ basemap, setBasemap, hideEvents, setHideEvents, pred, setPred, zoomTo }: { basemap: "map" | "satellite"; setBasemap: (b: "map" | "satellite") => void; hideEvents: boolean; setHideEvents: (b: boolean) => void; pred: Shown | null; setPred: (p: Shown | null) => void; zoomTo: (b: Bbox) => void }) {
  const list = useApi<BgJob[]>("/api/predictions");
  const ready = list.data?.filter((j) => j.status === "succeeded") || [];
  const [err, setErr] = useState<ApiError | null>(null);
  const show = async (id: string, year?: number) => {
    setErr(null);
    try { const p = await loadPrediction(id, year); if (pred?.id !== id) zoomTo(p.bbox); setPred(p); } catch (e) { setErr(e as ApiError); }
  };
  return (
    <Box>
      <div className="flex items-center justify-between text-[13px]"><span>Background</span><Segmented label="Background" value={basemap} onChange={setBasemap} options={[{ key: "map", label: "Map" }, { key: "satellite", label: "Satellite" }]} /></div>
      <label className="mt-2.5 flex items-center gap-2 text-[13px]"><input type="checkbox" checked={!hideEvents} onChange={(e) => setHideEvents(!e.target.checked)} />Show changes</label>
      <div className="mt-3 border-t border-line pt-2.5"><div className="text-[13px] font-semibold">Predicted built-up land</div>
        {list.data && !ready.length && <p className="caption mt-1">No prediction is ready. Choose an area and use “Predict growth”.</p>}
        <ul className="mt-1.5 max-h-44 space-y-1 overflow-y-auto text-[13px]">{ready.map((j) => <li key={j.job_id}><label className="flex items-center gap-2"><input type="radio" name="prediction" checked={pred?.id === j.job_id} onChange={() => show(j.job_id)} />{j.name}</label>
          {pred?.id === j.job_id && <div className="ml-5 mt-1"><Segmented label="Year" value={String(pred.year)} onChange={(y) => show(j.job_id, +y)} options={pred.years.map((y) => ({ key: String(y), label: String(y) }))} /></div>}</li>)}</ul>
        {pred && <button className="mt-2 text-[13px] text-accent" onClick={() => setPred(null)}>Remove the prediction</button>}
        <ErrorPanel error={err} compact /></div>
    </Box>
  );
}
