"use client";
import { useEffect, useMemo, useState } from "react";
import Outline from "./Outline";
import PictureCompare from "./PictureCompare";
import SharpPictures, { platformName, Sources } from "./SharpPictures";
import { Button, ErrorPanel, Info, Loading, Section, Segmented } from "@/components/ui";
import { type ApiError, apiUrl } from "@/lib/api";
import { EventImages, MapPictures } from "@/lib/explore";
import { fmt, fmtDate } from "@/lib/format";
import { useApi } from "@/lib/hooks";
import type { Bbox, ChangeEvent, Geometry } from "@/lib/types";

type Answer = { data: EventImages | null; error: ApiError | null; loading: boolean };

/** Earlier and later satellite picture of one change. `onMapPictures` also offers them to the map beside it. `first`: the list of images, when the page has already asked for it. */
export function Pictures({ id, onMapPictures, shown = false, first, choose = true }: { choose?: boolean; id: string; onMapPictures?: (p: MapPictures | null) => void; shown?: boolean; first?: Answer }) {
  const [want, setWant] = useState<"" | "optical" | "radar">("");
  const own = useApi<EventImages>(want || !first ? `/api/events/${id}/images${want ? `?sensor=${want}` : ""}` : null);
  const { data, error, loading } = want || !first ? own : first;
  const [pick, setPick] = useState<{ a: string; b: string }>({ a: "", b: "" });
  const [outline, setOutline] = useState(true);
  const dates = data?.images.map((i) => i.date) || [];
  const a = dates.includes(pick.a) ? pick.a : dates[0], b = dates.includes(pick.b) ? pick.b : dates[dates.length - 1];
  const url = (d: string) => apiUrl(`/api/events/${id}/image?sensor=${data!.sensor}&date=${d}`);
  const both = data && a && b && a !== b;
  const label = data?.sensor === "radar" ? "Radar picture" : "Satellite picture";
  const key = both ? `${data.sensor}|${a}|${b}` : "";
  useEffect(() => {
    if (shown && both) onMapPictures?.({ frame: data.frame, before: { url: url(a), date: a }, after: { url: url(b), date: b }, label });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key]);
  return (
    <div>
      <div className="mb-2 flex items-center justify-between gap-2">
        {onMapPictures && <h3 className="text-[17px] font-semibold">Pictures</h3>}
        <span className="ml-auto" /><Segmented label="Kind of picture" value={want || data?.sensor || "optical"} onChange={(v) => setWant(v)} options={[{ key: "optical", label: "Optical" }, { key: "radar", label: "Radar" }]} />
        {both && onMapPictures && <Button size="sm" variant={shown ? "primary" : "secondary"} onClick={() => onMapPictures(shown ? null : { frame: data.frame, before: { url: url(a), date: a }, after: { url: url(b), date: b }, label })}>{shown ? "Remove from map" : "Show on the map"}</Button>}
      </div>
      <ErrorPanel error={error} compact />
      {loading && <Loading label={want ? "Looking for clear images near these dates…" : "Loading the dates…"} />}
      {!loading && both && <>
        <PictureCompare before={{ url: url(a), date: a }} after={{ url: url(b), date: b }} label={label} choose={choose}>{outline && <Outline geometry={data.geometry} bbox={data.frame.bbox} />}</PictureCompare>
        <div className="mt-2 grid grid-cols-2 gap-2">
          <DateSelect label="Earlier" dates={dates.filter((d) => d < b)} value={a} onChange={(v) => setPick({ a: v, b })} />
          <DateSelect label="Later" dates={dates.filter((d) => d > a)} value={b} onChange={(v) => setPick({ a, b: v })} />
        </div>
        <Sources rows={[a, b].map((d) => data.images.find((x) => x.date === d)!).map((x) => ({ date: fmtDate(x.date), source: platformName(x.platform, data.sensor), detail: x.cloud_pct === null || x.cloud_pct === undefined ? "10 m per pixel" : `10 m per pixel, ${fmt(x.cloud_pct, 0)} % cloud in the whole scene` }))} />
        <label className="mt-2 flex items-center gap-2 text-[13.5px]"><input type="checkbox" checked={outline} onChange={(e) => setOutline(e.target.checked)} />Show the edge of the change</label>
        <p className="caption mt-1.5">{data.frame.side_km} km wide, {data.sensor === "radar" ? "Sentinel-1 radar. Bright means a rough or built surface." : "Sentinel-2 true colour, 10 m per pixel. A house is one or two pixels wide."}</p>
      </>}
      {!loading && data?.sharp && data.geometry && <SharpPictures bbox={edges(data.geometry)} geometry={data.geometry} began={dates[0]} last={dates[dates.length - 1]} />}
      {!loading && data?.note && <p className="caption mt-1.5">{data.note}</p>}
      {!loading && data && !both && !data.note && <p className="caption">Only one image date is stored for this sensor.</p>}
    </div>
  );
}

