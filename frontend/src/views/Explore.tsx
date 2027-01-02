"use client";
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
import Icon, { IconName } from "@/components/Icon";
import KindChips from "@/components/KindChips";
import PlaceSearch, { Place } from "@/components/PlaceSearch";
import { Button, ErrorPanel, Loading, Segmented } from "@/components/ui";
import { api, ApiError, apiUrl } from "@/lib/api";
import { takeOver, FAMILIES, filterBody, filterCount, filterQuery, Filters, familyColor, Found, MapPictures, NO_FILTER, PickedArea, PictureFrame, PictureImage, Site, SitesFound, span } from "@/lib/explore";
import { fmt, fmtDate, fmtInt } from "@/lib/format";
import { useApi } from "@/lib/hooks";
import type { Bbox, Geometry, GeometryInfo, Layer } from "@/lib/types";

type PredResult = { layer_base_url: string; result: { roi: { bbox: Bbox; geometry: Geometry }; layers: { built_now: Layer }; horizons: { year: number; built_ha: number; low_ha: number; high_ha: number; tested_horizon: boolean; layers: { likelihood: Layer } }[]; history: { year: number }[] } | null };
type Tool = "none" | "filters" | "dates" | "layers";
// The map library is half of all the code of the website. Loaded by itself, the other pages no longer fetch it along with their link to this page.
const loadMap = () => import("@/components/explore/ExploreMap");
if (typeof window !== "undefined") void loadMap().catch(() => undefined);
const ExploreMap = dynamic(loadMap, { ssr: false, loading: () => <div className="absolute inset-0 flex items-center justify-center text-[14px] text-muted">Loading the map…</div> });

