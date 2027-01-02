"use client";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import JobProgress from "@/components/JobProgress";
import { Button, ErrorPanel, FlatSections, Loading, Note, Section } from "@/components/ui";
import { api, ApiError, apiUrl } from "@/lib/api";
import { useCanEdit } from "@/lib/auth";
import { AreaOverview, FAMILIES, Family, handOver, PickedArea, ScanStatus } from "@/lib/explore";
import { fmt } from "@/lib/format";
import type { Geometry } from "@/lib/types";
import AreaAnswer from "./AreaAnswer";

const USUAL: Exclude<Family, "other">[] = ["building", "vegetation", "radar"];
/** "about 25 minutes", "about 3 hours" */
export const howLong = (min: number) => (min < 2 ? "about a minute" : min < 90 ? `about ${min < 10 ? min : Math.round(min / 5) * 5} minutes` : `about ${Math.round(min / 60)} hours`);

/** What can be done with a chosen area: read the short answer, scan what was not scanned yet, make a report, predict, monitor. */
export default function AreaPanel({ area, version, onRename, onClear, onChanged, onCompare, onMissing, onSelect }: {
  area: PickedArea; version: number; onRename: (n: string) => void; onClear: () => void; onChanged: () => void; onCompare: () => void; onMissing: (g: Geometry | null) => void; onSelect: (id: string) => void;
}) {
  const router = useRouter();
  const canEdit = useCanEdit();
  const [since, setSince] = useState(new Date().getUTCFullYear() - 5);
  const [kinds, setKinds] = useState(USUAL);
  const [place, setPlace] = useState<"building" | "site">("building");
  const [state, setState] = useState<ScanStatus | null>(null);
  const [answer, setAnswer] = useState<AreaOverview | null>(null);
  const [job, setJob] = useState<string | null>(null);
  const [done, setDone] = useState(false);
  const [err, setErr] = useState<ApiError | null>(null);
  const [busy, setBusy] = useState(false);
  const [rep, setRep] = useState<{ job_id: string; report_id: string; ready: boolean } | null>(null);
  const name = area.name.trim() || "Area";
  const key = JSON.stringify({ geometry: area.geometry, start: `${since}-01-01`, kinds });
  useEffect(() => {
    let alive = true;
    const t = setTimeout(() => {
      api<ScanStatus>("/api/scan/status", { method: "POST", body: key, headers: { "Content-Type": "application/json" } }).then((s) => { if (!alive) return; setState(s); onMissing(s.missing_geometry); if (s.job) setJob(s.job.job_id); }).catch((e: ApiError) => alive && setErr(e));
    }, 150);
    return () => { alive = false; clearTimeout(t); };
  }, [key, version, onMissing]);
  useEffect(() => () => onMissing(null), [onMissing]);
  useEffect(() => {
    let alive = true;
    api<AreaOverview>("/api/events/overview", { method: "POST", json: { geometry: area.geometry, name } }).then((o) => alive && setAnswer(o)).catch((e: ApiError) => alive && setErr(e));
    return () => { alive = false; };
    // the name alone changes nothing that is worth asking again for while somebody types
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [area.geometry, version]);
  const report = async () => {
    setErr(null);
    try { setRep({ ...(await api<{ job_id: string; report_id: string }>("/api/actions/report", { method: "POST", json: { name, geometry: area.geometry } })), ready: false }); } catch (e) { setErr(e as ApiError); }
  };
  const start = async (onlyMissing: boolean) => {
    setBusy(true); setErr(null); setDone(false);
    try { setJob((await api<{ job_id: string }>("/api/actions/changes", { method: "POST", json: { name, geometry: area.geometry, start: `${since}-01-01`, kinds, place, only_missing: onlyMissing } })).job_id); } catch (e) { setErr(e as ApiError); } finally { setBusy(false); }
  };
  const step = useCallback(() => onChanged(), [onChanged]);
  const go = (href: string) => { handOver(area); router.push(href); };
  const s = state, some = !!s && (s.share > 0 || s.seen_share > 0), long = (s?.minutes || 0) >= 90;
  return (
    <FlatSections.Provider value={true}>
      <div className="px-4 pb-3 pt-3">
        <div className="flex items-center justify-between"><span className="kicker">Selected area</span><button className="text-[14px] text-accent" onClick={onClear}>Clear</button></div>
        <input aria-label="Name of the area" className="mt-1 w-full rounded-[5px] border border-transparent bg-transparent text-[20px] font-semibold hover:border-line-strong" value={area.name} maxLength={100} onChange={(e) => onRename(e.target.value)} />
        <p className="num text-[14px] text-ink-2">{fmt(area.km2, area.km2 < 100 ? 1 : 0)} km²{s && !s.too_large && <>, {s.complete ? "all of it scanned" : s.share > 0 ? `${s.share < 0.01 ? "less than 1" : Math.min(99, Math.round(100 * s.share))} % scanned` : s.seen_share > 0 ? "scanned only in part" : "not scanned yet"}</>}</p>
        {s && !s.too_large && <div className="mt-1.5 h-1.5 overflow-hidden rounded-full bg-line" role="img" aria-label={`${Math.round(100 * s.share)} % of the area is scanned`}><div className="h-full bg-ok" style={{ width: `${100 * s.share}%` }} /></div>}
      </div>
      {canEdit && <Section title={job ? "The scan is running" : s?.complete ? "This area is scanned" : some ? "Scan the rest" : "Scan this area"}>
        {job ? <JobProgress id={job} onStep={step} onDone={(j) => { setJob(null); if (j.status === "succeeded") setDone(true); onChanged(); }} /> : !s ? <Loading label="Checking what was scanned…" /> : s.too_large ? <Note tone="warn">This area is too large for one scan. One scan covers up to {fmt(s.max_km2, 0)} km². Choose one town or district in it.</Note> : <>
          {!s.complete && <p className="text-[14.5px]">{some ? <>The grey part of the map was not scanned{s.share > 0 ? "" : " in full"} for this period: {fmt(s.missing_km2 || 0, 0)} km². </> : "Nobody has looked at this area for this period. "}The scan goes piece by piece ({s.missing_parts} {s.missing_parts === 1 ? "piece" : "pieces"}, {howLong(s.minutes || 1)} on this server) and shows every change it finds on the map.</p>}
          {s.complete && <p className="text-[14.5px]">Every part was scanned for this period. Scan it again only if you want other years or other kinds of change.</p>}
          {long && !s.complete && <div className="mt-2"><Note tone="warn">This takes long. A smaller area, for example one town, is ready sooner.</Note></div>}
          <div className="mt-2.5 flex flex-wrap items-center gap-2">
            {!s.complete && <Button variant="primary" size="sm" disabled={busy || !kinds.length} onClick={() => start(true)}>{busy ? "Starting…" : s.share > 0 ? "Scan the rest" : "Scan the whole area"}</Button>}
            {s.complete && <Button size="sm" disabled={busy || !kinds.length} onClick={() => start(false)}>{busy ? "Starting…" : "Scan again"}</Button>}
          </div>
          <details className="mt-2.5 text-[14px]"><summary className="text-accent">Options</summary>
            <div className="mt-2 flex flex-wrap gap-1.5">{FAMILIES.map((f) => { const on = kinds.includes(f.key); return <button key={f.key} aria-pressed={on} onClick={() => setKinds(on ? kinds.filter((k) => k !== f.key) : [...kinds, f.key])} className={`inline-flex h-8 items-center gap-1.5 rounded-[8px] border px-2.5 text-[13.5px] font-medium ${on ? "border-ink bg-white text-ink" : "border-line-strong text-muted"}`}><span aria-hidden className="h-2.5 w-2.5 rounded-[3px]" style={{ background: on ? f.color : "transparent", boxShadow: `inset 0 0 0 1.5px ${f.color}` }} />{f.label}</button>; })}</div>
            <label className="mt-2 flex items-center gap-2">Since<select className="input !w-auto !py-1" value={since} onChange={(e) => setSince(+e.target.value)}>{Array.from({ length: new Date().getUTCFullYear() - 2017 + 1 }, (_, i) => 2017 + i).map((y) => <option key={y}>{y}</option>)}</select></label>
            <label className="mt-2 flex items-center gap-2">One change is<select className="input !w-auto !py-1" value={place} onChange={(e) => setPlace(e.target.value as typeof place)}><option value="building">one building or field</option><option value="site">a whole building site</option></select></label>
            <p className="caption mt-2">Compares one clear image per year from the clearest season here.</p>
          </details>
        </>}
        {done && <p className="mt-2 text-[14px] text-ok" role="status">The scan is finished. Every change it found is on the map.</p>}
        <div className="mt-2"><ErrorPanel error={err} compact /></div>
      </Section>}
      {answer && (answer.counts.changes > 0 || !canEdit) && <Section title="Short answer"><AreaAnswer o={answer} onSelect={onSelect} /></Section>}
      <Section title="More for this area">
        <div className="flex flex-wrap gap-2">
          <Button size="sm" onClick={onCompare}>Compare two dates</Button>
          {canEdit && <><Button size="sm" disabled={!answer?.counts.changes || (!!rep && !rep.ready)} title={answer?.counts.changes ? undefined : "A report needs stored changes. Scan the area first."} onClick={report}>Make a report</Button><Button size="sm" onClick={() => go("/agent/")}>Investigate</Button><Button size="sm" onClick={() => go("/predictions/")}>Predict growth</Button><Button size="sm" onClick={() => go("/monitoring/")}>Check it regularly</Button><Button size="sm" onClick={() => go("/new/")}>Detailed analysis</Button></>}
        </div>
        {rep && !rep.ready && <div className="mt-3"><JobProgress id={rep.job_id} onDone={(j) => setRep(j.status === "succeeded" ? { ...rep, ready: true } : null)} /></div>}
        {rep?.ready && <p className="mt-3 text-[14px]" role="status">The report is ready. <a href={apiUrl(`/api/area-reports/${rep.report_id}/report.html`)} target="_blank" rel="noreferrer">Open it</a> or <a href={apiUrl(`/api/area-reports/${rep.report_id}/report.pdf?download=true`)}>download the PDF</a>.</p>}
      </Section>
    </FlatSections.Provider>
  );
}
