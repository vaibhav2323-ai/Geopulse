"use client";
import { useSpeed } from "@/lib/prefs";
import dynamic from "next/dynamic";
import { useSearchParams } from "next/navigation";
import { Columns2, Layers as LayersIcon, Maximize, Minimize, PanelRight, Pentagon, Ruler, SlidersHorizontal, SquareDashed, X } from "lucide-react";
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
import { BarLine, degrees, KindSign, sizeKm, Tool as Press, toolClass } from "@/components/workspace";
import { api, ApiError, apiUrl } from "@/lib/api";
import { takeOver, FAMILIES, Family, filterBody, familyOf, filterCount, filterQuery, Filters, Found, MapPictures, NO_FILTER, PickedArea, PictureFrame, PictureImage, Site, SitesFound, span } from "@/lib/explore";
import { fmt, fmtDate, fmtInt } from "@/lib/format";
import { useCrumb } from "@/lib/crumb";
import { useApi } from "@/lib/hooks";
import { useActivity, Work } from "@/components/Topbar";
import type { Bbox, Geometry, GeometryInfo, Layer } from "@/lib/types";

type PredResult = { layer_base_url: string; result: { roi: { bbox: Bbox; geometry: Geometry }; layers: { built_now: Layer }; horizons: { year: number; built_ha: number; low_ha: number; high_ha: number; tested_horizon: boolean; layers: { likelihood: Layer } }[]; history: { year: number }[] } | null };
type Tool = "none" | "filters" | "dates";
// The map library is half of all the code of the website. Loaded by itself, the other pages no longer fetch it along with their link to this page.
const loadMap = () => import("@/components/explore/ExploreMap");
if (typeof window !== "undefined") void loadMap().catch(() => undefined);
const ExploreMap = dynamic(loadMap, { ssr: false, loading: () => <div className="absolute inset-0 flex items-center justify-center text-note text-muted">Loading the map…</div> });

