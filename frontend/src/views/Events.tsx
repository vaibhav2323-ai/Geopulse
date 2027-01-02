"use client";
import Link from "@/components/Link";
import { useRouter, useSearchParams } from "next/navigation";
import { useEffect, useState } from "react";
import { Button, Empty, ErrorPanel, Explain, Info, LinkButton, Loading, PageHeader, Section, Status } from "@/components/ui";
import { apiUrl } from "@/lib/api";
import KindChips from "@/components/KindChips";
import { Family, familyColor, familyOf } from "@/lib/explore";
import { fmt, fmtDate, fmtInt, humanize } from "@/lib/format";
import { useApi } from "@/lib/hooks";
import type { EventSummary, Meta, Page } from "@/lib/types";

const KEYS = ["q", "region", "category", "family", "review", "state", "start", "end", "min_area", "sort", "roi"] as const;
type Choice = Record<(typeof KEYS)[number], string>;
const SORTS = [["important", "Important first"], ["newest", "Newest first"], ["oldest", "Oldest first"], ["largest", "Largest first"], ["priority", "Highest priority first"], ["evidence", "Strongest evidence first"], ["updated", "Last edited first"]];
const PLAIN_COUNT = (n: number) => `${fmtInt(n)} change${n === 1 ? "" : "s"}`;