const VIEW = "geopulse.view";
const PANEL = 440, TOOLS_HEIGHT = 104, BAR_HEIGHT = 140, LOOK = "geopulse.look";
/** The background a person chose last. The satellite picture is the start, because the product is about the ground. */
const savedLook = (): { basemap: "map" | "satellite"; names: boolean } => { try { return { basemap: "satellite", names: true, ...JSON.parse(window.localStorage.getItem(LOOK) || "{}") }; } catch { return { basemap: "satellite", names: true }; } };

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
  const [look, setLook] = useState(() => (typeof window === "undefined" ? { basemap: "satellite" as const, names: true } : savedLook()));
  const changeLook = (v: Partial<typeof look>) => setLook((o) => { const n = { ...o, ...v }; window.localStorage.setItem(LOOK, JSON.stringify(n)); return n; });
  const [nudge, setNudge] = useState<{ by: number; key: number } | null>(null);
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
  useEffect(() => {
    if (!ask) return;
    let alive = true;
    const t = setTimeout(() => {
      setBusy(true);
      Promise.all([api<Found>("/api/events/find", { method: "POST", body: ask, headers: { "Content-Type": "application/json" } }), ask === askYears ? null : api<Found>("/api/events/find", { method: "POST", body: askYears, headers: { "Content-Type": "application/json" } })])
        .then(([f, y]) => { if (alive) { setFound(f); setYears((y || f).years); setError(null); } })
        .catch((e: ApiError) => alive && setError(e)).finally(() => alive && setBusy(false));
    }, 220);
    return () => { alive = false; clearTimeout(t); };
  }, [ask, askYears, version]);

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
    const t = setTimeout(() => {
      setSitesBusy(true);
      api<SitesFound>("/api/events/sites", { method: "POST", body: askSites, headers: { "Content-Type": "application/json" } }).then((f) => { if (alive) setSites(f); })
        .catch((e: ApiError) => { if (!alive) return; if (e.code === "saved_copy") setMode("all"); else setError(e); }).finally(() => alive && setSitesBusy(false));
    }, 220);
    return () => { alive = false; clearTimeout(t); };
  }, [askSites, reading, version]);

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
    api<{ items: { events: number; bbox: Bbox }[] }>("/api/areas").then(async ({ items }) => {
      const most = items.filter((x) => x.events > 0).sort((x, y) => y.events - x.events)[0];
      if (!most) return;
      const [w, s, e, n] = most.bbox;
      if (Math.max(e - w, n - s) < 0.6) return zoomTo(most.bbox);       // the whole scanned area, not the surroundings of a single change
      const top = (await api<Found>("/api/events/find", { method: "POST", json: { limit: 1, sure: true, bbox: most.bbox } })).events[0];
      zoomTo(top ? [top.lon - 0.05, top.lat - 0.035, top.lon + 0.05, top.lat + 0.035] : most.bbox);
    }).catch(() => undefined);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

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
  const query = useMemo(() => filterQuery(filters), [filters]);
  const predictions = pred?.layers || [];
  const order = mode === "top" ? sites?.sites.map((s) => s.event_id) : found?.events.map((e) => e.event_id);
  const at = event && order ? order.indexOf(event.id) : -1;
  const walk = order && at >= 0 ? { at: at + 1, of: order.length, prev: at > 0 ? () => select(order[at - 1]) : null, next: at < order.length - 1 ? () => select(order[at + 1]) : null } : null;
  const flip = (t: Tool) => setTool((v) => (v === t ? "none" : t));
  const tools = <>
    <button className="chip !h-[42px]" aria-expanded={tool === "filters"} onClick={() => flip("filters")}><Icon name="filter" />Filters{active ? <span className="num tag !bg-accent !px-1.5 !text-white">{active}</span> : ""}</button>
    <button className="chip !h-[42px]" aria-expanded={tool === "dates"} onClick={() => flip("dates")}><Icon name="compare" />Compare dates</button>
    <button className="chip !h-[42px]" aria-expanded={tool === "layers"} onClick={() => flip("layers")}><Icon name="layers" />Layers</button>
  </>;

  return (
    <div className="relative h-[calc(100dvh-52px)] w-full overflow-hidden md:h-dvh">
      <ExploreMap query={query} version={version} basemap={look.basemap} names={look.names} nudge={nudge} draw={draw} onDrawn={onDrawn} onEvent={openEvent} onView={onView} onEmpty={() => setTool("none")} start={start} fit={fit} area={area?.geometry || null} selected={event}
        pictures={pictures} swipe={swipe} predictions={predictions} boxes={boxes} missing={area ? missing : null} panel={open} hideEvents={hideEvents} sites={mode === "top" ? sites?.sites || NO_SITES : null} hovered={hovered} />

      {/* search and tools in the first row, what is shown in the second */}
      <div className={`pointer-events-none absolute left-3 top-3 z-30 flex flex-col gap-2 max-md:right-3 ${open ? "md:right-[504px]" : "md:right-[72px]"}`}>
        <div className="flex items-start gap-2">
          <div className="float pointer-events-auto min-w-0 flex-1 md:max-w-[400px]"><PlaceSearch hideLabel label="Search any place on Earth" placeholder="Search a place or coordinates" onPick={onPlace} /></div>
          <div className="pointer-events-auto flex shrink-0 gap-1.5 max-md:hidden">{tools}</div>
        </div>
        <div className="pointer-events-auto -m-2 flex w-fit max-w-[calc(100%+16px)] items-center gap-1.5 overflow-x-auto p-2 [scrollbar-width:none] [&>*]:shrink-0">
          <div className="float rounded-[9px] p-0"><Segmented label="How many changes to show" value={mode} onChange={setMode} options={[{ key: "top", label: `Top ${many}` }, { key: "all", label: "All changes" }]} /></div>
          <KindChips value={filters.families} onChange={(families) => setFilters((v) => ({ ...v, families }))} />
          <button className="chip" aria-pressed={filters.sure} title="Possible changes have weak evidence. They are drawn as rings." onClick={() => setFilters((v) => ({ ...v, sure: !v.sure }))}>Hide possible ones</button>
          <span className="flex gap-1.5 md:hidden">{tools}</span>
        </div>
        {tool === "filters" && <FilterBox filters={filters} onChange={setFilters} />}
        {tool === "dates" && <DateBox view={view} area={area} onReady={(p) => { setPictures({ ...p, from: "dates" }); setSwipe("swipe"); }} clear={() => setPictures(null)} on={pictures?.from === "dates"} />}
        {tool === "layers" && <LayerBox look={look} setLook={changeLook} hideEvents={hideEvents} setHideEvents={setHideEvents} pred={pred} setPred={(p) => { setPred(p); if (p) setPictures(null); }} zoomTo={zoomTo} />}
        {wait && <div className="pointer-events-none w-fit rounded-[8px] bg-ink px-3 py-1.5 text-[14px] text-white shadow-float" role="status">{wait}</div>}
        {error && <div className="pointer-events-auto rounded-[6px] bg-white"><ErrorPanel error={error} compact /></div>}
      </div>

      {/* zoom and drawing, beside the panel */}
      <div className={`absolute right-3 z-20 flex flex-col gap-2.5 transition-[right] duration-200 ${open ? "max-md:hidden md:right-[452px]" : ""} bottom-[150px] md:bottom-auto md:top-3`}>
        <div className="float flex flex-col overflow-hidden" role="group" aria-label="Zoom">
          <MapTool label="Zoom in" icon="plus" set={() => setNudge({ by: 1, key: ++key.current })} /><MapTool label="Zoom out" icon="minus" set={() => setNudge({ by: -1, key: ++key.current })} />
          {(area || (sites?.sites.length ?? 0) > 1) && <MapTool label={area ? "Show the whole area" : "Show all numbered places"} icon="fit" set={() => zoomTo(area ? area.bbox : around(sites!.sites))} />}
        </div>
        <div className="float flex flex-col overflow-hidden" role="group" aria-label="Choose an area on the map">
          <MapTool label="Draw a rectangle" icon="rectangle" on={draw === "rectangle"} set={() => setDraw(draw === "rectangle" ? "none" : "rectangle")} />
          <MapTool label="Draw any shape" icon="polygon" on={draw === "polygon"} set={() => setDraw(draw === "polygon" ? "none" : "polygon")} />
        </div>
      </div>

      {/* pictures on the map */}
      {pictures && <div className={`absolute left-1/2 z-20 flex -translate-x-1/2 flex-wrap items-center justify-center gap-2 float opens px-2.5 py-1.5 text-[14px] max-md:top-[96px] max-md:w-max max-md:max-w-[calc(100%-24px)] md:bottom-[144px] ${open ? "md:left-[calc(50%-220px)]" : ""}`}>
        <Segmented label="Which picture" value={swipe} onChange={setSwipe} options={[{ key: "before", label: fmtDate(pictures.before.date) }, { key: "swipe", label: "Compare" }, { key: "after", label: fmtDate(pictures.after.date) }]} />
        <button className="text-accent" onClick={() => setPictures(null)}>Remove</button>
      </div>}
      {pred && <div className="absolute left-3 top-[140px] z-10 max-w-[300px] float border-l-[3px] border-accent px-3 py-2 text-[14px] max-md:hidden" role="note" hidden={tool !== "none"}><strong>Prediction, not an observation.</strong> Red shows where {pred.name} may be built up by {pred.year}. Grey is built-up land in {pred.from}.{!pred.tested && " This far ahead is untested."} <button className="text-accent" onClick={() => setPred(null)}>Remove</button></div>}

      <div className={`pointer-events-none absolute inset-x-3 bottom-[38px] z-20 flex justify-center ${open ? "max-md:hidden md:right-[452px]" : ""}`}><div className="w-full max-w-[980px]"><YearBar years={years} filters={filters} onChange={setFilters} /></div></div>

      {/* side panel */}
      {open ? (
        <aside className="slides absolute z-30 flex flex-col border-line bg-white shadow-[-6px_0_24px_rgba(22,33,46,.08)] max-md:inset-x-0 max-md:bottom-0 max-md:h-[52%] max-md:border-t md:inset-y-0 md:right-0 md:w-[440px] md:border-l" aria-label="Details">
          <div className="flex items-stretch border-b border-line pr-2" role="tablist" aria-label="Panel">
            {([["changes", "Changes"], ["assistant", "Assistant"]] as const).map(([k, l]) => <button key={k} role="tab" aria-selected={tab === k} onClick={() => setTab(k)} className={`-mb-px flex items-center gap-2 border-b-2 px-4 py-3 text-[15px] ${tab === k ? "border-accent font-semibold text-ink" : "border-transparent text-ink-2 hover:text-accent"}`}>{l}{k === "changes" && !!found?.total && <span className="num tag !px-1.5">{fmtInt(found.total)}</span>}</button>)}
            <button onClick={() => setOpen(false)} className="my-auto ml-auto flex h-8 w-8 items-center justify-center rounded-[7px] text-muted hover:bg-wash hover:text-ink" aria-label="Close the panel"><Icon name="close" size={17} /></button>
          </div>
          <div className={`min-h-0 flex-1 ${tab === "assistant" ? "" : "hidden"}`}><Assistant years={filters.from ? [filters.from, filters.to || filters.from] : null} area={area} eventId={event?.id || null} view={view && view.zoom > 8 ? view.bbox : null} onWish={onWish} onEvent={select} onChanged={() => setVersion((v) => v + 1)} /></div>
          <div className={`min-h-0 flex-1 overflow-y-auto overscroll-contain ${tab === "changes" ? "" : "hidden"}`}>
            {event ? <EventPanel key={event.id} id={event.id} nav={walk} site={sites?.sites.find((s) => s.event_id === event.id) || null} onReviewed={() => setVersion((v) => v + 1)} onClose={closeEvent} onSelect={select} shown={pictures?.from === "event"}
              onMapPictures={(p) => { setPictures(p ? { ...p, from: "event" } : null); setSwipe("swipe"); if (p) zoomTo(p.frame.bbox); }}
              onLoaded={(id, geometry, bbox) => { setEvent((v) => (v?.id === id ? { id, geometry } : v)); if (bbox && !inside(view, bbox)) zoomTo(grow(bbox)); }} />
              : <>
                {area && <AreaPanel key={`${area.bbox}`} area={area} version={version} onRename={(name) => setArea({ ...area, name })} onClear={() => { setArea(null); setMode("top"); }} onChanged={refresh} onCompare={() => setTool("dates")} onMissing={setMissing} onSelect={openEvent} />}
                {mode === "top" && <Sites found={sites} busy={sitesBusy} area={!!area} filtered={!!query} limit={many} onMore={() => setMany((n) => n + 10)} onSelect={(s: Site) => openEvent(s.event_id)} onHover={setHovered} onAll={() => setMode("all")} onReset={() => setFilters(NO_FILTER)} />}
                {!area && !query && <section className="border-b border-line px-4 pb-1 pt-3"><h2 className="text-[17px] font-semibold">Worth a look</h2><Suggestions limit={3} onLook={(s) => {
                  if (s.action.event_id) return select(s.action.event_id);
                  pickArea(s.action.area!.name, { geometry: s.action.area!.geometry });
                  if (s.action.do === "look") setFilters((f) => ({ ...f, families: s.action.families || [], from: s.action.from ?? null, to: s.action.to ?? null }));
                }} /><a className="mb-2 inline-block text-[13.5px]" href="/monitoring/?tab=suggestions">All suggestions</a></section>}
                {mode === "all" && <List found={found} busy={busy} area={!!area} filtered={!!query} onSelect={openEvent} onReset={() => setFilters(NO_FILTER)} />}
              </>}
          </div>
        </aside>
      ) : <button onClick={() => setOpen(true)} className="chip absolute right-3 top-[120px] z-20 md:right-[64px] md:top-3">{event ? "Show the change" : `${found ? fmtInt(found.total) : ""} changes here`}</button>}
    </div>
  );
}

