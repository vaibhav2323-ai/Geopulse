"use client";
import { ReactNode, useEffect, useRef, useState } from "react";
import { Segmented } from "@/components/ui";
import Icon from "@/components/Icon";
import { fmtDate } from "@/lib/format";

export type How = "slider" | "beside" | "fade" | "before" | "after";
type Pic = { url: string; date: string };
type Look = { z: number; x: number; y: number };        // how much larger, and which point (0 to 1) stands in the middle
const HOW: { key: How; label: string }[] = [{ key: "slider", label: "Slider" }, { key: "beside", label: "Side by side" }, { key: "fade", label: "Fade" }];
const MOST = 8, WHOLE: Look = { z: 1, x: 0.5, y: 0.5 };
const keep = ({ z, x, y }: Look): Look => { const m = 0.5 / z, c = (v: number) => Math.min(1 - m, Math.max(m, v)); return { z, x: c(x), y: c(y) }; };
const Tag = ({ d, right }: { d: string; right?: boolean }) => <span className={`num absolute top-2.5 rounded-[6px] bg-ink/90 px-2.5 py-1 text-[14px] font-semibold text-white ${right ? "right-2.5" : "left-2.5"}`}>{fmtDate(d)}</span>;

/** Earlier and later picture of the same ground: with a divider, side by side, or fading over. Both come from the server on one grid, and `children` (the outlines) lies over them.
 *  The pictures can be enlarged up to eight times and moved, both together, and opened over the whole window. `how` fixes the way from outside. `ratio`: width by height. */