/** The stored changes as a table. The choice stands in the address, so that a link or the back button brings back the same list. */
export default function Events({ advanced = false }: { advanced?: boolean }) {
  const router = useRouter();
  const params = useSearchParams();
  const c = Object.fromEntries(KEYS.map((k) => [k, params.get(k) || ""])) as Choice;
  const page = Math.max(1, Number(params.get("page")) || 1);
  const here = advanced ? "/advanced/events/" : "/events/";
  const go = (next: Partial<Choice>, p = 1) => {
    const q = new URLSearchParams(Object.entries({ ...c, ...next }).filter(([, v]) => v));
    if (p > 1) q.set("page", String(p));
    router.replace(`${here}${q.size ? `?${q}` : ""}`, { scroll: false });
  };
  const meta = useApi<Meta>("/api/meta");
  const places = useApi<{ areas: { name: string; events: number }[] }>("/api/overview");
  const filter = new URLSearchParams(Object.entries({ q: c.q, region: c.region, category: c.category, family: c.family, review_status: c.review, state: c.state, start: c.start, end: c.end, min_area: c.min_area, roi_id: c.roi }).filter(([, v]) => v));
  const { data, error, loading, reload } = useApi<Page<EventSummary> & { area_ha: number }>(`/api/events?${filter}${filter.size ? "&" : ""}sort=${c.sort || "important"}&page=${page}&page_size=25`);
  const [q, setQ] = useState(c.q);
  const [more, setMore] = useState(false);
  useEffect(() => {
    if (q.trim() === c.q) return;
    const t = setTimeout(() => go({ q: q.trim() }), 300);
    return () => clearTimeout(t);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [q]);
  const narrowed = filter.size > 0;
  const detail = (id: string) => (advanced ? `/advanced/event/?id=${id}` : `/event/?id=${id}`);
  const download = (kind: string) => apiUrl(`/api/events/export/${kind}${narrowed ? `?${filter}` : ""}`);
  const pages = data ? Math.max(1, Math.ceil(data.total / data.page_size)) : 1;
  const families = c.family ? c.family.split(",") : [];
  const pick = (k: Family[]) => go({ family: k.join(","), category: "" });
  return (
    <div>
      <PageHeader kicker={advanced ? "Advanced Workspace" : undefined} title={advanced ? "Event management" : "Changes"}
        description="Every change that was found, in one list. Open one to see its pictures, history and evidence."
        actions={<div className="flex flex-wrap items-center gap-2"><span className="caption">Download this list:</span><LinkButton size="sm" href={download("csv")}>Table (CSV)</LinkButton><LinkButton size="sm" href={download("geojson")}>Map data (GeoJSON)</LinkButton>{advanced && <LinkButton size="sm" href={download("json")}>JSON with history</LinkButton>}</div>} />

      <div className="mb-3 flex flex-wrap items-center gap-2">
        <input type="search" className="input !w-full sm:!w-72" aria-label="Search the changes" placeholder="Search by number, area or kind" value={q} maxLength={100} onChange={(e) => setQ(e.target.value)} />
        <KindChips value={families as Family[]} onChange={pick} flat />
        {(narrowed || q) && <button className="text-[14px] text-accent" onClick={() => { setQ(""); router.replace(here, { scroll: false }); }}>Clear all filters</button>}
      </div>
      <button className="mb-3 text-[14px] text-accent md:hidden" aria-expanded={more} onClick={() => setMore(!more)}>{more ? "Hide filters and order" : "More filters and order"}</button>
      <div className={`mb-4 grid-cols-2 gap-3 ${more ? "grid" : "hidden md:grid"} md:grid-cols-4 xl:grid-cols-7`}>
        <Pick label="Area" value={c.region} onChange={(region) => go({ region, roi: "" })} options={(places.data?.areas || []).map((a) => [a.name, a.name])} all="All areas" />
        <Pick label="Kind of change" value={c.category} onChange={(category) => go({ category, family: "" })} options={Object.entries(meta.data?.signal_labels || {})} all="All kinds" />
        <Pick label="Review" value={c.review} onChange={(review) => go({ review })} options={(meta.data?.review_statuses || []).map((s) => [s, humanize(s)])} all="Any" />
        {advanced && <Pick label="Lifecycle" value={c.state} onChange={(state) => go({ state })} options={(meta.data?.lifecycle_states || []).map((s) => [s, humanize(s)])} all="Any" />}
        <label className="block"><span className="label block">Seen from</span><input type="date" className="input" value={c.start} max={c.end || undefined} onChange={(e) => go({ start: e.target.value })} /></label>
        <label className="block"><span className="label block">Seen until</span><input type="date" className="input" value={c.end} min={c.start || undefined} onChange={(e) => go({ end: e.target.value })} /></label>
        <label className="block"><span className="label block">At least (ha)</span><input type="number" min={0} step={0.5} className="input" value={c.min_area} onChange={(e) => go({ min_area: e.target.value })} /></label>
        <label className="block"><span className="label block">Order</span><select className="input" value={c.sort || "important"} onChange={(e) => go({ sort: e.target.value })}>{SORTS.map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select></label>
      </div>
      {c.roi && <p className="caption mb-2">Showing one saved area. <button className="text-accent" onClick={() => go({ roi: "" })}>Show all areas</button></p>}

      <ErrorPanel error={error} onRetry={reload} />
      {!data && loading && <Loading />}
      {data && data.total === 0 && <Empty title={narrowed ? "No change matches these filters" : "No change is stored yet"} action={narrowed ? undefined : <LinkButton href="/" variant="primary">Choose a place on the map</LinkButton>}>{narrowed ? "Remove a filter or widen the dates." : "Changes appear here as soon as an analysis finds some."}</Empty>}
      {data && data.total > 0 && (
        <Section title={`${PLAIN_COUNT(data.total)}, ${fmt(data.area_ha, 1)} ha added up`} className={loading ? "opacity-60" : ""}>
          <div className="overflow-x-auto"><table className="data">
            <thead><tr><th>Change</th><th>Area</th><th className="!text-right">Size (ha) <Info term="affected_area" /></th><th>First seen <Info term="first_observed" /></th><th>Last seen</th><th className="!text-right">Dates <Info text="On how many image dates the change was seen. More dates make it more certain." /></th><th>Evidence <Info text="Weak: one method in one period. Some: two methods or two periods. Strong: radar and optical images agree, in more than one period. It is not a probability." /></th><th>Review</th>{advanced && <th>Lifecycle</th>}</tr></thead>
            <tbody>{data.items.map((e) => <tr key={e.event_id} className="clickable" onClick={() => router.push(detail(e.event_id))}>
              <td className="min-w-[230px]"><span className="flex gap-2"><span aria-hidden className="mt-[6px] h-2.5 w-2.5 shrink-0 rounded-full" style={{ background: familyColor(familyOf(e.change_category)) }} /><span><Link href={detail(e.event_id)} onClick={(x) => x.stopPropagation()} className="font-medium">{e.name || e.category_label?.replace(/ \(.*\)$/, "")}</Link><span className="caption num block">{e.event_id}</span></span></span></td>
              <td>{e.roi_name?.split(" · tile ")[0]}</td><td className="num text-right">{fmt(e.affected_area_ha, 2)}</td><td className="whitespace-nowrap">{fmtDate(e.first_observed_at)}</td><td className="whitespace-nowrap">{fmtDate(e.last_observed_at)}</td>
              <td className="num text-right">{e.supporting_observation_dates}</td><td>{e.level ? <Evidence level={e.level} /> : "—"}</td><td><Status value={e.review_status} label={e.review_status === "pending" ? "Not checked" : humanize(e.review_status)} /></td>{advanced && <td><Status value={e.lifecycle_state} /></td>}
            </tr>)}</tbody></table></div>
          <div className="mt-3 flex items-center gap-2 text-[14px]">
            <Button size="sm" disabled={page <= 1} onClick={() => go({}, page - 1)}>Previous</Button>
            <span className="text-muted">Page {fmtInt(page)} of {fmtInt(pages)}</span>
            <Button size="sm" disabled={page >= pages} onClick={() => go({}, page + 1)}>Next</Button>
          </div>
          <Explain title="How to read this table">
            <p>The kind names the signal in the satellite data, for example vegetation loss. It is not a checked land-use class. “First seen” and “last seen” are the dates of the later image of the first and the last comparison. A change seen on one date only rests on a single pair of images.</p>
          </Explain>
        </Section>
      )}
    </div>
  );
}

/** One to three bars, and the word. The bars are not a probability. */
function Evidence({ level }: { level: "low" | "medium" | "high" }) {
  const n = { low: 1, medium: 2, high: 3 }[level];
  return <span className="inline-flex items-center gap-1.5 whitespace-nowrap"><span aria-hidden className="flex items-end gap-[2px]">{[5, 8, 11].map((h, i) => <span key={h} className={`w-[4px] rounded-[1px] ${i < n ? "bg-accent-strong" : "bg-line-strong"}`} style={{ height: h }} />)}</span>{{ low: "Weak", medium: "Some", high: "Strong" }[level]}</span>;
}

function Pick({ label, value, onChange, options, all }: { label: string; value: string; onChange: (v: string) => void; options: [string, string][] | string[][]; all: string }) {
  return <label className="block"><span className="label block">{label}</span><select className="input" value={value} onChange={(e) => onChange(e.target.value)}><option value="">{all}</option>{options.map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select></label>;
}
