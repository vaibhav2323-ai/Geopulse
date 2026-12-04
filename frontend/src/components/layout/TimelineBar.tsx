import { Pause, Play, SkipBack, SkipForward } from "lucide-react";
import { useEffect, useMemo } from "react";
import { useRunJob } from "@/api/hooks";
import { Tip } from "@/components/ui/tooltip";
import { cn, fmtDate } from "@/lib/utils";
import { useStore } from "@/state/store";

/** Bottom timeline: real image dates only (analysed run dates, or found images before a run), date selection,
 * comparison A/B markers and playback through the analysed dates. */
export function TimelineBar() {
  const { s, d } = useStore();
  const job = useRunJob(s.runId);
  const runDates = job.data?.status === "completed" ? job.data.summary?.dates ?? [] : [];
  const found = useMemo(() => (s.search?.observations ?? []).map((o) => ({ date: o.date, id: o.item_id, cloud: o.cloud_cover_pct })), [s.search]);
  const all = [...runDates, ...found.map((f) => f.date)];
  const t0 = all.length ? Date.parse(all.reduce((a, b) => (a < b ? a : b))) : 0;
  const t1 = all.length ? Date.parse(all.reduce((a, b) => (a > b ? a : b))) : 1;
  const pos = (iso: string) => (t1 === t0 ? 50 : 2 + 96 * ((Date.parse(iso) - t0) / (t1 - t0)));
  const selected = new Set(s.selectedIds);

  useEffect(() => {
    if (!s.playing || runDates.length < 2) return;
    const t = setInterval(() => {
      const i = s.mapDate ? runDates.indexOf(s.mapDate) : -1;
      d({ type: "set", patch: { mapDate: runDates[(i + 1) % runDates.length] } });
    }, 1600);
    return () => clearInterval(t);
  }, [s.playing, s.mapDate, runDates.join(), d]);

  const step = (k: number) => {
    if (!runDates.length) return;
    const i = s.mapDate ? runDates.indexOf(s.mapDate) : 0;
    d({ type: "set", patch: { mapDate: runDates[Math.min(runDates.length - 1, Math.max(0, i + k))], playing: false } });
  };
  const years = all.length ? Array.from({ length: new Date(t1).getUTCFullYear() - new Date(t0).getUTCFullYear() + 2 }, (_, i) => new Date(t0).getUTCFullYear() + i) : [];

  return (
    <footer className="flex h-[74px] items-stretch gap-3 border-t border-line bg-surface px-3" aria-label="Timeline" data-testid="timeline">
      <div className="flex items-center gap-1">
        <button type="button" aria-label="Previous date" className="rounded-sm p-1 hover:bg-surface-2 disabled:opacity-40" disabled={!runDates.length} onClick={() => step(-1)}><SkipBack className="size-3.5" /></button>
        <button type="button" aria-label={s.playing ? "Pause" : "Play"} data-testid="play" className="rounded-sm p-1 hover:bg-surface-2 disabled:opacity-40" disabled={runDates.length < 2} onClick={() => d({ type: "set", patch: { playing: !s.playing } })}>
          {s.playing ? <Pause className="size-4" /> : <Play className="size-4" />}
        </button>
        <button type="button" aria-label="Next date" className="rounded-sm p-1 hover:bg-surface-2 disabled:opacity-40" disabled={!runDates.length} onClick={() => step(1)}><SkipForward className="size-3.5" /></button>
      </div>
      <div className="flex w-[150px] flex-col justify-center text-[11px]">
        <span className="tm-label">Map date</span>
        <span className="tm-num text-[12.5px] text-fg">{s.mapDate ? fmtDate(s.mapDate) : "–"}</span>
        {s.cmpA && s.cmpB && <span className="tm-num text-fg-dim">A {fmtDate(s.cmpA)} · B {fmtDate(s.cmpB)}</span>}
      </div>
      <div className="relative min-w-0 flex-1">
        {!all.length && <div className="flex h-full items-center text-[11.5px] text-fg-dim">Image dates appear here after a satellite image search.</div>}
        {years.map((y) => {
          const iso = `${y}-01-01`; const x = pos(iso);
          return x >= 0 && x <= 100 ? <div key={y} className="absolute bottom-1 top-2 border-l border-line/70" style={{ left: `${x}%` }}><span className="tm-num absolute -top-0.5 left-1 text-[9.5px] text-fg-dim">{y}</span></div> : null;
        })}
        <div className="absolute left-0 right-0 top-[44px] h-px bg-line" />
        {found.map((f) => (
          <Tip key={f.id} content={`${fmtDate(f.date)} · cloud ${f.cloud?.toFixed(1) ?? "–"} % · ${selected.has(f.id) ? "selected" : "found, not selected"}`}>
            <span className={cn("absolute top-[40px] size-[7px] -translate-x-1/2 rounded-full", selected.has(f.id) ? "bg-accent" : "bg-fg-dim/60")} style={{ left: `${pos(f.date)}%` }} />
          </Tip>
        ))}
        {runDates.map((dt) => (
          <button type="button" key={dt} data-testid={`tl-${dt}`} onClick={() => d({ type: "set", patch: { mapDate: dt, playing: false } })}
            className={cn("absolute top-[18px] -translate-x-1/2 rounded-sm border px-1 text-[10px] tm-num",
              s.mapDate === dt ? "border-accent bg-accent/20 text-fg" : "border-line bg-surface-2 text-fg-muted hover:text-fg")}
            style={{ left: `${pos(dt)}%` }} title={`Show ${fmtDate(dt)} on the map`}>
            {dt === s.cmpA ? "A " : dt === s.cmpB ? "B " : ""}{dt.slice(2, 10)}
          </button>
        ))}
      </div>
      <div className="flex w-[120px] flex-col justify-center gap-1 text-[11px]">
        <button type="button" className="rounded-sm border border-line px-1.5 py-0.5 text-left hover:bg-surface-2 disabled:opacity-40" disabled={!s.mapDate || !runDates.length || runDates.indexOf(s.mapDate) === runDates.length - 1}
          onClick={() => d({ type: "set", patch: { cmpA: s.mapDate } })}>Set as A (earlier)</button>
        <button type="button" className="rounded-sm border border-line px-1.5 py-0.5 text-left hover:bg-surface-2 disabled:opacity-40" disabled={!s.mapDate || !runDates.length || runDates.indexOf(s.mapDate) === 0}
          onClick={() => d({ type: "set", patch: { cmpB: s.mapDate } })}>Set as B (later)</button>
      </div>
    </footer>
  );
}