const NO_SITES: Site[] = [];
/** The part of the map that the panel does not cover. On a phone the panel stands below the map. */
const uncovered = (b: Bbox, panel: boolean): Bbox => {
  const top = b[3] - (b[3] - b[1]) * Math.min(0.3, TOOLS_HEIGHT / window.innerHeight);       // search box and filter buttons lie over the upper edge
  const bottom = b[1] + (b[3] - b[1]) * Math.min(0.3, BAR_HEIGHT / window.innerHeight);      // and the bar with the years over the lower one
  return [b[0], bottom, panel && window.innerWidth >= 768 ? b[0] + (b[2] - b[0]) * Math.max(0.2, 1 - PANEL / (window.innerWidth - 128)) : b[2], top];
};
const grow = (b: Bbox, by = 1): Bbox => { const w = by * Math.max(b[2] - b[0], 0.006), h = by * Math.max(b[3] - b[1], 0.006); return [b[0] - w, b[1] - h, b[2] + w, b[3] + h]; };
/** True when the change is already visible and large enough to see, so that the map does not jump. */
const inside = (v: View | null, b: Bbox) => { if (!v || v.zoom < 13.5) return false; const u = uncovered(v.bbox, true); return b[0] > u[0] && b[2] < u[2] && b[1] > u[1] && b[3] < u[3]; };

