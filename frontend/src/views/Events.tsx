"use client";
import { KindSign } from "@/components/workspace";
import Link from "@/components/Link";
import { useRouter, useSearchParams } from "next/navigation";
import { useEffect, useState } from "react";
import { Button, Empty, ErrorPanel, Explain, Info, LinkButton, Loading, PageHeader, Status } from "@/components/ui";
import { Steps } from "@/components/Insight";
import { api, ApiError, apiUrl } from "@/lib/api";
import { useCanEdit } from "@/lib/auth";
import { FAMILIES, familyOf, kindOf } from "@/lib/explore";
import { fmt, fmtDate, fmtInt, humanize } from "@/lib/format";
import { useApi } from "@/lib/hooks";
import type { EventSummary, Meta, Page } from "@/lib/types";

const KEYS = ["q", "region", "category", "family", "review", "state", "start", "end", "min_area", "sort", "roi", "run", "level", "view"] as const;
type Choice = Record<(typeof KEYS)[number], string>;
const SORTS = [["newest", "Newest first"], ["oldest", "Oldest first"], ["largest", "Largest first"], ["priority", "Highest priority first"], ["evidence", "Strongest evidence first"], ["updated", "Last edited first"]];
const PLAIN_COUNT = (n: number) => `${fmtInt(n)} change${n === 1 ? "" : "s"}`;

type Row = EventSummary & { level: "low" | "medium" | "high" | null; assigned_to: string | null; dismissed: boolean };
const SETS: { key: string; label: string; is: Partial<Choice> }[] = [
  { key: "all", label: "All", is: {} }, { key: "pending", label: "Not checked", is: { review: "pending" } }, { key: "confirmed", label: "Real", is: { review: "confirmed" } }, { key: "needs", label: "Not sure", is: { review: "needs_more_evidence" } },
  { key: "rejected", label: "Not real", is: { review: "rejected" } }, { key: "assigned", label: "Given to me", is: { view: "assigned" } }, { key: "dismissed", label: "Put aside", is: { view: "dismissed" } },
];
const WORD = { pending: "Not checked", confirmed: "Real", rejected: "Not real", needs_more_evidence: "Not sure" } as Record<string, string>;

