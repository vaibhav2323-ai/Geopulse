"use client";
import Link from "@/components/Link";
import { useRouter, useSearchParams } from "next/navigation";
import { useEffect, useMemo, useState } from "react";
import PictureCompare, { type How } from "@/components/explore/PictureCompare";
import PlaceSearch, { Place } from "@/components/PlaceSearch";
import { Button, Empty, ErrorPanel, LinkButton, Loading, PageHeader, Segmented } from "@/components/ui";
import { ApiError, apiUrl } from "@/lib/api";
import { familyColor, LEVEL, openOnMap, PictureFrame, PictureImage } from "@/lib/explore";
import { fmt, fmtDate, fmtInt } from "@/lib/format";
import { useApi } from "@/lib/hooks";
import type { Bbox, ChangeEvent, Geometry } from "@/lib/types";

type Near = { frame: PictureFrame; image: PictureImage };
type Drawn = { total: number; items: { event_id: string; family: string; name: string; area_ha: number; level: "low" | "medium" | "high" | null; first: string; last: string; geometry: Geometry }[] };
const ago = (years: number, months = 0) => { const d = new Date(Date.now() - 3 * 86400000); d.setUTCFullYear(d.getUTCFullYear() - years, d.getUTCMonth() - months); return d.toISOString().slice(0, 10); };
const QUICK: [string, string, string][] = [["6 months", ago(0, 6), ago(0)], ["1 year", ago(1), ago(0)], ["3 years", ago(3), ago(0)], ["6 years", ago(6), ago(0)]];
const MAX_KM = 58;
const km = ([w, s, e, n]: Bbox) => Math.max((e - w) * 111.3 * Math.cos(((s + n) * Math.PI) / 360), (n - s) * 110.6);
/** The archive draws views of up to 60 km. A larger area is looked at in its middle. */
const fit = (b: Bbox): Bbox => { const k = km(b); if (k <= MAX_KM) return b; const f = MAX_KM / k / 2, x = (b[0] + b[2]) / 2, y = (b[1] + b[3]) / 2, w = (b[2] - b[0]) * f, h = (b[3] - b[1]) * f; return [x - w, y - h, x + w, y + h]; };
const text = (b: Bbox) => b.map((v) => v.toFixed(5)).join(",");

