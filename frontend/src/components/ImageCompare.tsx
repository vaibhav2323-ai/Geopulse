"use client";
import { useState } from "react";
import { fmtDate } from "@/lib/format";
import { Segmented } from "./ui";

function Tag({ text, date, side }: { text: string; date: string; side: "left" | "right" }) {
  return (
    <span className={`absolute top-2 ${side === "left" ? "left-2" : "right-2"} rounded-[3px] bg-white/90 px-1.5 py-0.5 text-[11.5px] font-semibold text-ink shadow-sm`}>
      {text} · {fmtDate(date)}
    </span>
  );
}

// Before/after viewer for two PNG layers rendered on the same analysis grid (identical bounds), so pixels align exactly.
export function ImageCompare({ before, after, beforeDate, afterDate, overlay, overlayLabel, modes = ["side", "swipe"] }: {
  before: string; after: string; beforeDate: string; afterDate: string; overlay?: string; overlayLabel?: string;
  modes?: ("side" | "swipe")[];
}) {
  const [mode, setMode] = useState<"side" | "swipe">(modes[0]);
  const [pos, setPos] = useState(50);
  const [showOverlay, setShowOverlay] = useState(false);
  const img = "block h-auto w-full select-none [image-rendering:pixelated]";
  return (
    <div>
      <div className="mb-2 flex flex-wrap items-center gap-3">
        {modes.length > 1 && (
          <Segmented label="Comparison view" value={mode} onChange={setMode} options={[{ key: "side", label: "Side by side" }, { key: "swipe", label: "Swipe" }]} />
        )}
        {overlay && (
          <label className="flex items-center gap-1.5 text-[13px]">
            <input type="checkbox" checked={showOverlay} onChange={(e) => setShowOverlay(e.target.checked)} /> Show {overlayLabel || "change overlay"} on the later image
          </label>
        )}
      </div>
      {mode === "side" ? (
        <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
          <figure className="relative overflow-hidden rounded-[4px] border border-line bg-[#eef0f2]">
            {/* eslint-disable-next-line @next/next/no-img-element */}
            <img src={before} alt={`Earlier image, ${beforeDate}`} className={img} />
            <Tag text="EARLIER" date={beforeDate} side="left" />
          </figure>
          <figure className="relative overflow-hidden rounded-[4px] border border-line bg-[#eef0f2]">
            {/* eslint-disable-next-line @next/next/no-img-element */}
            <img src={after} alt={`Later image, ${afterDate}`} className={img} />
            {overlay && showOverlay && (
              // eslint-disable-next-line @next/next/no-img-element
              <img src={overlay} alt="" className={`${img} absolute inset-0`} />
            )}
            <Tag text="LATER" date={afterDate} side="left" />
          </figure>
        </div>
      ) : (
        <div>
          <div className="relative mx-auto max-w-[720px] overflow-hidden rounded-[4px] border border-line bg-[#eef0f2]">
            {/* eslint-disable-next-line @next/next/no-img-element */}
            <img src={after} alt={`Later image, ${afterDate}`} className={img} />
            {overlay && showOverlay && (
              // eslint-disable-next-line @next/next/no-img-element
              <img src={overlay} alt="" className={`${img} absolute inset-0`} />
            )}
            {/* eslint-disable-next-line @next/next/no-img-element */}
            <img src={before} alt={`Earlier image, ${beforeDate}`} className={`${img} absolute inset-0`} style={{ clipPath: `inset(0 ${100 - pos}% 0 0)` }} />
            <div aria-hidden className="absolute inset-y-0 w-0.5 bg-white shadow" style={{ left: `${pos}%` }} />
            <Tag text="EARLIER" date={beforeDate} side="left" />
            <Tag text="LATER" date={afterDate} side="right" />
          </div>
          <input type="range" min={0} max={100} value={pos} onChange={(e) => setPos(+e.target.value)} aria-label="Swipe position: left shows the earlier image" className="mx-auto mt-2 block w-full max-w-[720px] accent-[#0e6178]" />
        </div>
      )}
    </div>
  );
}