const edges = (g: Geometry): Bbox => {
  const p = ((g.type === "Polygon" ? [g.coordinates] : g.coordinates) as number[][][][]).flat(2), x = p.map((c) => c[0]), y = p.map((c) => c[1]);
  return [Math.min(...x), Math.min(...y), Math.max(...x), Math.max(...y)];
};

function DateSelect({ label, dates, value, onChange }: { label: string; dates: string[]; value: string; onChange: (v: string) => void }) {
  return <label className="text-[13px] text-ink-2">{label}<select className="input mt-0.5 !py-1 !text-[14px]" value={value} onChange={(e) => onChange(e.target.value)}>{dates.map((d) => <option key={d} value={d}>{fmtDate(d)}</option>)}</select></label>;
}

/** When the change was seen, by which method, and how large each time. */
export function Course({ ev }: { ev: ChangeEvent }) {
  const rows = useMemo(() => {
    const m = new Map<string, { date: string; before: string; ha: number; methods: Set<string> }>();
    for (const d of ev.detection_records) {
      const r = m.get(d.after.date) || { date: d.after.date, before: d.before.date, ha: 0, methods: new Set<string>() };
      const how = d.index === "sar" ? "radar" : d.index === "cnn" ? "neural network" : d.index.toUpperCase();
      r.ha = Math.max(r.ha, d.area_ha); r.methods.add(how); m.set(d.after.date, r);
    }
    return [...m.values()].sort((a, b) => a.date.localeCompare(b.date));
  }, [ev]);
  const top = Math.max(...rows.map((r) => r.ha), 0.01);
  const [all, setAll] = useState(false);
  const shown = all ? rows : rows.slice(-6);
  return (
    <Section title={<>History of this place<Info text="Each line is one comparison of two images in which the change was seen. The bar is the largest patch found on that date." /></>}>
      <ol className="space-y-2">
        {shown.map((r) => <li key={r.date} className="grid grid-cols-[88px_1fr] items-baseline gap-2 text-[14px]"><span className="num whitespace-nowrap">{fmtDate(r.date)}</span><span><span className="flex items-center gap-2"><span className="h-1.5 rounded-[1px] bg-accent" style={{ width: `${Math.max(2, 60 * Math.sqrt(r.ha / top))}%` }} /><span className="num whitespace-nowrap text-[13.5px]">{r.ha < 0.1 ? "under 0.1" : fmt(r.ha, r.ha < 10 ? 1 : 0)} ha</span></span><span className="caption">{[...r.methods].join(", ")}, compared with {fmtDate(r.before)}</span></span></li>)}
      </ol>
      {rows.length > 6 && <button className="mt-2 text-[13.5px] text-accent" onClick={() => setAll(!all)}>{all ? "Show the latest only" : `Show all ${rows.length} dates`}</button>}
    </Section>
  );
}