/** Two dates of one place. The server picks the clearest satellite image near each date and draws both on the same grid. Everything stands in the address, so a comparison can be sent to somebody. */
export default function Compare() {
  const router = useRouter(), params = useSearchParams();
  const id = params.get("event"), name = params.get("name") || "", b = params.get("bbox");
  const a0 = params.get("a") || "", b0 = params.get("b") || "";
  const ev = useApi<ChangeEvent>(id && !b ? `/api/events/${id}` : null);
  const areas = useApi<{ items: { name: string; events: number; bbox: Bbox }[] }>("/api/areas");
  const [how, setHow] = useState<How>("slider");
  const [lines, setLines] = useState(true);
  const box = useMemo<Bbox | null>(() => { if (b) { const v = b.split(",").map(Number); return v.length === 4 && v.every(Number.isFinite) ? fit(v as Bbox) : null; } if (ev.data?.bbox) { const [w, s, e, n] = ev.data.bbox, g = 0.006; return [w - g, s - g, e + g, n + g]; } return null; }, [b, ev.data]);
  const from = a0 || ev.data?.onset_window?.after || ago(3), to = b0 || (id && ev.data?.last_observed_at) || ago(0);
  const title = name || (ev.data ? ev.data.category_label.replace(/ \(.*\)$/, "") : "");
  const go = (next: Record<string, string>) => { const q = new URLSearchParams([...params.entries()].filter(([k]) => !(k in next))); Object.entries(next).forEach(([k, v]) => v && q.set(k, v)); router.replace(`/compare/?${q}`, { scroll: false }); };
  const pick = (n: string, x: Bbox) => go({ name: n, bbox: text(x), event: "" });
  const only = areas.data?.items.length === 1 ? areas.data.items[0] : null;
  useEffect(() => { if (only && !id && !b) pick(only.name, only.bbox); }, [only?.name, id, b]); // eslint-disable-line react-hooks/exhaustive-deps
  const q = (d: string) => (box && from < to ? `bbox=${text(box)}&date=${d}` : null);
  const A = useApi<Near>(q(from) && `/api/map/picture?${q(from)}`), B = useApi<Near>(q(to) && `/api/map/picture?${q(to)}`);
  const ready = A.data && B.data && !A.loading && !B.loading, same = ready && A.data!.image.date === B.data!.image.date;
  const drawn = useApi<Drawn>(ready && lines ? `/api/map/outlines?bbox=${A.data!.frame.bbox.join(",")}&start=${A.data!.image.date}&end=${B.data!.image.date}` : null);
  const err = (A.error || B.error || ev.error) as ApiError | null;
  return (
    <div>
      <PageHeader title="Compare two dates" description="The clearest satellite images near the two dates, on the same piece of ground. No analysis is needed."
        actions={box && <><Button size="sm" onClick={() => openOnMap({ name: title || "Compared area", bbox: box }, (x) => router.push(x))}>Open this area on the map</Button>{id && <LinkButton size="sm" href={`/event/?id=${id}`}>Back to the change</LinkButton>}</>} />
      <div className="panel mb-4 grid gap-x-4 gap-y-3 p-4 md:grid-cols-[minmax(0,1.3fr)_minmax(0,1fr)_150px_150px]">
        <PlaceSearch label="Place" placeholder="Search a place" onPick={(p: Place) => pick(p.name, p.bbox)} />
        <label className="block"><span className="label block">Or a scanned area</span><select className="input" value={areas.data?.items.some((x) => x.name === name) ? name : ""} onChange={(e) => { const x = areas.data?.items.find((i) => i.name === e.target.value); if (x) pick(x.name, x.bbox); }}><option value="">Choose…</option>{areas.data?.items.map((x) => <option key={x.name}>{x.name}</option>)}</select></label>
        <Day label="Earlier date" value={from} max={to} onPick={(v) => go({ a: v, b: to })} />
        <Day label="Later date" value={to} min={from} max={ago(0)} onPick={(v) => go({ a: from, b: v })} />
        <p className="text-[14px] text-ink-2 md:col-span-4">Quick choice: {QUICK.map(([l, x, y]) => <button key={l} className={`mr-3 ${from === x && to === y ? "font-semibold text-ink" : "text-accent"}`} onClick={() => go({ a: x, b: y })}>last {l}</button>)}</p>
      </div>
      {err && <ErrorPanel error={err} onRetry={() => { A.reload(); B.reload(); }} />}
      {!id && !b && <Empty title="Choose a place first">Search any place, or take an area that was scanned already. {areas.data?.items.slice(0, 4).map((x) => <button key={x.name} className="mx-1 text-accent" onClick={() => pick(x.name, x.bbox)}>{x.name}</button>)}</Empty>}
      {box && !err && !ready && <div className="panel px-4"><Loading label="Looking for clear images near the two dates…" /></div>}
      {ready && (
        <div className="grid grid-cols-1 items-start gap-4 lg:grid-cols-[minmax(0,1fr)_320px]">
          <section className="panel p-4" aria-label="Pictures">
            <div className="mb-3 flex flex-wrap items-center gap-x-4 gap-y-2">
              <Segmented label="How to compare" value={how} onChange={setHow} options={[{ key: "slider", label: "Slider" }, { key: "beside", label: "Side by side" }, { key: "fade", label: "Fade" }, { key: "before", label: "Earlier" }, { key: "after", label: "Later" }]} />
              <label className="flex items-center gap-2 text-[14px]"><input type="checkbox" checked={lines} onChange={(e) => setLines(e.target.checked)} />Outline the found changes</label>
            </div>
            {same ? <p className="text-[14.5px] text-ink-2">The same image, {fmtDate(A.data!.image.date)}, is the clearest near both dates. Choose dates that lie further apart.</p>
              : <div className={how === "beside" ? "" : "mx-auto max-w-[calc(100dvh-210px)] min-w-[min(100%,420px)]"}><PictureCompare how={how} label="Satellite picture" before={{ url: apiUrl(`/api/map/picture.jpg?${q(from)}`), date: A.data!.image.date }} after={{ url: apiUrl(`/api/map/picture.jpg?${q(to)}`), date: B.data!.image.date }}>{lines && drawn.data && <Lines d={drawn.data} bbox={A.data!.frame.bbox} />}</PictureCompare></div>}
            <p className="caption mt-2">Sentinel-2 true colour, {fmt(A.data!.frame.side_km, 1)} km wide, 10 m per pixel at best. Copernicus Sentinel data.</p>
          </section>
          <aside className="space-y-4">
            <section className="panel p-4 text-[14.5px]"><h2 className="mb-2 text-[17px] font-semibold">The two images</h2><dl className="space-y-2">{([["Earlier", A.data!, from], ["Later", B.data!, to]] as const).map(([l, x, asked]) => <div key={l}><dt className="text-ink-2">{l}</dt><dd><strong className="font-semibold">{fmtDate(x.image.date)}</strong>{x.image.date !== asked && <span className="text-ink-2">, the clearest near {fmtDate(asked)}</span>}{x.image.cloud_pct !== null && x.image.cloud_pct !== undefined && <span className="caption block">{fmt(x.image.cloud_pct, 0)}% cloud in the whole scene{x.image.platform ? `, ${x.image.platform}` : ""}</span>}</dd></div>)}</dl>
              {season(A.data!.image.date, B.data!.image.date) && <p className="mt-3 border-t border-line pt-2.5 text-[14px] text-warn">The images come from different seasons. Fields and trees look different for that reason alone.</p>}</section>
            {lines && <section className="panel p-4"><h2 className="text-[17px] font-semibold">Changes found in between</h2>
              {!drawn.data ? <Loading label="Reading the stored changes…" /> : !drawn.data.total ? <p className="mt-1 text-[14px] text-ink-2">None is stored for this place and time. A picture alone does not search for changes, a scan does.</p> : <>
                <p className="caption">{fmtInt(drawn.data.total)} in this picture, the most important first.</p>
                <ul className="mt-2 max-h-[420px] divide-y divide-line overflow-auto">{drawn.data.items.slice(0, 40).map((x) => <li key={x.event_id} className="py-1.5 text-[14px]"><Link prefetch={false} href={`/event/?id=${x.event_id}`} className="flex gap-2 text-ink no-underline hover:text-accent"><span aria-hidden className="mt-[7px] h-2.5 w-2.5 shrink-0 rounded-full" style={{ background: familyColor(x.family) }} /><span>{x.name}<span className="caption block">{fmt(x.area_ha, 1)} ha{x.level ? `, ${LEVEL[x.level].toLowerCase()}` : ""}</span></span></Link></li>)}</ul></>}
            </section>}
          </aside>
        </div>)}
    </div>
  );
}