function MapTool({ label, icon, on, set }: { label: string; icon: IconName; on?: boolean; set: () => void }) {
  return <button aria-label={label} title={label} aria-pressed={on} onClick={set} className={`flex h-10 w-10 items-center justify-center border-b border-line last:border-b-0 ${on ? "bg-accent text-white" : "text-ink-2 hover:bg-wash hover:text-ink"}`}><Icon name={icon} size={19} /></button>;
}
const around = (s: Site[]): Bbox => grow([Math.min(...s.map((x) => x.lon)), Math.min(...s.map((x) => x.lat)), Math.max(...s.map((x) => x.lon)), Math.max(...s.map((x) => x.lat))], 0.08);
const Box = ({ children }: { children: React.ReactNode }) => <div className="opens pointer-events-auto w-full max-w-[400px] rounded-[10px] bg-white p-4 shadow-open">{children}</div>;

function List({ found, busy, area, filtered, onSelect, onReset }: { found: Found | null; busy: boolean; area: boolean; filtered: boolean; onSelect: (id: string) => void; onReset: () => void }) {
  if (!found) return <div className="px-4"><Loading label="Loading changes…" /></div>;
  if (!found.total) return <div className="border-t border-line px-4 py-6 text-[14.5px] text-ink-2"><p className="font-semibold text-ink">No changes {area ? "in this area" : "in this view"}</p><p className="mt-1">{filtered ? "Nothing matches the filters." : area ? "This area has not been scanned yet, or nothing changed there. See above." : "Only analysed areas have changes. Search a place or draw an area, then look for changes there."}</p>{filtered && <Button size="sm" className="mt-3" onClick={onReset}>Remove filters</Button>}</div>;
  return (
    <div className={area ? "border-t border-line" : ""}>
      <div className="px-4 pb-2 pt-3">
        <h2 className="text-[17px] font-semibold">{fmtInt(found.total)} change{found.total === 1 ? "" : "s"} {area ? "in this area" : "in this view"}{busy && <span className="caption ml-2 font-normal">updating…</span>}</h2>
        <p className="caption">{fmtDate(found.first)} to {fmtDate(found.last)}. The most important come first. Rings on the map, and the word “possible” here, mark weak evidence.</p>
      </div>
      <ul className="pb-4">
        {found.events.map((e) => (
          <li key={e.event_id}><button onClick={() => onSelect(e.event_id)} className="grid w-full grid-cols-[10px_1fr_auto] items-baseline gap-2.5 border-t border-line px-4 py-2.5 text-left hover:bg-wash">
            <span aria-hidden className="h-2.5 w-2.5 self-start rounded-full mt-[5px]" style={{ background: familyColor(e.family) }} />
            <span className="min-w-0"><span className="block truncate text-[14.5px] font-medium">{e.name}</span><span className="caption block">{e.place && `${e.place}, `}{fmt(e.area_ha, e.area_ha < 10 ? 1 : 0)} ha, {e.dates > 1 ? `seen over ${span(e.span_days)}` : fmtDate(e.first)}{e.level === "low" ? ", possible" : ""}{e.episodes > 1 ? ", repeated" : ""}{e.review !== "pending" ? `, ${e.review.replace(/_/g, " ")}` : ""}</span></span>
            <span className="num text-[14px] text-ink-2" title="Priority from 0 to 100">{Math.round(e.priority)}</span>
          </button></li>))}
      </ul>
      {found.total > found.events.length && <p className="caption border-t border-line px-4 py-3">The first {found.events.length} of {fmtInt(found.total)}. Zoom in or use the filters to see others.</p>}
    </div>
  );
}