export default function PictureCompare({ before, after, label, children, how, ratio = 1, choose = false }: { children?: ReactNode; before: Pic; after: Pic; label: string; how?: How; ratio?: number; choose?: boolean }) {
  const [at, setAt] = useState(50);
  const [own, setOwn] = useState<How>("slider");
  const [look, setLook] = useState<Look>(WHOLE);
  const [big, setBig] = useState(false);
  const [ready, setReady] = useState<Record<string, "ok" | "bad">>({});
  const grab = useRef<{ x: number; y: number; look: Look } | null>(null);
  const box = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!big) return;
    const key = (e: KeyboardEvent) => e.key === "Escape" && setBig(false);
    const old = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    document.addEventListener("keydown", key);
    box.current?.focus();
    return () => { document.body.style.overflow = old; document.removeEventListener("keydown", key); };
  }, [big]);
  const way = how || own;
  const mark = (u: string, s: "ok" | "bad") => setReady((r) => (r[u] === s ? r : { ...r, [u]: s }));
  const needed = way === "before" ? [before] : way === "after" ? [after] : [before, after];
  const waiting = needed.some((p) => !ready[p.url]), bad = needed.some((p) => ready[p.url] === "bad"), good = !waiting && !bad;
  const zoom = (f: number, px = look.x, py = look.y) => setLook((l) => { const z = Math.min(MOST, Math.max(1, l.z * f)); return keep({ z, x: px + (l.x - px) * (l.z / z), y: py + (l.y - py) * (l.z / z) }); });
  const point = (e: { clientX: number; clientY: number; currentTarget: HTMLElement }) => { const r = e.currentTarget.getBoundingClientRect(); return { u: (e.clientX - r.left) / r.width, v: (e.clientY - r.top) / r.height, r }; };
  const on = {
    onPointerDown: (e: React.PointerEvent<HTMLElement>) => {
      e.currentTarget.setPointerCapture(e.pointerId);
      if (look.z > 1 && !(e.target as HTMLElement).closest("[data-divider]")) { grab.current = { x: e.clientX, y: e.clientY, look }; return; }
      grab.current = null;
      if (way === "slider") setAt(Math.min(100, Math.max(0, 100 * point(e).u)));
    },
    onPointerMove: (e: React.PointerEvent<HTMLElement>) => {
      if (!e.buttons) return;
      const { u, r } = point(e), g = grab.current;
      if (g) setLook(keep({ z: g.look.z, x: g.look.x - (e.clientX - g.x) / r.width / g.look.z, y: g.look.y - (e.clientY - g.y) / r.height / g.look.z }));
      else if (way === "slider") setAt(Math.min(100, Math.max(0, 100 * u)));
    },
    onPointerUp: () => { grab.current = null; },
    onDoubleClick: (e: React.MouseEvent<HTMLElement>) => { const { u, v } = point(e); zoom(2, look.x + (u - 0.5) / look.z, look.y + (v - 0.5) / look.z); },
  };
  const move = { transform: `scale(${look.z}) translate(${(0.5 - look.x) * 100}%, ${(0.5 - look.y) * 100}%)`, imageRendering: look.z >= 3 ? ("pixelated" as const) : undefined };
  const layer = (p: Pic, style?: React.CSSProperties) => (
    <div key={p.url} className="absolute inset-0 overflow-hidden" style={style}><div className="absolute inset-0" style={move}>
      {/* eslint-disable-next-line @next/next/no-img-element */}
      <img src={p.url} alt={`${label}, ${p.date}`} draggable={false} className={`absolute inset-0 h-full w-full select-none object-cover ${ready[p.url] === "bad" ? "invisible" : ""}`} onLoad={() => mark(p.url, "ok")} onError={() => mark(p.url, "bad")} /></div></div>);
  const lines = good && children && <div className="pointer-events-none absolute inset-0 overflow-hidden"><div className="absolute inset-0" style={move}>{children}</div></div>;
  const note = (waiting || bad) && <span className="absolute inset-x-0 bottom-3 mx-auto w-fit max-w-[85%] rounded-[6px] bg-white/95 px-2.5 py-1 text-center text-[13.5px] text-ink-2" role="status">{bad ? "This picture could not be read. Choose another date." : "Reading the satellite archive…"}</span>;
  const shape = { aspectRatio: ratio, ...(big ? { width: `min(100%, calc((100dvh - 120px) * ${ratio * (way === "beside" ? 2 : 1)}))`, marginInline: "auto" } : {}) };
  const frame = `relative w-full overflow-hidden rounded-[9px] bg-[#dfe4e8] ${look.z > 1 ? "cursor-grab touch-none active:cursor-grabbing" : ""}`;
  const pictures = way === "beside" ? (
    <div className="grid grid-cols-2 gap-1.5" style={big ? { width: shape.width, marginInline: "auto" } : undefined}>{[before, after].map((p) => <figure key={p.url} className={frame} style={{ aspectRatio: ratio }} {...on}>{layer(p)}{lines}<Tag d={p.date} />{p === before && note}</figure>)}</div>
  ) : way === "before" || way === "after" ? (
    <figure className={frame} style={shape} {...on}>{layer(needed[0])}{lines}<Tag d={needed[0].date} />{note}</figure>
  ) : way === "fade" ? (
    <div><figure className={frame} style={shape} {...on}>{layer(before)}{layer(after, { opacity: at / 100 })}{lines}<Tag d={before.date} /><Tag d={after.date} right />{note}</figure>
      <input type="range" min={0} max={100} value={at} onChange={(e) => setAt(+e.target.value)} className="mt-2 w-full accent-[#0e6178]" aria-label={`${label}: fades from the earlier to the later picture`} /></div>
  ) : (
    <div className={`${frame} ${look.z > 1 ? "" : "cursor-ew-resize touch-pan-y"}`} style={shape} {...on}
      role="slider" tabIndex={0} aria-label={`${label}: earlier picture on the left of the divider`} aria-valuenow={Math.round(at)} aria-valuemin={0} aria-valuemax={100}
      onKeyDown={(e) => { if (e.key === "ArrowLeft") setAt((v) => Math.max(0, v - 5)); if (e.key === "ArrowRight") setAt((v) => Math.min(100, v + 5)); if (e.key === "+") zoom(1.5); if (e.key === "-") zoom(1 / 1.5); }}>
      {layer(after)}{layer(before, { clipPath: `inset(0 ${100 - at}% 0 0)` })}{lines}
      {good && <div data-divider className="absolute inset-y-0 w-9 -translate-x-1/2 cursor-ew-resize touch-none" style={{ left: `${at}%` }}><span aria-hidden className="absolute inset-y-0 left-1/2 w-[2px] -translate-x-1/2 bg-white shadow-[0_0_0_1px_rgba(22,33,46,.3)]" /><span aria-hidden className="absolute left-1/2 top-1/2 flex h-10 w-10 -translate-x-1/2 -translate-y-1/2 items-center justify-center rounded-full bg-white text-ink shadow-float"><Icon name="left" size={15} /><Icon name="right" size={15} /></span></div>}
      <Tag d={before.date} /><Tag d={after.date} right />{note}
    </div>
  );
  const tool = "flex h-8 min-w-8 items-center justify-center border-r border-line px-2 text-[15px] text-ink last:border-r-0 hover:bg-wash disabled:text-line-strong";
  return (
    <div ref={box} tabIndex={big ? -1 : undefined} role={big ? "dialog" : undefined} aria-modal={big || undefined} aria-label={big ? label : undefined} className={big ? "fixed inset-0 z-[70] overflow-auto bg-white p-3 outline-none md:p-5" : ""}>
      <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
        {choose && !how ? <Segmented label="How to compare" value={own} onChange={(v) => setOwn(v)} options={HOW} /> : <span />}
        <div className="flex overflow-hidden rounded-[8px] border border-line-strong bg-white" role="group" aria-label="Size of the pictures">
          <button type="button" className={tool} aria-label="Smaller" disabled={look.z <= 1} onClick={() => zoom(1 / 1.5)}>−</button>
          <button type="button" className={`${tool} num !min-w-12 !px-1 !text-[13px]`} aria-label="Show the whole picture" title="Show the whole picture" onClick={() => setLook(WHOLE)}>{Math.round(look.z * 100)} %</button>
          <button type="button" className={tool} aria-label="Larger" disabled={look.z >= MOST} onClick={() => zoom(1.5)}>+</button>
          <button type="button" className={`${tool} !text-[13.5px]`} aria-label={big ? "Close" : "Full window"} title={big ? "Close" : "Full window"} onClick={() => setBig(!big)}>{big ? <><Icon name="close" size={16} /><span className="ml-1">Close</span></> : <Icon name="fit" size={16} />}</button>
        </div>
      </div>
      {pictures}
      {look.z > 1 && <p className="caption mt-1.5">Drag to move. Enlarging shows the pixels of the satellite more clearly. It adds no detail.</p>}
    </div>
  );
}
