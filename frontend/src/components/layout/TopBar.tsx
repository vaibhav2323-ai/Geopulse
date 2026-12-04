import { useQuery } from "@tanstack/react-query";
import { Search, X } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { api, qs } from "@/api/client";
import { useHealth, useStudyAreas } from "@/api/hooks";
import type { Bbox } from "@/api/types";
import { Badge } from "@/components/ui/badge";
import { Tip } from "@/components/ui/tooltip";
import { bboxIntersects, bboxPolygon } from "@/lib/geo";
import { useStore } from "@/state/store";

interface Place { name: string; lat: number; lon: number; bbox: Bbox | null; type: string }

/** Place search (Nominatim via the API: ≤1 request/s, cached server-side; only on Enter), selected area and API status. */
export function TopBar() {
  const { s, d } = useStore();
  const health = useHealth();
  const areas = useStudyAreas();
  const [text, setText] = useState("");
  const [query, setQuery] = useState("");
  const [open, setOpen] = useState(false);
  const [picked, setPicked] = useState<Place | null>(null);
  const box = useRef<HTMLDivElement>(null);
  const res = useQuery({
    queryKey: ["geocode", query], enabled: query.length >= 2, staleTime: Infinity, retry: false,
    queryFn: () => api.get<{ results: Place[]; attribution: string; note: string }>(`/geocode/search${qs({ q: query, limit: 6 })}`),
  });
  useEffect(() => {
    const h = (e: MouseEvent) => { if (box.current && !box.current.contains(e.target as Node)) setOpen(false); };
    document.addEventListener("mousedown", h);
    return () => document.removeEventListener("mousedown", h);
  }, []);

  const analysedAreas = (areas.data?.study_areas ?? []).filter((a) => a.status === "analysed");
  const pickedCovered = picked?.bbox ? analysedAreas.some((a) => bboxIntersects(a.bbox, picked.bbox!)) : false;

  function choose(p: Place) {
    setPicked(p); setOpen(false);
    const bb: Bbox = p.bbox ?? [p.lon - 0.02, p.lat - 0.02, p.lon + 0.02, p.lat + 0.02];
    d({ type: "fly", bbox: bb });
  }
  function useAsArea() {
    if (!picked?.bbox) return;
    d({ type: "setArea", area: { name: picked.name.split(",")[0], geometry: bboxPolygon(picked.bbox), bbox: picked.bbox, source: "bbox", analysed: pickedCovered } });
    d({ type: "set", patch: { nav: "images" } });
    setPicked(null);
  }

  return (
    <header className="flex items-center gap-3 border-b border-line bg-surface px-3">
      <div className="flex items-baseline gap-1.5">
        <span className="text-[13px] font-semibold tracking-wide text-fg">TerraMind</span>
        <span className="text-[10.5px] text-fg-dim">change intelligence</span>
      </div>
      <div ref={box} className="relative ml-4 w-[360px]">
        <form onSubmit={(e) => { e.preventDefault(); setQuery(text.trim()); setOpen(true); }} className="flex items-center gap-1.5 rounded-sm border border-line bg-surface-2 px-2">
          <Search className="size-3.5 text-fg-dim" />
          <input data-testid="place-search" className="h-7 flex-1 bg-transparent text-[12px] outline-none placeholder:text-fg-dim" placeholder="Search a place (press Enter)"
            value={text} onChange={(e) => setText(e.target.value)} onFocus={() => res.data && setOpen(true)} aria-label="Search a place" />
          {text && <button type="button" aria-label="Clear" onClick={() => { setText(""); setQuery(""); setPicked(null); }}><X className="size-3.5 text-fg-dim" /></button>}
        </form>
        {open && query && (
          <div className="absolute left-0 right-0 top-[calc(100%+4px)] z-50 rounded-sm border border-line bg-surface-2 py-1 text-[12px] shadow-xl">
            {res.isFetching && <div className="px-2 py-1.5 text-fg-muted">Searching…</div>}
            {res.error && <div className="px-2 py-1.5 text-danger">{(res.error as Error).message}</div>}
            {res.data?.results.map((p, i) => (
              <button type="button" key={i} className="block w-full truncate px-2 py-1.5 text-left hover:bg-surface-3" onClick={() => choose(p)} title={p.name}>{p.name}</button>
            ))}
            {res.data && !res.data.results.length && <div className="px-2 py-1.5 text-fg-muted">No places found</div>}
            {res.data && <div className="border-t border-line px-2 pt-1 text-[10px] text-fg-dim">{res.data.attribution}. {res.data.note}</div>}
          </div>
        )}
        {picked && !open && (
          <div className="absolute left-0 right-0 top-[calc(100%+4px)] z-40 rounded-sm border border-line bg-surface-2 p-2 text-[11.5px] shadow-xl" data-testid="place-picked">
            <div className="truncate font-medium" title={picked.name}>{picked.name}</div>
            <div className="mt-1 text-fg-muted">
              {pickedCovered ? "This place overlaps an analysed study area." : "This area has not been analysed yet. Selecting it only moves the map; satellite images still have to be searched and analysed."}
            </div>
            <div className="mt-1.5 flex gap-1.5">
              {picked.bbox && <button type="button" className="rounded-sm bg-surface-3 px-2 py-0.5 hover:bg-line" onClick={useAsArea}>Use extent as selected area</button>}
              <button type="button" className="rounded-sm px-2 py-0.5 text-fg-muted hover:bg-surface-3" onClick={() => setPicked(null)}>Close</button>
            </div>
          </div>
        )}
      </div>
      <div className="ml-auto flex items-center gap-3 text-[11.5px]">
        {s.area ? (
          <span className="flex items-center gap-1.5" data-testid="topbar-area">
            <span className="text-fg-dim">Selected Area</span><span className="font-medium">{s.area.name}</span>
            <Badge tone={s.area.analysed ? "ok" : "neutral"}>{s.area.analysed ? "analysed study area" : "not analysed yet"}</Badge>
          </span>
        ) : <span className="text-fg-dim">No area selected</span>}
        <Tip content={health.data ? `API ${health.data.status}, TerraMind ${health.data.version}` : "The API (port 8001) is not reachable"}>
          <span className="flex items-center gap-1 text-fg-muted" data-testid="api-status">
            <span className={`size-2 rounded-full ${health.data ? "bg-ok" : health.isLoading ? "bg-fg-dim" : "bg-danger"}`} />
            {health.data ? `v${health.data.version}` : health.isLoading ? "connecting" : "API offline"}
          </span>
        </Tip>
      </div>
    </header>
  );
}