const VIEW = "geopulse.view";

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
  const [basemap, setBasemap] = useState<"map" | "satellite" | null>(null);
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
  const where = area ? { geometry: area.geometry } : view ? (view.zoom < 3 ? {} : { bbox: view.bbox }) : null;
  const ask = where ? JSON.stringify({ ...where, ...filterBody(filters), limit: 40 }) : "";
  // counts per year ignore the chosen years, so that the bar always shows what else is there
  const askYears = where ? JSON.stringify({ ...where, ...filterBody({ ...filters, from: null, to: null }), limit: 1 }) : "";
  const [years, setYears] = useState<Found["years"]>([]);
  const light = useSpeed() === "light", calm = light ? 600 : 220;      // how long the map must rest before the lists are asked for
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
  const ground = basemap || (light ? "map" : "satellite");      // the satellite picture is what the changes were found in. A weak computer starts with the lighter map.
  const [dock, setDock] = useState(() => typeof window !== "undefined" && window.innerWidth >= 1280);      // the list of layers on the left
  const [strength, setStrength] = useState(0.3);      // how strong the areas are filled
  const pointer = useRef<HTMLSpanElement>(null);
  // written past React, because the pointer moves many times a second
  const onPointer = useCallback((p: { lon: number; lat: number } | null) => { if (pointer.current) pointer.current.textContent = p ? degrees(p.lat, p.lon, 5) : "Point at the map"; }, []);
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

  const canFull = typeof document !== "undefined" && document.fullscreenEnabled;
  const layers = <LayerList sites={mode === "top" && !event ? sites : null} found={found} filters={filters} toggle={toggle} basemap={ground} setBasemap={setBasemap} hideEvents={hideEvents} setHideEvents={setHideEvents} strength={strength} setStrength={setStrength} pred={pred} setPred={(p) => { setPred(p); if (p) setPictures(null); }} zoomTo={zoomTo} unscanned={!!area && !!missing}
    top={<><Segmented label="How many changes to show" value={mode} onChange={setMode} options={[{ key: "top", label: `Top ${many}` }, { key: "all", label: "All changes" }]} /><button aria-pressed={filters.sure} title="Possible changes have weak evidence. They are drawn as rings." onClick={() => setFilters((v) => ({ ...v, sure: !v.sure }))} className={`${toolClass(filters.sure)} -ml-0.5`}>Hide possible ones</button></>} />;
  return (
    <div ref={whole} className={`flex w-full flex-col overflow-hidden bg-paper ${full ? "h-dvh" : "h-[calc(100dvh-112px)] md:h-[calc(100dvh-56px)]"}`}>
      {/* tools */}
      <div role="group" aria-label="Map tools" className="relative z-40 flex shrink-0 flex-wrap items-center gap-1 border-b border-line bg-paper px-3 py-2">
        <div className="w-full md:w-[300px] xl:w-[380px] md:[&_input]:!h-9 md:[&_input]:!min-h-9 md:[&_input]:!py-0"><PlaceSearch hideLabel label="Search any place on Earth" placeholder="Search a city, village, country or coordinates" onPick={onPlace} /></div>
        <span className="hidden md:contents"><BarLine /></span>
        <Press icon={LayersIcon} label="Layers" menu on={dock} onClick={() => setDock(!dock)}><span className="max-lg:hidden">Layers</span><span className="sr-only lg:hidden">Layers</span></Press>
        <Press icon={SlidersHorizontal} label="Filters" menu on={tool === "filters"} onClick={() => setTool(tool === "filters" ? "none" : "filters")}>Filters{active ? ` (${active})` : ""}</Press>
        <Press icon={Columns2} label="Compare dates" menu on={tool === "dates"} onClick={() => setTool(tool === "dates" ? "none" : "dates")}><span className="max-sm:hidden">Compare dates</span><span className="sr-only sm:hidden">Compare dates</span></Press>
        <BarLine />
        <span role="group" aria-label="Draw and measure" className="contents">
          <Press icon={SquareDashed} label="Draw a rectangle" title="Draw a rectangle, to study this area" on={draw === "rectangle"} onClick={() => setDraw(draw === "rectangle" ? "none" : "rectangle")} />
          <Press icon={Pentagon} label="Draw any shape" title="Draw any shape, to study this area" on={draw === "polygon"} onClick={() => setDraw(draw === "polygon" ? "none" : "polygon")} />
          <Press icon={Ruler} label="Measure" title="Measure distance and area" on={draw === "measure"} onClick={() => setDraw(draw === "measure" ? "none" : "measure")} />
        </span>
        <span className="ml-auto flex gap-1">{canFull && <span className="max-sm:hidden"><Press icon={full ? Minimize : Maximize} label={full ? "Leave full screen" : "Full screen"} on={full} onClick={() => { if (full) void document.exitFullscreen(); else void whole.current?.requestFullscreen(); }} /></span>}<Press icon={PanelRight} label={open ? "Close the panel" : "Open the panel"} on={open} onClick={() => setOpen(!open)} /></span>
      </div>

      <div className="relative flex min-h-0 flex-1 max-md:flex-col">
        {dock && <section aria-label="Layers" className="z-30 flex w-[240px] shrink-0 min-[1500px]:w-[272px] flex-col overflow-y-auto border-r border-line bg-paper max-lg:absolute max-lg:inset-y-0 max-lg:left-0 max-lg:shadow-[0_0_24px_rgba(0,0,0,.35)] max-md:w-full"><div className="flex min-h-9 items-center justify-between border-b border-line bg-bar pl-3 pr-1 lg:hidden"><h2 className="text-data font-semibold">Layers</h2><Press icon={X} label="Close the layers" onClick={() => setDock(false)} /></div>{layers}</section>}

        <div className="flex min-h-0 min-w-0 flex-1 flex-col">
          <div className="relative min-h-0 flex-1 overflow-hidden">
            <ExploreMap query={query} version={version} basemap={ground} draw={draw} onDrawn={onDrawn} onMeasureEnd={() => setDraw("none")} onPointer={onPointer} onEvent={openEvent} onView={onView} onEmpty={() => setTool("none")} start={start} fit={fit} area={area?.geometry || null} selected={event}
              pictures={pictures} swipe={swipe} predictions={predictions} boxes={boxes} missing={area ? missing : null} hideEvents={hideEvents} strength={strength} sites={mode === "top" ? sites?.sites || NO_SITES : null} hovered={hovered} />
            <div className="pointer-events-none absolute left-2 top-2 z-30 flex w-[min(400px,calc(100%-16px))] flex-col items-start gap-2">
              {tool === "filters" && <FilterBox filters={filters} onChange={setFilters} />}
              {tool === "dates" && <DateBox view={view} area={area} onReady={(p) => { setPictures({ ...p, from: "dates" }); setSwipe("swipe"); }} clear={() => setPictures(null)} on={pictures?.from === "dates"} />}
              {scan && <div role="status" className="pop pointer-events-auto w-full px-3 py-2 text-note"><Work job={scan} /></div>}
              {wait && <div className="pop px-3 py-1.5 text-note" role="status">{wait}</div>}
              {error && <div className="pointer-events-auto rounded-md bg-paper"><ErrorPanel error={error} compact /></div>}
              {pred && tool === "none" && <div className="pop pointer-events-auto px-3 py-2 text-note" role="note"><strong>Prediction, not an observation.</strong> Red shows where {pred.name} may be built up by {pred.year}. Grey is built-up land in {pred.from}.{!pred.tested && " This far ahead is untested."} <button className="text-accent" onClick={() => setPred(null)}>Remove</button></div>}
            </div>
            {pictures && <div className="pop absolute bottom-10 left-1/2 z-20 flex w-max max-w-[calc(100%-16px)] -translate-x-1/2 flex-wrap items-center justify-center gap-2 px-2 py-1.5 text-note">
              <Segmented label="Which picture" value={swipe} onChange={setSwipe} options={[{ key: "before", label: fmtDate(pictures.before.date) }, { key: "swipe", label: "Compare" }, { key: "after", label: fmtDate(pictures.after.date) }]} />
              <button className="text-accent" onClick={() => setPictures(null)}>Remove</button>
            </div>}
          </div>
          <div className={`shrink-0 border-t border-line bg-paper ${open ? "max-md:hidden" : ""}`}><YearBar years={years} filters={filters} onChange={setFilters} /></div>
          <div className="num flex h-9 shrink-0 items-center gap-x-6 overflow-hidden whitespace-nowrap border-t border-line bg-bar px-4 text-note text-ink-2 max-md:hidden">
            <span ref={pointer} className="min-w-[186px]">Point at the map</span>{view && <span>View {across(view.bbox)}</span>}{view && <span className="max-xl:hidden">Zoom {view.zoom.toFixed(1)}</span>}<span className="max-[1500px]:hidden">WGS 84 (EPSG:4326)</span>{found && <span className="ml-auto">{busy ? "Updating…" : `${fmtInt(found.total)} ${found.total === 1 ? "change" : "changes"}, ${fmt(found.area_ha, found.area_ha < 10 ? 1 : 0)} ha`}</span>}
          </div>
        </div>

      {/* what was found, and the place that is selected */}
      {open && (
        <aside className="z-20 flex shrink-0 flex-col border-line bg-paper max-md:h-[52%] max-md:border-t md:w-[340px] md:border-l lg:w-[360px] min-[1500px]:w-[392px] min-[1700px]:w-[440px]" aria-label="Details">
          <div className="flex items-stretch border-b border-line pr-2"><div role="tablist" aria-label="Panel" className="flex">
            {([["changes", "Changes"], ["assistant", "Assistant"]] as const).map(([k, l]) => <button key={k} role="tab" aria-selected={tab === k} onClick={() => setTab(k)} className={`-mb-px border-b-2 px-5 py-3 text-body ${tab === k ? "border-accent font-semibold text-ink" : "border-transparent text-ink-2 hover:text-accent"}`}>{l}</button>)}</div>
          </div>
          <div className={`min-h-0 flex-1 ${tab === "assistant" ? "" : "hidden"}`}><Assistant area={area} eventId={event?.id || null} view={view && view.zoom > 8 ? view.bbox : null} onWish={onWish} onEvent={select} onChanged={() => setVersion((v) => v + 1)} /></div>
          <div className={`min-h-0 flex-1 overflow-y-auto overscroll-contain ${tab === "changes" ? "" : "hidden"}`}>
            {event ? <EventPanel key={event.id} id={event.id} site={sites?.sites.find((s) => s.event_id === event.id) || null} onReviewed={() => setVersion((v) => v + 1)} onClose={closeEvent} onSelect={select} shown={pictures?.from === "event"}
              onMapPictures={(p) => { setPictures(p ? { ...p, from: "event" } : null); setSwipe("swipe"); if (p) zoomTo(p.frame.bbox); }}
              onLoaded={(id, geometry, bbox) => { setEvent((v) => (v?.id === id ? { id, geometry } : v)); if (bbox && !inside(view, bbox)) zoomTo(grow(bbox)); }} />
              : <>
                {area && <AreaPanel key={`${area.bbox}`} area={area} version={version} onRename={(name) => setArea({ ...area, name })} onClear={() => { setArea(null); setMode("top"); }} onChanged={refresh} onCompare={() => setTool("dates")} onMissing={setMissing} onSelect={openEvent} />}
                {mode === "top" && <Sites found={sites} busy={sitesBusy} area={!!area} filtered={!!query} limit={many} onMore={() => setMany((n) => n + 10)} onSelect={(s: Site) => openEvent(s.event_id)} onHover={setHovered} onAll={() => setMode("all")} onReset={() => setFilters(NO_FILTER)} />}
                {!area && !query && <section className="border-b border-line px-5 pb-2 pt-5"><h2 className="text-lead font-semibold">Worth a look</h2><Suggestions limit={3} onLook={(s) => {
                  if (s.action.event_id) return select(s.action.event_id);
                  pickArea(s.action.area!.name, { geometry: s.action.area!.geometry });
                  if (s.action.do === "look") setFilters((f) => ({ ...f, families: s.action.families || [], from: s.action.from ?? null, to: s.action.to ?? null }));
                }} /><a className="mb-2 inline-block text-note" href="/monitoring/?tab=suggestions">All suggestions</a></section>}
                {mode === "all" && <List found={found} busy={busy} area={!!area} filtered={!!query} onSelect={openEvent} onReset={() => setFilters(NO_FILTER)} />}
              </>}
          </div>
        </aside>
      )}
      </div>
    </div>
  );
}

