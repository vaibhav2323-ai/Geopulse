"use client";
import { useEffect, useState } from "react";
import { Button, Loading, Note } from "@/components/ui";
import type { Bbox, Geometry } from "@/lib/types";
import { fmtDate } from "@/lib/format";
import { bestPair, Sharp, sharpPictures, tileUrl, WAYBACK_CREDIT, Window } from "@/lib/wayback";
import Outline from "./Outline";

const day = (p: Sharp) => (p.taken ? fmtDate(p.taken) : `day unknown, published ${fmtDate(p.published)}`);

/** The same spot in high-resolution pictures, older and newer. They only help a person to look. GeoPulse finds changes in the Sentinel pictures. */
export default function SharpPictures({ bbox, geometry, began, last }: { bbox: Bbox; geometry?: Geometry; began?: string | null; /** Newest day on which the change was seen. */ last?: string | null }) {
  const [open, setOpen] = useState(false);
  const lon = (bbox[0] + bbox[2]) / 2, lat = (bbox[1] + bbox[3]) / 2;
  return (
    <div className="mt-3">
      <Button size="sm" variant={open ? undefined : "primary"} onClick={() => setOpen(!open)} aria-expanded={open}>{open ? "Hide the sharp pictures" : "See it sharp"}</Button>
      {!open && <p className="caption mt-1">Shows this spot in high-resolution pictures, older and newer ones.</p>}
      {open && <div className="mt-2"><Loaded bbox={bbox} geometry={geometry} began={began} last={last} />
        <p className="caption mt-1.5">Also look at it in <a href={`https://livingatlas.arcgis.com/wayback/#mapCenter=${lon.toFixed(5)}%2C${lat.toFixed(5)}%2C17&mode=explore`} target="_blank" rel="noreferrer noopener">Esri Wayback</a> or <a href={`https://www.google.com/maps/@${lat.toFixed(6)},${lon.toFixed(6)},400m/data=!3m1!1e3`} target="_blank" rel="noreferrer noopener">Google Maps</a>.</p></div>}
    </div>
  );
}

function Loaded({ bbox, geometry, began, last }: { bbox: Bbox; geometry?: Geometry; began?: string | null; last?: string | null }) {
  const [got, setGot] = useState<{ window: Window; pictures: Sharp[] } | null>(null);
  const [bad, setBad] = useState(false);
  const [own, setOwn] = useState<[number, number] | null>(null);      // the two that a person chose, by their id, because the list still grows
  const [all, setAll] = useState(false);
  const key = bbox.join();
  useEffect(() => {
    const stop = new AbortController();
    sharpPictures(key.split(",").map(Number) as Bbox, stop.signal, (g) => { if (!stop.signal.aborted) setGot(g); }).then((g) => { setGot(g); setAll(true); }).catch(() => { if (!stop.signal.aborted) setBad(true); });
    return () => stop.abort();
  }, [key]);
  if (bad) return <Note tone="warn">The archive of sharp pictures did not answer. The links below show the same spot.</Note>;
  if (!got) return <Loading label="Looking for sharp pictures of this spot…" />;
  const p = got.pictures;
  if (!p.length) return <Note>There is no sharp picture of this spot in the archive.</Note>;
  const at = own?.map((id) => p.findIndex((x) => x.id === id)) as [number, number] | undefined, pick = at && at[0] >= 0 && at[1] >= 0 ? at : bestPair(p, began);
  const setPick = ([i, j]: [number, number]) => setOwn([p[i].id, p[j].id]);
  const a = p[pick[0]], b = p[pick[1]], newest = p[p.length - 1];
  return (
    <div>
      {p.length > 1 && a !== b ? <Compare w={got.window} a={a} b={b} geometry={geometry} /> : <One w={got.window} p={b} geometry={geometry} />}
      {p.length > 1 && <div className="mt-2 grid grid-cols-2 gap-2">
        <Choose label="Earlier" items={p} from={0} to={pick[1]} value={pick[0]} onChange={(v) => setPick([v, pick[1]])} />
        <Choose label="Later" items={p} from={pick[0] + 1} to={p.length} value={pick[1]} onChange={(v) => setPick([pick[0], v])} />
      </div>}
      <Sources rows={(a !== b ? [a, b] : [b]).map((x) => ({ date: day(x), source: x.source || "World Imagery", detail: x.metres ? `${x.metres < 1 ? x.metres.toFixed(2).replace(/0$/, "") : Math.round(x.metres)} m per pixel` : "sharpness not stated" }))} />
      {!all && <p className="caption mt-1.5" role="status">Looking for more days…</p>}
      {all && p.length === 1 && <p className="caption mt-1.5">Only one sharp picture exists here, taken {day(b)}.</p>}
      {all && last && newest.taken && newest.taken < last && <p className="mt-1.5 text-[13.5px] text-warn">The newest sharp picture is older than the change as it was last seen ({fmtDate(last)}), so the change may be missing in it.</p>}
      <p className="caption mt-1.5">These pictures are only for looking. GeoPulse finds changes in Sentinel pictures. The edge of the change can be off by about 10 m. {WAYBACK_CREDIT}.</p>
    </div>
  );
}

