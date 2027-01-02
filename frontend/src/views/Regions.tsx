"use client";
import Link from "@/components/Link";
import { Empty, ErrorPanel, Loading, Note, PageHeader, Section } from "@/components/ui";
import { fmt, fmtDate, fmtSigned } from "@/lib/format";
import { useApi } from "@/lib/hooks";

type Card = {
  investigation_id: string; created_at: string; data_origin?: string | null; kind: "spectral" | "landcover"; analysis_type: string;
  source: string; resolution_m: number; index?: string; period: [string, string]; observations: number; comparable_pct: number;
  changed_pct: number | null; decrease_ha?: number; increase_ha?: number; net_change_ha?: number; median_before?: number | null;
  median_after?: number | null; data_quality?: string; events_created?: number; changed_ha?: number; to_built_ha?: number | null; area_ha: number;
};
type Region = { name: string; investigations: number; bbox: number[] | null; latest: Card[] };
type Summary = { regions: Region[]; comparison_rules: string[] };

const ANALYSIS_LABEL: Record<string, string> = {
  vegetation: "Vegetation (NDVI)", water: "Water (MNDWI)", builtup: "Built-up / bare-surface signal (NDBI)", general: "General (NDVI)", landcover: "Land-cover transition",
};
const SOURCE_LABEL: Record<string, string> = {
  "sentinel-2-l2a-aws": "Sentinel-2 · AWS", "sentinel-2-l2a": "Sentinel-2 · Planetary Computer", "sentinel-2-l2a-cdse": "Sentinel-2 · Copernicus", "landsat-c2-l2": "Landsat 8/9", "io-lulc-annual-v02": "Esri / IO annual land cover",
};

function origin(o?: string | null) {
  if (o === "live") return <span className="rounded-full bg-emerald-50 px-2 py-0.5 text-[13px] font-medium text-emerald-800">real data</span>;
  if (o === "test") return <span className="rounded-full bg-amber-50 px-2 py-0.5 text-[13px] font-medium text-amber-800">test data</span>;
  return <span className="rounded-full bg-wash px-2 py-0.5 text-[13px] text-muted">not labelled</span>;
}

export default function Regions() {
  const { data, error, reload } = useApi<Summary>("/api/regions/summary");
  if (error) return <><PageHeader title="Regions" /><ErrorPanel error={error} onRetry={reload} /></>;
  if (!data) return <Loading label="Collecting finished investigations…" />;
  const groups = new Map<string, { region: string; card: Card }[]>();
  data.regions.forEach((r) => r.latest.forEach((c) => {
    const k = `${c.analysis_type}|${c.source}`;
    groups.set(k, [...(groups.get(k) || []), { region: r.name, card: c }]);
  }));
  return (
    <div>
      <PageHeader title="Regions" description="The latest finished result of each analysis for every area you have investigated, and a side-by-side view of comparable results." />
      {data.regions.length === 0 && <Empty title="No finished investigations yet" action={<Link href="/new/">Start a new investigation</Link>} />}
      <div className="grid grid-cols-1 gap-4 xl:grid-cols-2">
        {data.regions.map((r) => (
          <Section key={r.name} title={r.name} description={`${r.investigations} finished investigation(s)`}>
            <div className="overflow-x-auto"><table className="data">
              <thead><tr><th>Analysis</th><th>Source</th><th>Period</th><th className="text-right">Images</th><th className="text-right">Changed</th><th /></tr></thead>
              <tbody>
                {r.latest.map((c) => (
                  <tr key={c.investigation_id}>
                    <td>{ANALYSIS_LABEL[c.analysis_type] || c.analysis_type}</td>
                    <td className="caption">{SOURCE_LABEL[c.source] || c.source}</td>
                    <td className="whitespace-nowrap">{c.kind === "landcover" ? `${c.period[0]} → ${c.period[1]}` : `${fmtDate(c.period[0])} – ${fmtDate(c.period[1])}`}</td>
                    <td className="num text-right">{c.observations}</td>
                    <td className="num text-right">{fmt(c.changed_pct, 1)} %</td>
                    <td className="whitespace-nowrap text-right">{origin(c.data_origin)} <Link href={`/investigation/?id=${c.investigation_id}`}>Open</Link></td>
                  </tr>
                ))}
              </tbody>
            </table></div>
          </Section>
        ))}
      </div>

      {groups.size > 0 && (
        <Section className="mt-6" title="Comparing regions" description="Results are only placed side by side when the analysis and the data source are the same. Regions are listed alphabetically, not ranked.">
          <Note>
            <ul className="list-disc space-y-0.5 pl-5">{data.comparison_rules.map((t) => <li key={t}>{t}</li>)}</ul>
          </Note>
          {[...groups.entries()].map(([k, rows]) => {
            const [analysis, source] = k.split("|");
            const lc = rows[0].card.kind === "landcover";
            const res = Array.from(new Set(rows.map((x) => x.card.resolution_m)));
            return (
              <div key={k} className="mt-5">
                <h3 className="text-[15px] font-semibold">{ANALYSIS_LABEL[analysis] || analysis} · {SOURCE_LABEL[source] || source}</h3>
                {res.length > 1 && <p className="caption">Analysis cell sizes differ between regions ({res.map((x) => `${x} m`).join(", ")}) because large areas are analysed on a coarser grid.</p>}
                {rows.length < 2 && <p className="caption">Only one region has this result so far.</p>}
                <table className="data mt-1">
                  <thead>
                    {lc ? (
                      <tr><th>Region</th><th>Years</th><th className="text-right">Area (ha)</th><th className="text-right">Comparable %</th><th className="text-right">Mapped as a different class</th><th className="text-right">Became built area (ha)</th></tr>
                    ) : (
                      <tr><th>Region</th><th>First – last image</th><th className="text-right">Images</th><th className="text-right">Compared %</th><th className="text-right">Changed % of compared</th><th className="text-right">Decrease / increase (ha)</th><th className="text-right">Median first → last</th><th>Quality</th></tr>
                    )}
                  </thead>
                  <tbody>
                    {[...rows].sort((a, b) => a.region.localeCompare(b.region)).map(({ region, card: c }) => lc ? (
                      <tr key={region}><td>{region}</td><td>{c.period[0]} → {c.period[1]}</td><td className="num text-right">{fmt(c.area_ha, 0)}</td><td className="num text-right">{fmt(c.comparable_pct, 1)}</td>
                        <td className="num text-right">{fmt(c.changed_ha, 1)} ha ({fmt(c.changed_pct, 1)} %)</td><td className="num text-right">{fmt(c.to_built_ha, 1)}</td></tr>
                    ) : (
                      <tr key={region}><td>{region}</td><td className="whitespace-nowrap">{fmtDate(c.period[0])} – {fmtDate(c.period[1])}</td><td className="num text-right">{c.observations}</td>
                        <td className="num text-right">{fmt(c.comparable_pct, 1)}</td><td className="num text-right">{fmt(c.changed_pct, 2)}</td>
                        <td className="num text-right">{fmt(c.decrease_ha, 1)} / {fmt(c.increase_ha, 1)}</td>
                        <td className="num text-right">{fmt(c.median_before, 3)} → {fmt(c.median_after, 3)} ({fmtSigned((c.median_after ?? 0) - (c.median_before ?? 0))})</td>
                        <td>{c.data_quality}</td></tr>
                    ))}
                  </tbody>
                </table>
              </div>
            );
          })}
        </Section>
      )}
    </div>
  );
}
