"use client";
import { useState } from "react";
import { Segmented } from "@/components/ui";
import { fmtDate } from "@/lib/format";

export type How = "slider" | "beside" | "fade" | "before" | "after";
type Pic = { url: string; date: string };
const HOW: { key: How; label: string }[] = [{ key: "slider", label: "Slider" }, { key: "beside", label: "Side by side" }, { key: "fade", label: "Fade" }];
const Tag = ({ d, right }: { d: string; right?: boolean }) => <span className={`absolute top-2 rounded-[3px] bg-shade/85 px-1.5 py-0.5 text-[11.5px] text-white ${right ? "right-2" : "left-2"}`}>{fmtDate(d)}</span>;

/** Earlier and later picture of the same ground: with a divider, side by side, or fading over. Both come from the server on one grid, `children` (the outlines) lies over them.
 *  `how` fixes the way from outside, for pages with more choices. `ratio`: width by height of the pictures. */
export default function PictureCompare({ before, after, label, children, how, ratio = 1, choose = false }: { children?: React.ReactNode; before: Pic; after: Pic; label: string; how?: How; ratio?: number; choose?: boolean }) {
  const [at, setAt] = useState(50);
  const [own, setOwn] = useState<How>("slider");
  const [ready, setReady] = useState<Record<string, "ok" | "bad">>({});
  const way = how || own;
  const mark = (u: string, s: "ok" | "bad") => setReady((r) => (r[u] === s ? r : { ...r, [u]: s }));
  const needed = way === "before" ? [before] : way === "after" ? [after] : [before, after];
  const waiting = needed.some((p) => !ready[p.url]), bad = needed.some((p) => ready[p.url] === "bad");
  const drag = (e: React.PointerEvent<HTMLDivElement>) => {
    if (e.type === "pointermove" && !e.buttons) return;
    e.currentTarget.setPointerCapture(e.pointerId);
    const r = e.currentTarget.getBoundingClientRect();
    setAt(Math.min(100, Math.max(0, (100 * (e.clientX - r.left)) / r.width)));
  };
  const img = (p: Pic, style?: React.CSSProperties) => (
    // eslint-disable-next-line @next/next/no-img-element
    <img key={p.url} src={p.url} alt={`${label}, ${p.date}`} draggable={false} className={`absolute inset-0 h-full w-full select-none object-cover ${ready[p.url] === "bad" ? "invisible" : ""}`} style={style} onLoad={() => mark(p.url, "ok")} onError={() => mark(p.url, "bad")} />);
  const note = (waiting || bad) && <span className="absolute inset-x-0 bottom-3 mx-auto w-fit max-w-[85%] rounded-[3px] bg-paper/95 px-2.5 py-1 text-center text-[12.5px] text-ink-2" role="status">{bad ? "This picture could not be read. Choose another date." : "Reading the satellite archive…"}</span>;
  const frame = "relative w-full overflow-hidden rounded-[4px] bg-line", shape = { aspectRatio: ratio }, good = !waiting && !bad;
  const pictures = way === "beside" ? (
    <div className="grid grid-cols-2 gap-1.5">{[before, after].map((p) => <figure key={p.url} className={frame} style={shape}>{img(p)}{good && children}<Tag d={p.date} />{p === before && note}</figure>)}</div>
  ) : way === "before" || way === "after" ? (
    <figure className={frame} style={shape}>{img(needed[0])}{good && children}<Tag d={needed[0].date} />{note}</figure>
  ) : way === "fade" ? (
    <div><figure className={frame} style={shape}>{img(before)}{img(after, { opacity: at / 100 })}{good && children}<Tag d={before.date} /><Tag d={after.date} right />{note}</figure>
      <input type="range" min={0} max={100} value={at} onChange={(e) => setAt(+e.target.value)} className="mt-2 w-full accent-[var(--color-accent)]" aria-label={`${label}: fades from the earlier to the later picture`} /></div>
  ) : (
    <div className={`${frame} cursor-ew-resize touch-pan-y`} style={shape} onPointerDown={drag} onPointerMove={drag}
      role="slider" tabIndex={0} aria-label={`${label}: earlier picture on the left of the divider`} aria-valuenow={Math.round(at)} aria-valuemin={0} aria-valuemax={100}
      onKeyDown={(e) => { if (e.key === "ArrowLeft") setAt((v) => Math.max(0, v - 5)); if (e.key === "ArrowRight") setAt((v) => Math.min(100, v + 5)); }}>
      {img(after)}{img(before, { clipPath: `inset(0 ${100 - at}% 0 0)` })}
      {good && children}
      {good && <div aria-hidden className="absolute inset-y-0 w-[2px] -translate-x-1/2 bg-white shadow-[0_0_0_1px_rgba(22,33,46,.3)]" style={{ left: `${at}%` }}><span className="absolute left-1/2 top-1/2 flex h-7 w-7 -translate-x-1/2 -translate-y-1/2 items-center justify-center rounded-full bg-white text-[13px] text-[#13202b] shadow-[0_0_0_1px_rgba(22,33,46,.35)]">⇔</span></div>}
      <Tag d={before.date} /><Tag d={after.date} right />{note}
    </div>
  );
  return <div>{choose && !how && <div className="mb-2"><Segmented label="How to compare" value={own} onChange={(v) => setOwn(v)} options={HOW} /></div>}{pictures}</div>;
}