const season = (a: string, b: string) => { const d = Math.abs(+a.slice(5, 7) - +b.slice(5, 7)); return Math.min(d, 12 - d) > 2; };
/** Changes the address only when the date is complete, not with every key. */
function Day({ label, value, min, max, onPick }: { label: string; value: string; min?: string; max?: string; onPick: (v: string) => void }) {
  const [v, setV] = useState(value);
  // eslint-disable-next-line react-hooks/set-state-in-effect
  useEffect(() => setV(value), [value]);
  const done = () => { if (v !== value && /^(201[5-9]|20[2-9]\d)-\d\d-\d\d$/.test(v) && (!min || v > min) && (!max || v <= max)) onPick(v); };
  return <label className="block"><span className="label block">{label}</span><input type="date" className="input" value={v} min={min || "2015-07-01"} max={max} onChange={(e) => setV(e.target.value)} onBlur={done} onKeyDown={(e) => e.key === "Enter" && done()} /></label>;
}
function Lines({ d, bbox: [w, s, e, n] }: { d: Drawn; bbox: Bbox }) {
  return <svg aria-hidden viewBox="0 0 1000 1000" preserveAspectRatio="none" className="pointer-events-none absolute inset-0 h-full w-full" fill="none" strokeLinejoin="round">
    {d.items.map((x) => { const p = ((x.geometry.type === "Polygon" ? [x.geometry.coordinates] : x.geometry.coordinates) as number[][][][]).flat().map((r) => `M${r.map(([a, b]) => `${((1000 * (a - w)) / (e - w)).toFixed(1)} ${((1000 * (n - b)) / (n - s)).toFixed(1)}`).join("L")}Z`).join(""); return <g key={x.event_id}><path d={p} stroke="#fff" strokeOpacity={0.8} strokeWidth={3.5} vectorEffect="non-scaling-stroke" /><path d={p} stroke={familyColor(x.family)} strokeWidth={2} strokeDasharray={x.level === "low" ? "4 3" : undefined} vectorEffect="non-scaling-stroke" /></g>; })}
  </svg>;
}
