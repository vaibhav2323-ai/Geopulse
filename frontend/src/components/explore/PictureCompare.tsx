"use client";
import { useState } from "react";
import { fmtDate } from "@/lib/format";

/** Earlier and later satellite picture of the same square, compared with a divider. Both come from the backend on one grid. */
export default function PictureCompare({ before, after, label, children }: { children?: React.ReactNode; before: { url: string; date: string }; after: { url: string; date: string }; label: string }) {
  const [at, setAt] = useState(50);
  const [ready, setReady] = useState<Record<string, "ok" | "bad">>({});
  const mark = (u: string, s: "ok" | "bad") => setReady((r) => (r[u] === s ? r : { ...r, [u]: s }));
  const waiting = !ready[before.url] || !ready[after.url];
  const bad = ready[before.url] === "bad" || ready[after.url] === "bad";
  const drag = (e: React.PointerEvent<HTMLDivElement>) => {
    if (e.type === "pointermove" && !e.buttons) return;
    e.currentTarget.setPointerCapture(e.pointerId);
    const r = e.currentTarget.getBoundingClientRect();
    setAt(Math.min(100, Math.max(0, (100 * (e.clientX - r.left)) / r.width)));
  };
  const img = "absolute inset-0 h-full w-full select-none object-cover";
  return (
    <div className="relative aspect-square w-full cursor-ew-resize touch-none overflow-hidden rounded-[4px] bg-[#dfe4e8]" onPointerDown={drag} onPointerMove={drag}
      role="slider" tabIndex={0} aria-label={`${label}: earlier picture on the left of the divider`} aria-valuenow={Math.round(at)} aria-valuemin={0} aria-valuemax={100}
      onKeyDown={(e) => { if (e.key === "ArrowLeft") setAt((v) => Math.max(0, v - 5)); if (e.key === "ArrowRight") setAt((v) => Math.min(100, v + 5)); }}>
      {/* eslint-disable-next-line @next/next/no-img-element */}
      <img key={after.url} src={after.url} alt={`${label}, ${after.date}`} draggable={false} className={img} onLoad={() => mark(after.url, "ok")} onError={() => mark(after.url, "bad")} />
      {/* eslint-disable-next-line @next/next/no-img-element */}
      <img key={`b${before.url}`} src={before.url} alt={`${label}, ${before.date}`} draggable={false} className={img} style={{ clipPath: `inset(0 ${100 - at}% 0 0)` }} onLoad={() => mark(before.url, "ok")} onError={() => mark(before.url, "bad")} />
      {!waiting && !bad && children}
      {!waiting && !bad && <div aria-hidden className="absolute inset-y-0 w-[2px] -translate-x-1/2 bg-white shadow-[0_0_0_1px_rgba(22,33,46,.3)]" style={{ left: `${at}%` }} />}
      <span className="absolute left-2 top-2 rounded-[3px] bg-ink/85 px-1.5 py-0.5 text-[11.5px] text-white">{fmtDate(before.date)}</span>
      <span className="absolute right-2 top-2 rounded-[3px] bg-ink/85 px-1.5 py-0.5 text-[11.5px] text-white">{fmtDate(after.date)}</span>
      {(waiting || bad) && <span className="absolute inset-x-0 bottom-3 mx-auto w-fit max-w-[85%] rounded-[3px] bg-white/95 px-2.5 py-1 text-center text-[12.5px] text-ink-2" role="status">{bad ? "This picture could not be read. Choose another date." : "Reading the satellite archive…"}</span>}
    </div>
  );
}
