import { useMutation } from "@tanstack/react-query";
import type { ColumnDef } from "@tanstack/react-table";
import { useMemo } from "react";
import { api } from "@/api/client";
import { useSearch, useSensors } from "@/api/hooks";
import type { Observation, SearchResult } from "@/api/types";
import { ObservationChart } from "@/components/charts/charts";
import { DataTable, MetaGrid } from "@/components/table/DataTable";
import { Button } from "@/components/ui/button";
import { Field, Select } from "@/components/ui/field";
import { Empty, ErrorNote, KV, Section } from "@/components/ui/section";
import { TERMS } from "@/lib/terms";
import { fmtDate, fmtNum, monthName } from "@/lib/utils";
import { searchInputsKey, type State, useStore } from "@/state/store";

const STRATEGIES: { value: State["strategy"]; label: string }[] = [
  { value: "best_per_quarter", label: "Clearest image per quarter" }, { value: "best_per_month", label: "Clearest image per month" },
  { value: "best_per_year", label: "Clearest image per year" }, { value: "all", label: "All images (up to the limit)" },
];

export function ImagesPanel() {
  const { s, d } = useStore();
  const sensors = useSensors();
  const search = useSearch();
  const select = useMutation({
    mutationFn: (sid: string) => api.post<{ selected_ids: string[] }>(`/search/${sid}/select`, { strategy: s.strategy, max_observations: s.maxObs, season_months: s.season }),
    onSuccess: (r) => d({ type: "set", patch: { selectedIds: r.selected_ids } }),
  });
  const key = searchInputsKey(s);
  const stale = !!s.search && s.searchKey !== key;

  function runSearch() {
    if (!s.area) return;
    search.mutate({ area: { name: s.area.name, geometry: s.area.geometry, study_area_id: s.area.studyAreaId ?? null }, start: s.start, end: s.end, sensor: s.sensor, max_cloud: s.maxCloud },
      { onSuccess: (r: SearchResult) => { d({ type: "searchDone", search: r, key: key! }); select.mutate(r.search_id); } });
  }
  const selected = useMemo(() => new Set(s.selectedIds), [s.selectedIds]);
  const toggle = (id: string) => d({ type: "set", patch: { selectedIds: selected.has(id) ? s.selectedIds.filter((x) => x !== id) : [...s.selectedIds, id] } });
  const sensor = sensors.data?.find((x) => x.key === s.sensor);

  const columns = useMemo<ColumnDef<Observation, any>[]>(() => [
    { id: "sel", header: "Use", enableSorting: false, cell: ({ row }) => (
      <input type="checkbox" aria-label={`Use image ${row.original.date}`} checked={selected.has(row.original.item_id)} onClick={(e) => e.stopPropagation()} onChange={() => toggle(row.original.item_id)} />) },
    { accessorKey: "date", header: TERMS.acquisition.label, cell: (c) => fmtDate(c.getValue()) },
    { accessorKey: "platform", header: "Satellite" },
    { accessorKey: "cloud_cover_pct", header: "Cloud %", cell: (c) => fmtNum(c.getValue(), 1) },
    { accessorKey: "roi_coverage_pct", header: "Covered %", cell: (c) => fmtNum(c.getValue(), 0) },
    { accessorKey: "tile_id", header: "Tile" },
  // eslint-disable-next-line react-hooks/exhaustive-deps
  ], [selected, s.selectedIds]);

  return (
    <div>
      <Section title="Search the catalogue">
        {!s.area && <Empty>Select an area first (Area & Map).</Empty>}
        <div className="grid grid-cols-2 gap-2">
          <Field label="From"><input type="date" className="tm-field" value={s.start} onChange={(e) => d({ type: "set", patch: { start: e.target.value } })} /></Field>
          <Field label="To"><input type="date" className="tm-field" value={s.end} onChange={(e) => d({ type: "set", patch: { end: e.target.value } })} /></Field>
        </div>
        <Field label="Data source" className="mt-2" tip={sensor ? `${sensor.collection} · ${sensor.mask_method}` : undefined}>
          <Select value={s.sensor} onChange={(v) => d({ type: "set", patch: { sensor: v } })} options={(sensors.data ?? [{ key: s.sensor, name: s.sensor }]).map((x) => ({ value: x.key, label: x.name }))} />
        </Field>
        {sensor && <p className="mt-1 text-[10.5px] text-fg-dim">{sensor.provider} · {sensor.native_resolution_m} m · {sensor.notes.join(" ")}</p>}
        <Field label={`Max ${TERMS.cloud.label.toLowerCase()}: ${s.maxCloud}%`} className="mt-2" tip={TERMS.cloud.tech}>
          <input type="range" min={0} max={100} step={5} value={s.maxCloud} onChange={(e) => d({ type: "set", patch: { maxCloud: Number(e.target.value) } })} />
        </Field>
        <Button variant="primary" className="mt-2.5 w-full" data-testid="search-btn" disabled={!s.area || search.isPending} onClick={runSearch}>
          {search.isPending ? "Searching catalogue…" : "Search satellite images"}
        </Button>
        {search.error && <div className="mt-1.5"><ErrorNote error={search.error} /></div>}
        {stale && <p className="mt-1.5 text-[11px] text-warn">Search settings changed since the last search. Search again before analysing.</p>}
      </Section>

      {s.search && (
        <>
          <Section title={TERMS.observations.label} aside={<span className="tm-num text-[10.5px] text-fg-dim">{s.search.unique}</span>}>
            <KV k="Catalogue items" v={s.search.catalogue_count} tip="Items returned by the STAC search before de-duplication" />
            <KV k="Unique images" v={s.search.unique} tip={TERMS.observations.tech} />
            <KV k="Removed duplicates" v={s.search.removed.length} />
            <KV k="Provider" v={s.search.provider} />
            {s.search.truncated && <p className="text-[11px] text-warn">Result limit reached; narrow the period to see all images.</p>}
            {!!s.search.gaps_quarter.length && <p className="mt-1 text-[11px] text-fg-muted">Quarters without a usable image: {s.search.gaps_quarter.join(", ")}</p>}
            <div className="mt-2"><ObservationChart obs={s.search.observations} selected={selected} onToggle={toggle} /></div>
          </Section>
          <Section title="Choose dates">
            <div className="grid grid-cols-2 gap-2">
              <Field label="Rule" className="col-span-2"><Select value={s.strategy} onChange={(v) => d({ type: "set", patch: { strategy: v } })} options={STRATEGIES} /></Field>
              <Field label="Max images"><input type="number" min={2} max={24} className="tm-field" value={s.maxObs} onChange={(e) => d({ type: "set", patch: { maxObs: Number(e.target.value) } })} /></Field>
              <Field label="Season months" tip="Only images from these months (same season each year avoids seasonal false change)">
                <div className="flex flex-wrap gap-0.5">{Array.from({ length: 12 }, (_, i) => i + 1).map((m) => (
                  <button type="button" key={m} className={`rounded-[2px] px-1 text-[10px] ${s.season.includes(m) ? "bg-accent/30 text-fg" : "bg-surface-3 text-fg-dim"}`}
                    onClick={() => d({ type: "set", patch: { season: s.season.includes(m) ? s.season.filter((x) => x !== m) : [...s.season, m].sort((a, b) => a - b) } })}>{monthName(m)}</button>))}
                </div>
              </Field>
            </div>
            <div className="mt-2 flex items-center gap-2">
              <Button size="sm" onClick={() => select.mutate(s.search!.search_id)} disabled={select.isPending}>Apply rule</Button>
              <span className="text-[11px] text-fg-muted"><span className="tm-num">{s.selectedIds.length}</span> selected</span>
              <Button size="sm" variant="primary" className="ml-auto" disabled={s.selectedIds.length < 2 || stale} onClick={() => d({ type: "set", patch: { nav: "analysis" } })}>Analyse</Button>
            </div>
            {select.error && <ErrorNote error={select.error} />}
          </Section>
          <Section title="Image list">
            <DataTable data={s.search.observations} columns={columns} rowId={(o) => o.item_id} testId="obs-table" initialSort={[{ id: "date", desc: false }]}
              renderExpanded={(o) => (
                <div className="space-y-1.5">
                  {o.preview_href && <img src={o.preview_href} alt={`Provider preview ${o.date}`} className="max-h-40 rounded-sm border border-line" loading="lazy" />}
                  <MetaGrid obj={o as unknown as Record<string, unknown>} skip={["footprint", "preview_href"]} />
                </div>
              )} />
            {!!s.search.removed.length && (
              <details className="mt-2 text-[11px]"><summary className="cursor-pointer text-fg-muted">Removed duplicates ({s.search.removed.length})</summary>
                {s.search.removed.map((r) => <div key={r.item_id} className="tm-num text-fg-dim">{r.item_id}: {r.reason}</div>)}
              </details>
            )}
          </Section>
        </>
      )}
    </div>
  );
}