function FilterBox({ filters, onChange }: { filters: Filters; onChange: (f: Filters) => void }) {
  return (
    <Box>
      <label className="block text-[14px]"><span className="flex justify-between"><span>Lowest priority</span><span className="num">{filters.minPriority || "any"}</span></span>
        <input type="range" min={0} max={90} step={10} value={filters.minPriority} onChange={(e) => onChange({ ...filters, minPriority: +e.target.value })} className="mt-1 w-full accent-[#0e6178]" /></label>
      <div className="mt-2 flex items-center justify-between text-[14px]"><span>Found by at least</span><Segmented label="Number of methods" value={String(filters.minDetectors)} onChange={(v) => onChange({ ...filters, minDetectors: +v })} options={[{ key: "1", label: "1" }, { key: "2", label: "2" }, { key: "3", label: "3 methods" }]} /></div>
      <label className="mt-3 flex items-center gap-2 text-[14px]"><input type="checkbox" checked={filters.repeated} onChange={(e) => onChange({ ...filters, repeated: e.target.checked })} />Only places that changed again after a break</label>
      <button className="mt-3 text-[14px] text-accent" onClick={() => onChange(NO_FILTER)}>Remove all filters</button>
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
      <p className="text-[14px] text-ink-2">Shows real Sentinel-2 pictures of {area && area.km2 < 3000 ? area.name : "this view"} near two dates. The clearest image within 45 days is used.</p>
      <div className="mt-2.5 grid grid-cols-2 gap-2"><label className="text-[13px]">Earlier<input type="date" className="input mt-0.5" min="2017-01-01" max={b} value={a} onChange={(e) => setA(e.target.value)} /></label><label className="text-[13px]">Later<input type="date" className="input mt-0.5" min={a} max={day(0)} value={b} onChange={(e) => setB(e.target.value)} /></label></div>
      <div className="mt-3 flex items-center gap-2"><Button size="sm" variant="primary" disabled={busy || !a || !b || a >= b} onClick={load}>{busy ? "Reading the archive…" : "Show both"}</Button>{on && <Button size="sm" onClick={() => { clear(); setGot(null); }}>Remove</Button>}</div>
      {busy && <p className="caption mt-2" role="status">This takes about 10 to 20 seconds the first time.</p>}
      {got && on && <p className="caption mt-2">Images from {fmtDate(got.a.date)} ({fmt(got.a.cloud_pct, 0)} % cloud) and {fmtDate(got.b.date)} ({fmt(got.b.cloud_pct, 0)} % cloud).</p>}
      <div className="mt-2"><ErrorPanel error={err} compact /></div>
    </Box>
  );
}