/** "sentinel-2a" as people write it. */
export const platformName = (p: string | null | undefined, sensor: string) => (p ? p.replace(/^sentinel-(\d)([a-z]?)$/, (_, n, l) => `Sentinel-${n}${l.toUpperCase()}`) : sensor === "radar" ? "Sentinel-1" : "Sentinel-2");
/** Where each picture comes from and how good it is. */
export function Sources({ rows }: { rows: { date: string; source: string; detail: string }[] }) {
  return <dl className="mt-3 text-[14px]" aria-label="Source and quality of the pictures">{rows.map((r, n) => <div key={n} className="grid grid-cols-[64px_minmax(0,1fr)] gap-x-3 border-t border-line py-1.5"><dt className="text-ink-2">{rows.length > 1 ? (n ? "Later" : "Earlier") : "Picture"}</dt><dd><span className="num font-medium">{r.date}</span><span className="caption block">{r.source}, {r.detail}</span></dd></div>)}</dl>;
}

function Choose({ label, items, from, to, value, onChange }: { label: string; items: Sharp[]; from: number; to: number; value: number; onChange: (i: number) => void }) {
  return <label className="text-[13px] text-ink-2">{label}<select className="input mt-0.5 !py-1 !text-[14px]" value={value} onChange={(e) => onChange(+e.target.value)}>{items.map((p, i) => i >= from && i < to && <option key={p.id} value={i}>{day(p)}</option>)}</select></label>;
}

/** Three by three tiles of one version, as a square. */
function Tiles({ w, p }: { w: Window; p: Sharp }) {
  return <>{Array.from({ length: w.n * w.n }, (_, i) => { const c = i % w.n, r = Math.floor(i / w.n), s = 100 / w.n; return (
    // eslint-disable-next-line @next/next/no-img-element
    <img key={`${p.id}-${i}`} src={tileUrl(p, w.z, w.x + c, w.y + r)} alt="" draggable={false} referrerPolicy="origin" className="absolute select-none" style={{ left: `${c * s}%`, top: `${r * s}%`, width: `${s + 0.05}%`, height: `${s + 0.05}%` }} />); })}</>;
}
const SQUARE = "relative aspect-square w-full overflow-hidden rounded-[6px] bg-[#dfe4e8]";
const Day = ({ p, right }: { p: Sharp; right?: boolean }) => <span className={`absolute top-2 rounded-[5px] bg-ink/85 px-1.5 py-0.5 text-[13px] text-white ${right ? "right-2" : "left-2"}`}>{day(p)}</span>;

function One({ w, p, geometry }: { w: Window; p: Sharp; geometry?: Geometry }) {
  return <div className={SQUARE} role="img" aria-label={`Sharp picture, ${day(p)}`}><Tiles w={w} p={p} /><Outline geometry={geometry} bbox={w.bbox} /><Day p={p} /></div>;
}

function Compare({ w, a, b, geometry }: { w: Window; a: Sharp; b: Sharp; geometry?: Geometry }) {
  const [at, setAt] = useState(50);
  const drag = (e: React.PointerEvent<HTMLDivElement>) => {
    if (e.type === "pointermove" && !e.buttons) return;
    e.currentTarget.setPointerCapture(e.pointerId);
    const r = e.currentTarget.getBoundingClientRect();
    setAt(Math.min(100, Math.max(0, (100 * (e.clientX - r.left)) / r.width)));
  };
  return (
    <div className={`${SQUARE} cursor-ew-resize touch-none`} onPointerDown={drag} onPointerMove={drag} role="slider" tabIndex={0} aria-label="Sharp pictures: the earlier one is on the left of the divider" aria-valuenow={Math.round(at)} aria-valuemin={0} aria-valuemax={100}
      onKeyDown={(e) => { if (e.key === "ArrowLeft") setAt((v) => Math.max(0, v - 5)); if (e.key === "ArrowRight") setAt((v) => Math.min(100, v + 5)); }}>
      <Tiles w={w} p={b} />
      <div className="absolute inset-0" style={{ clipPath: `inset(0 ${100 - at}% 0 0)` }}><div className="absolute inset-0 bg-[#dfe4e8]" /><Tiles w={w} p={a} /></div>
      <Outline geometry={geometry} bbox={w.bbox} />
      <div aria-hidden className="absolute inset-y-0 w-[2px] -translate-x-1/2 bg-white shadow-[0_0_0_1px_rgba(22,33,46,.3)]" style={{ left: `${at}%` }} />
      <Day p={a} /><Day p={b} right />
    </div>
  );
}