const NO_SITES: Site[] = [];
const across = (b: Bbox) => { const [w, h] = sizeKm(b), n = (v: number) => fmt(v, v < 20 ? 1 : 0); return `${n(w)} × ${n(h)} km`; };
const grow = (b: Bbox): Bbox => { const w = Math.max(b[2] - b[0], 0.006), h = Math.max(b[3] - b[1], 0.006); return [b[0] - w, b[1] - h, b[2] + w, b[3] + h]; };
/** True when the change is already visible and large enough to see, so that the map does not jump. */
const inside = (v: View | null, b: Bbox) => !!v && v.zoom > 13.5 && b[0] > v.bbox[0] && b[2] < v.bbox[2] && b[1] > v.bbox[1] && b[3] < v.bbox[3];

const Box = ({ children }: { children: React.ReactNode }) => <div className="pointer-events-auto pop w-full p-3.5">{children}</div>;

function List({ found, busy, area, filtered, onSelect, onReset }: { found: Found | null; busy: boolean; area: boolean; filtered: boolean; onSelect: (id: string) => void; onReset: () => void }) {
  if (!found) return <div className="px-4"><Loading label="Loading changes…" /></div>;
  if (!found.total) return <div className="border-t border-line px-4 py-6 text-data text-ink-2"><p className="font-semibold text-ink">No changes {area ? "in this area" : "in this view"}</p><p className="mt-1">{filtered ? "Nothing matches the filters." : area ? "This area has not been scanned yet, or nothing changed there. See above." : "Only analysed areas have changes. Search a place or draw an area, then look for changes there."}</p>{filtered && <Button size="sm" className="mt-3" onClick={onReset}>Remove filters</Button>}</div>;
  return (
    <div className={area ? "border-t border-line" : ""}>
      <div className="px-5 pb-3 pt-5">
        <h2 className="text-lead font-semibold">{fmtInt(found.total)} change{found.total === 1 ? "" : "s"} {area ? "in this area" : "in this view"}{busy && <span className="caption ml-2 font-normal">updating…</span>}</h2>
        <p className="caption">{fmtDate(found.first)} to {fmtDate(found.last)}. The most important come first. Rings on the map, and the word “possible” here, mark weak evidence.</p>
      </div>
      <ul className="pb-4">
        {found.events.map((e) => (
          <li key={e.event_id}><button onClick={() => onSelect(e.event_id)} className="grid w-full grid-cols-[10px_1fr_auto] items-baseline gap-2.5 border-t border-line px-5 py-3 text-left hover:bg-wash">
            <KindSign family={e.family} className="mt-[6px]" />
            <span className="min-w-0"><span className="block truncate text-data font-medium">{e.name}</span><span className="caption block">{e.place && `${e.place}, `}{fmt(e.area_ha, e.area_ha < 10 ? 1 : 0)} ha, {e.dates > 1 ? `seen over ${span(e.span_days)}` : fmtDate(e.first)}{e.level === "low" ? ", possible" : ""}{e.episodes > 1 ? ", repeated" : ""}{e.review !== "pending" ? `, ${e.review.replace(/_/g, " ")}` : ""}</span></span>
            <span className="num text-note text-ink-2" title="Priority from 0 to 100">{Math.round(e.priority)}</span>
          </button></li>))}
      </ul>
      {found.total > found.events.length && <p className="caption border-t border-line px-4 py-3">The first {found.events.length} of {fmtInt(found.total)}. Zoom in or use the filters to see others.</p>}
    </div>
  );
}

