"use client";
import { useMemo, useState } from "react";
import Map, { Basemap } from "@/components/Map";
import { Explain, Facts, LinkButton, Note, PageHeader, Section, Segmented } from "@/components/ui";
import { apiUrl } from "@/lib/api";
import { fmt, fmtBytes, fmtPct } from "@/lib/format";
import type { Job, LandcoverResults as LC } from "@/lib/types";

type Layer = "transitions" | "before" | "after";

/** Results of a land-cover transition investigation: two annual third-party maps compared class by class. */
export default function LandcoverResults({ r, job }: { r: LC; job: Job }) {
  const [layer, setLayer] = useState<Layer>("transitions");
  const [opacity, setOpacity] = useState(0.8);
  const [basemap, setBasemap] = useState<Basemap>("osm");
  const res = r.result;
  const L = (f: string) => apiUrl((r.layer_base_url || `/api/investigations/${r.investigation_id}/layers/`) + f);
  const E = (f: string) => apiUrl((r.export_base_url || `/api/investigations/${r.investigation_id}/exports/`) + f);
  const ov = layer === "transitions" ? r.layers.transitions : layer === "before" ? r.layers.classes_before : r.layers.classes_after;
  const maxGroup = Math.max(1e-9, ...res.groups.map((g) => g.area_ha));
  const classes = useMemo(() => {
    const names = Array.from(new Set([...Object.keys(res.class_area_before_ha), ...Object.keys(res.class_area_after_ha)]));
    return names
      .map((n) => ({ name: n, before: res.class_area_before_ha[n] || 0, after: res.class_area_after_ha[n] || 0 }))
      .sort((a, b) => b.before + b.after - (a.before + a.after));
  }, [res]);
  const maxClass = Math.max(1e-9, ...classes.flatMap((c) => [c.before, c.after]));
  const colourOf = (label: string) => r.legend.classes.find((c) => c.label === label)?.colour || "#888";
  // matrix: rows = class in the earlier year, columns = class in the later year
  const present = useMemo(() => {
    const vals = new Set<string>();
    res.transitions.forEach((t) => { vals.add(t.from); vals.add(t.to); });
    return r.legend.classes.map((c) => c.label).filter((l) => vals.has(l));
  }, [res, r.legend.classes]);
  const cell = (a: string, b: string) => res.transitions.find((t) => t.from === a && t.to === b)?.area_ha ?? 0;
  const changed = res.transitions.filter((t) => t.changed);

  return (
    <div>
      <PageHeader
        kicker={`Land-cover transition · ${r.investigation_id}`}
        title={r.roi.name}
        description={<>Mapped land cover {r.year_before} → {r.year_after} · {fmt(res.roi_area_ha, 1)} ha · third-party 10 m annual maps</>}
        actions={<LinkButton href={apiUrl(`/api/reports/${r.investigation_id}`)} size="sm" variant="primary" target="_blank">Open report</LinkButton>}
      />
      {r.data_origin !== "live" && <div className="mb-3"><Note tone="warn">This result was produced from test data ({r.data_origin}), not from the live catalogue.</Note></div>}
      <div className="space-y-4">
        <div className="grid grid-cols-1 gap-4 xl:grid-cols-[1.25fr_1fr]">
          <Section title="Key findings" description="Written from the numbers below by fixed rules; no language model is involved.">
            <ul className="space-y-1.5 text-[14px]">
              {r.findings.map((t, i) => <li key={i} className="flex gap-2"><span className="text-muted">—</span><span>{t}</span></li>)}
            </ul>
            <Explain>
              <p>Both maps were produced by a machine-learning model from Impact Observatory and Esri, one map per year. GeoPulse only overlays them on one grid and counts, for every pixel inside your area, which class it had in {r.year_before} and in {r.year_after}.</p>
              <p>A different class can mean a real change (for example new buildings on former rangeland) or a classification error in either year. Use the satellite-index investigations and the imagery to check a transition before relying on it.</p>
            </Explain>
          </Section>
          <Section title="Summary">
            <Facts cols={1} rows={[
              { label: "Area", value: `${fmt(res.roi_area_ha, 1)} ha (${fmt(r.roi.area_km2, 2)} km²)` },
              { label: "Comparable (classified in both years)", value: `${fmt(res.comparable_area_ha, 1)} ha (${fmtPct(res.comparable_pct_of_roi)})`, term: "comparable_area" },
              { label: "Not comparable (nodata or 'clouds')", value: `${fmt(res.not_comparable_area_ha, 1)} ha` },
              { label: "Mapped with a different class", value: `${fmt(res.changed_area_ha, 1)} ha (${fmtPct(res.changed_pct_of_comparable, 2)} of comparable)` },
              { label: "Years compared", value: `${r.year_before} → ${r.year_after} (product covers ${r.available_years[0]}–${r.available_years[1]})` },
              { label: "Grid", value: `${r.grid.width} × ${r.grid.height} cells of ${r.grid.cell_size_m} m` },
            ]} />
          </Section>
        </div>

        <div className="grid grid-cols-1 gap-4 xl:grid-cols-[1fr_320px]">
          <div>
            <div className="mb-2 flex flex-wrap items-center gap-3">
              <Segmented<Layer> label="Map layer" value={layer} onChange={setLayer} options={[
                { key: "transitions", label: "Transitions" }, { key: "before", label: `Classes ${r.year_before}` }, { key: "after", label: `Classes ${r.year_after}` },
              ]} />
            </div>
            <Map height={520} bbox={r.roi.bbox} roi={r.roi.geometry} basemap={basemap}
              overlays={[{ id: "lc", url: L(ov.file), coordinates: ov.coordinates, opacity }]} ariaLabel="Land-cover map" />
            <div className="mt-2 flex flex-wrap items-center gap-4 text-[13px]">
              <label className="flex items-center gap-1.5">Layer opacity <input type="range" min={0.2} max={1} step={0.05} value={opacity} onChange={(e) => setOpacity(+e.target.value)} className="accent-[#0e6178]" /></label>
              <Segmented<Basemap> label="Basemap" value={basemap} onChange={setBasemap} options={[{ key: "osm", label: "Map" }, { key: "imagery", label: "Reference imagery" }, { key: "none", label: "None" }]} />
            </div>
          </div>
          <Section title="Legend">
            <ul className="space-y-1.5 text-[13px]">
              {(layer === "transitions" ? r.legend.groups : r.legend.classes.map((c) => ({ key: String(c.value), label: c.label, colour: c.colour }))).map((g) => (
                <li key={g.key} className="flex items-center gap-2"><span className="inline-block h-3 w-4 rounded-[2px] ring-1 ring-black/10" style={{ background: g.colour }} />{g.label}</li>
              ))}
            </ul>
            <p className="caption mt-2">{layer === "transitions" ? "Pixels outside the area or not comparable are transparent. 'Same class' is drawn in light grey." : `Classes as mapped in ${layer === "before" ? r.year_before : r.year_after}.`}</p>
          </Section>
        </div>

        <Section title="Transition groups" description="Area of comparable pixels in each group. Percentages use the comparable area as the denominator.">
          <table className="data" aria-label="Transition groups">
            <thead><tr><th>Group</th><th className="w-1/2" aria-hidden /><th className="text-right">Area (ha)</th><th className="text-right">% of comparable</th></tr></thead>
            <tbody>
              {res.groups.map((g) => (
                <tr key={g.key}>
                  <td><span className="mr-2 inline-block h-3 w-3 rounded-[2px] align-[-1px]" style={{ background: g.colour }} />{g.label}</td>
                  <td aria-hidden><div className="h-2.5 rounded-r-[4px]" style={{ width: `${(100 * g.area_ha) / maxGroup}%`, minWidth: g.area_ha > 0 ? 2 : 0, background: g.colour }} /></td>
                  <td className="num text-right">{fmt(g.area_ha, 1)}</td>
                  <td className="num text-right">{fmt(g.pct_of_comparable, 2)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </Section>

        <Section title="Class area by year" description={`Hectares mapped as each class, ${r.year_before} (lighter bar) and ${r.year_after} (darker bar).`}>
          <table className="data" aria-label="Class area by year">
            <thead><tr><th>Class</th><th className="w-2/5" aria-hidden /><th className="text-right">{r.year_before} (ha)</th><th className="text-right">{r.year_after} (ha)</th><th className="text-right">Difference (ha)</th></tr></thead>
            <tbody>
              {classes.map((c) => (
                <tr key={c.name}>
                  <td><span className="mr-2 inline-block h-3 w-3 rounded-[2px] align-[-1px]" style={{ background: colourOf(c.name) }} />{c.name}</td>
                  <td aria-hidden>
                    <div className="h-2 rounded-r-[4px] opacity-45" style={{ width: `${(100 * c.before) / maxClass}%`, background: colourOf(c.name) }} />
                    <div className="mt-[2px] h-2 rounded-r-[4px]" style={{ width: `${(100 * c.after) / maxClass}%`, background: colourOf(c.name) }} />
                  </td>
                  <td className="num text-right">{fmt(c.before, 1)}</td>
                  <td className="num text-right">{fmt(c.after, 1)}</td>
                  <td className="num text-right">{c.after - c.before >= 0 ? "+" : "−"}{fmt(Math.abs(c.after - c.before), 1)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </Section>

        <Section title="Detailed data">
          <details>
            <summary className="cursor-pointer text-[13.5px] font-medium text-accent">Transition matrix (hectares; rows {r.year_before}, columns {r.year_after})</summary>
            <div className="mt-2 overflow-x-auto">
              <table className="data" aria-label="Transition matrix">
                <thead><tr><th>{r.year_before} ↓ / {r.year_after} →</th>{present.map((c) => <th key={c} className="text-right">{c}</th>)}</tr></thead>
                <tbody>
                  {present.map((a) => (
                    <tr key={a}><th className="text-left font-medium">{a}</th>{present.map((b) => {
                      const v = cell(a, b);
                      return <td key={b} className={`num text-right ${a === b ? "text-muted" : v > 0 ? "font-medium" : "text-muted/60"}`}>{v ? fmt(v, 1) : "·"}</td>;
                    })}</tr>
                  ))}
                </tbody>
              </table>
              <p className="caption mt-1">The diagonal (grey) is area that kept its class.</p>
            </div>
          </details>
          <details className="mt-3">
            <summary className="cursor-pointer text-[13.5px] font-medium text-accent">All class-to-class changes ({changed.length})</summary>
            <table className="data mt-2" aria-label="Class-to-class changes">
              <thead><tr><th>From ({r.year_before})</th><th>To ({r.year_after})</th><th className="text-right">Area (ha)</th><th className="text-right">% of comparable</th></tr></thead>
              <tbody>{changed.map((t) => <tr key={`${t.from_value}-${t.to_value}`}><td>{t.from}</td><td>{t.to}</td><td className="num text-right">{fmt(t.area_ha, 2)}</td><td className="num text-right">{fmt(t.pct_of_comparable, 3)}</td></tr>)}</tbody>
            </table>
          </details>
        </Section>

        <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
          <Section title="Limitations">
            <ul className="list-disc space-y-1 pl-5 text-[13.5px]">{r.limitations.map((x) => <li key={x}>{x}</li>)}</ul>
          </Section>
          <Section title="Downloads and provenance">
            <ul className="space-y-1 text-[13.5px]">
              {r.exports.map((e) => <li key={e.file}><a href={E(e.file)}>{e.file}</a> <span className="caption">({fmtBytes(e.bytes)})</span></li>)}
            </ul>
            <p className="caption mt-3">Source: {r.source}. Items {r.items_before.join(", ")} ({r.year_before}) and {r.items_after.join(", ")} ({r.year_after}). Grid {r.grid.crs}, nearest-neighbour resampling. Software {r.software}; started {job.created_at.slice(0, 16).replace("T", " ")} UTC.</p>
          </Section>
        </div>
      </div>
    </div>
  );
}