type Look = { basemap: "map" | "satellite"; names: boolean };
function LayerBox({ look, setLook, hideEvents, setHideEvents, pred, setPred, zoomTo }: { look: Look; setLook: (v: Partial<Look>) => void; hideEvents: boolean; setHideEvents: (b: boolean) => void; pred: Shown | null; setPred: (p: Shown | null) => void; zoomTo: (b: Bbox) => void }) {
  const list = useApi<BgJob[]>("/api/predictions");
  const ready = list.data?.filter((j) => j.status === "succeeded") || [];
  const [err, setErr] = useState<ApiError | null>(null);
  const show = async (id: string, year?: number) => {
    setErr(null);
    try { const p = await loadPrediction(id, year); if (pred?.id !== id) zoomTo(p.bbox); setPred(p); } catch (e) { setErr(e as ApiError); }
  };
  return (
    <Box>
      <div className="flex items-center justify-between text-[14px]"><span>Background</span><Segmented label="Background" value={look.basemap} onChange={(basemap) => setLook({ basemap })} options={[{ key: "map", label: "Map" }, { key: "satellite", label: "Satellite" }]} /></div>
      {look.basemap === "satellite" && <label className="mt-3 flex items-center gap-2 text-[14px]"><input type="checkbox" checked={look.names} onChange={(e) => setLook({ names: e.target.checked })} />Show place names and borders</label>}
      <label className="mt-2.5 flex items-center gap-2 text-[14px]"><input type="checkbox" checked={!hideEvents} onChange={(e) => setHideEvents(!e.target.checked)} />Show changes</label>
      <div className="mt-3 border-t border-line pt-3"><div className="text-[14px] font-semibold">What the marks mean</div>
        <ul className="mt-2 grid grid-cols-2 gap-x-3 gap-y-1.5 text-[13.5px] text-ink-2">{FAMILIES.map((f) => <li key={f.key} className="flex items-center gap-2"><span aria-hidden className="h-3.5 w-3.5 rounded-[3px] border-[1.6px]" style={{ borderColor: f.color, background: `${f.color}3a` }} />{f.label}</li>)}
          <li className="flex items-center gap-2"><span aria-hidden className="h-3.5 w-3.5 rounded-full bg-[#66717f] shadow-[0_0_0_1.5px_#fff,0_0_0_2.5px_#c9d0d8]" />Some or strong evidence</li><li className="flex items-center gap-2"><span aria-hidden className="h-3.5 w-3.5 rounded-full border-2 border-[#66717f] bg-white" />Possible, weak evidence</li>
          <li className="flex items-center gap-2"><span aria-hidden className="h-3.5 w-3.5 border border-dashed border-[#5b6673] bg-[#5b667355]" />Not scanned yet</li></ul></div>
      <div className="mt-3 border-t border-line pt-3"><div className="text-[14px] font-semibold">Predicted built-up land</div>
        {list.data && !ready.length && <p className="caption mt-1">No prediction is ready. Choose an area and use “Predict growth”.</p>}
        <ul className="mt-1.5 max-h-44 space-y-1 overflow-y-auto text-[14px]">{ready.map((j) => <li key={j.job_id}><label className="flex items-center gap-2"><input type="radio" name="prediction" checked={pred?.id === j.job_id} onChange={() => show(j.job_id)} />{j.name}</label>
          {pred?.id === j.job_id && <div className="ml-5 mt-1"><Segmented label="Year" value={String(pred.year)} onChange={(y) => show(j.job_id, +y)} options={pred.years.map((y) => ({ key: String(y), label: String(y) }))} /></div>}</li>)}</ul>
        {pred && <button className="mt-2 text-[14px] text-accent" onClick={() => setPred(null)}>Remove the prediction</button>}
        <ErrorPanel error={err} compact /></div>
    </Box>
  );
}