function FilterBox({ filters, onChange }: { filters: Filters; onChange: (f: Filters) => void }) {
  return (
    <Box>
      <label className="block text-note"><span className="flex justify-between"><span>Lowest priority</span><span className="num">{filters.minPriority || "any"}</span></span>
        <input type="range" min={0} max={90} step={10} value={filters.minPriority} onChange={(e) => onChange({ ...filters, minPriority: +e.target.value })} className="mt-1 w-full accent-accent" /></label>
      <div className="mt-2 flex items-center justify-between text-note"><span>Found by at least</span><Segmented label="Number of methods" value={String(filters.minDetectors)} onChange={(v) => onChange({ ...filters, minDetectors: +v })} options={[{ key: "1", label: "1" }, { key: "2", label: "2" }, { key: "3", label: "3 methods" }]} /></div>
      <label className="mt-3 flex items-center gap-2 text-note"><input type="checkbox" checked={filters.repeated} onChange={(e) => onChange({ ...filters, repeated: e.target.checked })} />Only places that changed again after a break</label>
      <button className="mt-3 text-note text-accent" onClick={() => onChange(NO_FILTER)}>Remove all filters</button>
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
    const box = area && area.km2 < 3000 ? area.bbox : [w, s, e, n];
    setBusy(true); setErr(null); setGot(null);
    try {
      const r = await loadPictures(box as Bbox, a, b);
      setGot({ a: r.a, b: r.b });
      onReady(r.pictures);
    } catch (e) { setErr(e as ApiError); } finally { setBusy(false); }
  };
  return (
    <Box>
      <p className="text-note text-ink-2">Shows real Sentinel-2 pictures of {area && area.km2 < 3000 ? area.name : "this view"} near two dates. The clearest image within 45 days is used.</p>
      <div className="mt-2.5 grid grid-cols-2 gap-2"><label className="text-note">Earlier<input type="date" className="input mt-0.5" min="2017-01-01" max={b} value={a} onChange={(e) => setA(e.target.value)} /></label><label className="text-note">Later<input type="date" className="input mt-0.5" min={a} max={day(0)} value={b} onChange={(e) => setB(e.target.value)} /></label></div>
      <div className="mt-3 flex items-center gap-2"><Button size="sm" variant="primary" disabled={busy || !a || !b || a >= b} onClick={load}>{busy ? "Reading the archive…" : "Show both"}</Button>{on && <Button size="sm" onClick={() => { clear(); setGot(null); }}>Remove</Button>}</div>
      {busy && <p className="caption mt-2" role="status">This takes about 10 to 20 seconds the first time.</p>}
      {got && on && <p className="caption mt-2">Images from {fmtDate(got.a.date)} ({fmt(got.a.cloud_pct, 0)} % cloud) and {fmtDate(got.b.date)} ({fmt(got.b.cloud_pct, 0)} % cloud).</p>}
      <div className="mt-2"><ErrorPanel error={err} compact /></div>
    </Box>
  );
}