/** The stored changes as a table. The choice stands in the address, so that a link or the back button brings back the same list. */
export default function Events({ advanced = false }: { advanced?: boolean }) {
  const router = useRouter();
  const canEdit = useCanEdit();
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
  const places = useApi<{ items: { name: string }[] }>("/api/areas");
  const filter = new URLSearchParams(Object.entries({ q: c.q, region: c.region, category: c.category, family: c.family, review_status: c.review, state: c.state, start: c.start, end: c.end, min_area: c.min_area, roi_id: c.roi, run_id: c.run, level: c.level, show: c.view, ...(c.review === "all" ? { review_status: "" } : {}) }).filter(([, v]) => v));
  const narrowed = filter.size > 0;
  // What a person marked as not real is left out, as on the overview, unless it is asked for. The advanced list shows everything.
  if (!advanced && !["all", "rejected"].includes(c.review)) { filter.set("include_rejected", "false"); filter.set("include_resolved", "false"); }
  const { data, error, loading, reload } = useApi<Page<Row> & { area_ha: number }>(`/api/events?${filter}${filter.size ? "&" : ""}sort=${c.sort || "newest"}&page=${page}&page_size=25`);
  const [q, setQ] = useState(c.q);
  const [more, setMore] = useState(false);
  const [picked, setPicked] = useState<string[]>([]);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<ApiError | null>(null);
  useEffect(() => {
    if (q.trim() === c.q) return;
    const t = setTimeout(() => go({ q: q.trim() }), 300);
    return () => clearTimeout(t);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [q]);
  const detail = (id: string) => (advanced ? `/advanced/event/?id=${id}` : `/event/?id=${id}`);
  const download = (kind: string) => apiUrl(`/api/events/export/${kind}${filter.size ? `?${filter}` : ""}`);
  const pages = data ? Math.max(1, Math.ceil(data.total / data.page_size)) : 1;
  const families = c.family ? c.family.split(",") : [];
  const flip = (k: string) => go({ family: (families.includes(k) ? families.filter((x) => x !== k) : [...families, k]).join(","), category: "" });
  const on = picked.filter((id) => data?.items.some((e) => e.event_id === id));
  const markAll = async (review_status: string) => {
    setBusy(true); setErr(null);
    try { for (const id of on) await api(`/api/events/${id}`, { method: "PATCH", json: { review_status } }); setPicked([]); } catch (e) { setErr(e as ApiError); } finally { setBusy(false); reload(); }
  };
  const set = c.view || (c.review === "needs_more_evidence" ? "needs" : c.review) || "all";
  const extra = [c.region, c.category, c.level, c.start, c.end, c.min_area, c.state].filter(Boolean).length;
  return (
    <div>
      <PageHeader title={advanced ? "Event management" : "Changes"}
        description="Every change that was found, in one list. Open one to see its pictures, history and evidence."
        actions={<><span className="caption">Download this list:</span><LinkButton size="sm" href={download("csv")}>Table (CSV)</LinkButton><LinkButton size="sm" href={download("geojson")}>Map data (GeoJSON)</LinkButton><LinkButton size="sm" href={download("json")}>With history (JSON)</LinkButton></>} />

      <nav aria-label="Ready-made lists" className="-mt-1 mb-3 flex gap-6 overflow-x-auto border-b border-line text-body [scrollbar-width:none]">{SETS.map((x) => <button key={x.key} aria-current={set === x.key || undefined} onClick={() => go({ review: "", view: "", ...x.is })} className={`-mb-px whitespace-nowrap border-b-2 pb-2.5 ${set === x.key ? "border-accent font-semibold text-ink" : "border-transparent text-ink-2 hover:text-accent"}`}>{x.label}</button>)}</nav>
      <div className="mb-4 flex flex-wrap items-center gap-2.5">
        <input type="search" className="input !w-full sm:!w-72" aria-label="Search the changes" placeholder="Search by number, area or kind" value={q} maxLength={100} onChange={(e) => setQ(e.target.value)} />
        {FAMILIES.map((f) => <button key={f.key} aria-pressed={families.includes(f.key)} onClick={() => flip(f.key)} className={`inline-flex items-center h-[42px] gap-2 rounded-md border px-3.5 text-data ${families.includes(f.key) ? "border-accent bg-accent-wash font-medium text-ink" : "border-line-strong text-ink-2 hover:border-muted hover:text-ink"}`}><KindSign family={f.key} />{f.label}</button>)}
        <button className="h-[42px] rounded-md border border-line-strong px-3.5 text-data text-ink-2 hover:border-muted hover:text-ink" aria-expanded={more} onClick={() => setMore(!more)}>{more ? "Hide filters" : "More filters"}{extra ? ` (${extra})` : ""}</button>
        {(narrowed || q) && <button className="text-note text-accent" onClick={() => { setQ(""); router.replace(here, { scroll: false }); }}>Clear all filters</button>}
      </div>
      {(more || extra > 0) && <div className="panel mb-4 grid grid-cols-2 gap-3 p-3.5 md:grid-cols-4 xl:grid-cols-7">
        <Pick label="Area" value={c.region} onChange={(region) => go({ region, roi: "" })} options={(places.data?.items || []).map((a) => [a.name, a.name])} all="All areas" />
        <Pick label="Kind of change" value={c.category} onChange={(category) => go({ category, family: "" })} options={Object.entries(meta.data?.signal_labels || {})} all="All kinds" />
        <Pick label="Evidence" value={c.level} onChange={(level) => go({ level })} options={[["sure", "Some or strong"], ["high", "Strong"], ["medium", "Some"], ["low", "Weak"]]} all="Any" />
        {advanced && <Pick label="Lifecycle" value={c.state} onChange={(state) => go({ state })} options={(meta.data?.lifecycle_states || []).map((s) => [s, humanize(s)])} all="Any" />}
        <label className="block"><span className="label block">Seen from</span><input type="date" className="input" value={c.start} max={c.end || undefined} onChange={(e) => go({ start: e.target.value })} /></label>
        <label className="block"><span className="label block">Seen until</span><input type="date" className="input" value={c.end} min={c.start || undefined} onChange={(e) => go({ end: e.target.value })} /></label>
        <label className="block"><span className="label block">At least (ha)</span><input type="number" min={0} step={0.5} className="input" value={c.min_area} onChange={(e) => go({ min_area: e.target.value })} /></label>
        <label className="block"><span className="label block">Order</span><select className="input" value={c.sort || "newest"} onChange={(e) => go({ sort: e.target.value })}>{SORTS.map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select></label>
      </div>}
      {c.roi && <p className="caption mb-2">Showing one saved area. <button className="text-accent" onClick={() => go({ roi: "" })}>Show all areas</button></p>}

      {c.run && <p className="caption mb-2">Showing the changes that one analysis found or saw again. <button className="text-accent" onClick={() => go({ run: "" })}>Show all changes</button></p>}
      <ErrorPanel error={error} onRetry={reload} />
      {!data && loading && <Loading />}
      {data && data.total === 0 && <Empty title={narrowed ? "No change matches these filters" : "No change is stored yet"} action={narrowed ? undefined : <LinkButton href="/" variant="primary">Choose a place on the map</LinkButton>}>{narrowed ? "Remove a filter or widen the dates." : "Changes appear here as soon as an analysis finds some."}</Empty>}
      {data && data.total > 0 && (
        <section className={`panel ${loading ? "opacity-60" : ""}`}>
          <div className="flex min-h-[50px] flex-wrap items-center justify-between gap-2 border-b border-line px-4 py-2">
            <h2 className="text-body font-semibold">{PLAIN_COUNT(data.total)}, {fmt(data.area_ha, 1)} ha added up</h2>
            {on.length > 0 && <div className="flex flex-wrap items-center gap-2 text-note" role="group" aria-label="Decide about the marked changes"><span>{on.length} marked:</span><Button size="sm" disabled={busy} onClick={() => markAll("confirmed")}>Real</Button><Button size="sm" disabled={busy} onClick={() => markAll("rejected")}>Not real</Button><Button size="sm" disabled={busy} onClick={() => markAll("needs_more_evidence")}>Not sure</Button></div>}
          </div>
          {err && <div className="p-3"><ErrorPanel error={err} compact /></div>}
          <div className="overflow-x-auto"><table className="data">
            <thead><tr>{canEdit && <th className="w-8"><input type="checkbox" aria-label="Mark all on this page" checked={on.length === data.items.length} onChange={(e) => setPicked(e.target.checked ? data.items.map((x) => x.event_id) : [])} /></th>}<th>Change</th><th className="max-md:hidden">Area</th><Head sort={c.sort} go={go} up="largest" down="smallest" right>Size (ha)</Head><Head sort={c.sort} go={go} up="oldest">First seen</Head><Head sort={c.sort} go={go} up="newest">Last seen</Head><Head sort={c.sort} go={go} up="evidence">Evidence</Head><th className="!text-right max-lg:hidden">Dates <Info text="On how many image dates the change was seen. More dates make it more certain." /></th><th>Checked</th>{advanced && <th>Lifecycle</th>}<th><span className="sr-only">Open</span></th></tr></thead>
            <tbody>{data.items.map((e) => <tr key={e.event_id} className="clickable" onClick={() => router.push(detail(e.event_id))}>
              {canEdit && <td onClick={(x) => x.stopPropagation()}><input type="checkbox" aria-label={`Mark ${e.event_id}`} checked={picked.includes(e.event_id)} onChange={(x) => setPicked(x.target.checked ? [...picked, e.event_id] : picked.filter((i) => i !== e.event_id))} /></td>}
              <td className="min-w-[210px]"><span className="flex gap-2"><KindSign family={familyOf(e.change_category)} className="mt-[6px]" /><span><Link href={detail(e.event_id)} prefetch={false} onClick={(x) => x.stopPropagation()} className="font-medium">{kindOf(e.change_category, e.category_label)}</Link><span className="caption num block">{e.event_id}<span className="md:hidden">, {e.roi_name}</span></span></span></span></td>
              <td className="whitespace-nowrap max-md:hidden">{(([a, t]) => <>{a}{t && <span className="caption block">{t}</span>}</>)((e.roi_name || "").split(" · "))}</td><td className="num text-right">{fmt(e.affected_area_ha, 2)}</td><td className="whitespace-nowrap">{fmtDate(e.first_observed_at)}</td><td className="whitespace-nowrap">{fmtDate(e.last_observed_at)}</td>
              <td className="whitespace-nowrap">{e.level ? <span className="inline-flex items-center gap-1.5"><Steps n={e.level === "high" ? 3 : e.level === "medium" ? 2 : 1} />{{ low: "weak", medium: "some", high: "strong" }[e.level]}</span> : ""}</td>
              <td className="num text-right max-lg:hidden">{e.supporting_observation_dates}</td><td className="whitespace-nowrap"><span className={e.review_status === "confirmed" ? "font-medium text-ok" : e.review_status === "pending" ? "text-muted" : ""}>{WORD[e.review_status] || humanize(e.review_status)}</span>{e.assigned_to && <span className="caption block">given to {e.assigned_to}</span>}{e.dismissed && <span className="caption block">put aside</span>}</td>{advanced && <td><Status value={e.lifecycle_state} /></td>}
              <td><Link href={`/?event=${e.event_id}`} prefetch={false} onClick={(x) => x.stopPropagation()} className="whitespace-nowrap text-note no-underline">On the map</Link></td>
            </tr>)}</tbody></table></div>
          <div className="flex flex-wrap items-center gap-2 border-t border-line px-4 py-2.5 text-note">
            <Button size="sm" disabled={page <= 1} onClick={() => go({}, page - 1)}>Previous</Button>
            <span className="text-muted">Page {fmtInt(page)} of {fmtInt(pages)}</span>
            <Button size="sm" disabled={page >= pages} onClick={() => go({}, page + 1)}>Next</Button>
          </div>
        </section>
      )}
      {data && data.total > 0 && <Explain title="How to read this table">
        <p>The kind names the signal in the satellite data, for example vegetation loss. It is not a checked land-use class. “First seen” and “last seen” are the dates of the later image of the first and the last comparison. A change seen on one date only rests on a single pair of images.</p>
        <p>Evidence counts how many methods and dates agree. It is not a probability.</p>
      </Explain>}
    </div>
  );
}

function Head({ up, down = up, right, sort, go, children }: { up: string; down?: string; right?: boolean; sort: string; go: (c: Partial<Choice>) => void; children: React.ReactNode }) {
  const now = sort || "newest", is = now === up || now === down;
  return <th aria-sort={is ? (now === up ? "descending" : "ascending") : undefined} className={right ? "!text-right" : ""}><button onClick={() => go({ sort: now === up ? down : up })} className="font-semibold hover:text-accent">{children}<span aria-hidden className="ml-1 inline-block w-2 text-accent">{is ? (now === up ? "↓" : "↑") : ""}</span></button></th>;
}
function Pick({ label, value, onChange, options, all }: { label: string; value: string; onChange: (v: string) => void; options: [string, string][] | string[][]; all: string }) {
  return <label className="block"><span className="label block">{label}</span><select className="input" value={value} onChange={(e) => onChange(e.target.value)}><option value="">{all}</option>{options.map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select></label>;
}