const Group = ({ title, children }: { title: string; children: React.ReactNode }) => <div className="border-b border-line px-4 py-4 last:border-b-0"><h3 className="mb-2.5 text-data font-semibold">{title}</h3>{children}</div>;
const KEY: [string, React.ReactNode][] = [
  ["More than one sign", <rect key="a" x="2" y="2" width="22" height="12" rx="1" fill="currentColor" fillOpacity=".3" stroke="currentColor" strokeWidth="2" />],
  ["One weak sign, possible", <rect key="b" x="2" y="2" width="22" height="12" rx="1" fill="currentColor" fillOpacity=".15" stroke="currentColor" strokeWidth="2" strokeDasharray="4 2.5" />],
  ["Selected place", <rect key="c" x="2" y="2" width="22" height="12" rx="1" fill="none" stroke="var(--color-pick)" strokeWidth="2.6" />],
  ["Number by importance", <g key="d"><circle cx="13" cy="8" r="7.5" fill="currentColor" /><text x="13" y="12" textAnchor="middle" fontSize="11" fontWeight="700" fill="var(--color-paper)">1</text></g>],
];

/** Everything that can lie on the map, what it means and how to switch it on. */
function LayerList({ sites, found, filters, toggle, top, basemap, setBasemap, hideEvents, setHideEvents, strength, setStrength, pred, setPred, zoomTo, unscanned }: { sites: SitesFound | null; found: Found | null; filters: Filters; toggle: (f: Exclude<Family, "other">) => void; top: React.ReactNode; basemap: "map" | "satellite"; setBasemap: (b: "map" | "satellite") => void; hideEvents: boolean; setHideEvents: (b: boolean) => void; strength: number; setStrength: (n: number) => void; pred: Shown | null; setPred: (p: Shown | null) => void; zoomTo: (b: Bbox) => void; unscanned: boolean }) {
  const count = (f: string) => (sites ? sites.kinds.filter((k) => k.family === f).reduce((n, k) => n + k.sites, 0) : (found?.by_category || []).reduce((n, c) => n + (familyOf(c.category) === f ? c.events : 0), 0));
  const list = useApi<BgJob[]>("/api/predictions");
  const ready = list.data?.filter((j) => j.status === "succeeded") || [];
  const [err, setErr] = useState<ApiError | null>(null);
  const show = async (id: string, year?: number) => {
    setErr(null);
    try { const p = await loadPrediction(id, year); if (pred?.id !== id) zoomTo(p.bbox); setPred(p); } catch (e) { setErr(e as ApiError); }
  };
  return (
    <div className="text-data">
      <Group title="Changes">
        <label className="mb-3 flex items-center gap-2.5 text-body"><input type="checkbox" className="size-4 accent-accent" checked={!hideEvents} onChange={(e) => setHideEvents(!e.target.checked)} />Show changes</label>
        <div className="flex flex-wrap gap-2">{top}</div>
        <label className="mt-3 block"><span className="flex justify-between text-ink-2"><span>Fill of the areas</span><span className="num">{Math.round(strength * 100)} %</span></span><input type="range" min={0} max={0.8} step={0.05} value={strength} disabled={hideEvents} onChange={(e) => setStrength(+e.target.value)} className="mt-1.5 w-full accent-accent" /></label>
      </Group>
      <Group title={sites ? "Places by kind" : "Changes by kind"}>
        <ul className="-mx-2">{FAMILIES.map((f) => { const on = filters.families.includes(f.key); return <li key={f.key}><button aria-pressed={on} aria-label={f.label} title={on ? "Show the other kinds too" : `Show only ${f.label.toLowerCase()}`} onClick={() => toggle(f.key)} className={`flex h-10 w-full items-center gap-3 rounded-md px-2 text-left text-body ${on ? "bg-accent-wash font-medium text-ink" : "hover:bg-wash"} ${filters.families.length && !on ? "opacity-50" : ""}`}><KindSign family={f.key} size={14} /><span className="flex-1">{f.label}</span><span className="num text-ink-2">{fmtInt(count(f.key))}</span></button></li>; })}</ul>
      </Group>
      <Group title="Background"><Segmented label="Background" value={basemap} onChange={setBasemap} options={[{ key: "satellite", label: "Satellite" }, { key: "map", label: "Street map" }]} /></Group>
      <Group title="Legend"><ul className="space-y-2.5">{KEY.map(([l, sign]) => <li key={l} className="flex items-center gap-3"><svg aria-hidden width="26" height="16" className="shrink-0 text-ink-2">{sign}</svg>{l}</li>)}{unscanned && <li className="flex items-center gap-2.5"><span aria-hidden className="h-3.5 w-[26px] shrink-0 bg-muted opacity-60" />Not scanned yet</li>}</ul></Group>
      <Group title="Predicted built-up land">
        {list.data && !ready.length && <p className="caption">No prediction is ready. Choose an area and use “Predict growth”.</p>}
        <ul className="mt-1.5 max-h-44 space-y-1 overflow-y-auto text-note">{ready.map((j) => <li key={j.job_id}><label className="flex items-center gap-2"><input type="radio" name="prediction" checked={pred?.id === j.job_id} onChange={() => show(j.job_id)} />{j.name}</label>
          {pred?.id === j.job_id && <div className="ml-5 mt-1"><Segmented label="Year" value={String(pred.year)} onChange={(y) => show(j.job_id, +y)} options={pred.years.map((y) => ({ key: String(y), label: String(y) }))} /></div>}</li>)}</ul>
        {pred && <button className="mt-2 text-note text-accent" onClick={() => setPred(null)}>Remove the prediction</button>}
        <ErrorPanel error={err} compact />
      </Group>
    </div>
  );
}
