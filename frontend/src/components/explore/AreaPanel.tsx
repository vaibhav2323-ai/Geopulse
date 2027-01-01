"use client";
import { useRouter } from "next/navigation";
import { useState } from "react";
import JobProgress from "@/components/JobProgress";
import { Button, ErrorPanel, FlatSections, Note, Section } from "@/components/ui";
import { api, ApiError, apiUrl } from "@/lib/api";
import { useCanEdit } from "@/lib/auth";
import { FAMILIES, Family, Found, handOver, PickedArea } from "@/lib/explore";
import { fmt, fmtInt } from "@/lib/format";

type Started = { job_id: string; kind: string; url: string };

/** What can be done with a chosen area: see stored changes, look for new ones, predict, monitor. */
export default function AreaPanel({ area, found, onRename, onClear, onChanged, onCompare }: { area: PickedArea; found: Found | null; onRename: (n: string) => void; onClear: () => void; onChanged: () => void; onCompare: () => void }) {
  const router = useRouter();
  const canEdit = useCanEdit();
  const [since, setSince] = useState(new Date().getUTCFullYear() - 5);
  const [kinds, setKinds] = useState<Exclude<Family, "other">[]>(["building", "vegetation", "radar"]);
  const [place, setPlace] = useState<"building" | "site">("building");
  const [job, setJob] = useState<Started | null>(null);
  const [done, setDone] = useState<Started | null>(null);
  const [err, setErr] = useState<ApiError | null>(null);
  const [busy, setBusy] = useState(false);
  const [rep, setRep] = useState<{ job_id: string; report_id: string; ready: boolean } | null>(null);
  const report = async () => {
    setErr(null);
    try { setRep({ ...(await api<{ job_id: string; report_id: string }>("/api/actions/report", { method: "POST", json: { name: area.name.trim() || "Area", geometry: area.geometry } })), ready: false }); } catch (e) { setErr(e as ApiError); }
  };
  const [w, so, e, n] = area.bbox, side = Math.max((n - so) * 110.57, (e - w) * 111.32 * Math.cos(((so + n) / 2) * Math.PI / 180));
  const tiles = side > 14 ? Math.max(2, Math.round(area.km2 / 196)) : 0;
  const start = async () => {
    setBusy(true); setErr(null); setDone(null);
    try { setJob(await api<Started>("/api/actions/changes", { method: "POST", json: { name: area.name.trim() || "Area", geometry: area.geometry, start: `${since}-01-01`, kinds, place } })); } catch (e) { setErr(e as ApiError); } finally { setBusy(false); }
  };
  const go = (href: string) => { handOver(area); router.push(href); };
  return (
    <FlatSections.Provider value={true}>
      <div className="px-4 pb-3 pt-3">
        <div className="flex items-center justify-between"><span className="kicker">Selected area</span><button className="text-[13px] text-accent" onClick={onClear}>Clear</button></div>
        <input aria-label="Name of the area" className="mt-1 w-full rounded-[3px] border border-transparent bg-transparent text-[17px] font-semibold hover:border-line-strong" value={area.name} maxLength={100} onChange={(e) => onRename(e.target.value)} />
        <p className="num text-[13px] text-ink-2">{fmt(area.km2, area.km2 < 100 ? 1 : 0)} km²{found && <>, {found.total ? `${fmtInt(found.total)} stored change${found.total === 1 ? "" : "s"}` : "no stored changes yet"}</>}</p>
      </div>
      {canEdit && <Section title="Look for changes">
        {job ? <JobProgress id={job.job_id} onDone={(j) => { if (j.status === "succeeded") { setDone(job); onChanged(); } setJob(null); }} /> : <>
          <div className="flex flex-wrap gap-1.5">{FAMILIES.map((f) => { const on = kinds.includes(f.key); return <button key={f.key} aria-pressed={on} onClick={() => setKinds(on ? kinds.filter((k) => k !== f.key) : [...kinds, f.key])} className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 text-[12.5px] ${on ? "border-ink bg-white text-ink" : "border-line-strong text-muted"}`}><span aria-hidden className="h-2 w-2 rounded-full" style={{ background: on ? f.color : "transparent", boxShadow: `inset 0 0 0 1.5px ${f.color}` }} />{f.label}</button>; })}</div>
          <div className="mt-2.5 flex flex-wrap items-center gap-2 text-[13px]"><label className="flex items-center gap-2">Since<select className="input !w-auto !py-1" value={since} onChange={(e) => setSince(+e.target.value)}>{Array.from({ length: new Date().getUTCFullYear() - 2017 + 1 }, (_, i) => 2017 + i).map((y) => <option key={y}>{y}</option>)}</select></label>
            <Button variant="primary" size="sm" disabled={busy || !kinds.length} onClick={start}>{busy ? "Starting…" : "Find changes"}</Button></div>
          <label className="mt-2.5 flex items-center gap-2 text-[13px]">One change is<select className="input !w-auto !py-1" value={place} onChange={(e) => setPlace(e.target.value as typeof place)}><option value="building">one building or field</option><option value="site">a whole building site</option></select></label>
          <p className="caption mt-2">Compares one clear image per year from the clearest season here.{tiles > 0 && ` This area is large, so it is split into about ${tiles} parts that run one after another.`}</p>
          {area.km2 > 40000 && <div className="mt-2"><Note tone="warn">This would take very long on one server. Choose a smaller area, for example a city.</Note></div>}
        </>}
        {done && <p className="mt-2 text-[13px] text-ok" role="status">Finished. New changes are on the map. <a href={done.url}>Open the full result</a></p>}
        <div className="mt-2"><ErrorPanel error={err} compact /></div>
      </Section>}
      <Section title="More for this area">
        <div className="flex flex-wrap gap-2">
          <Button size="sm" onClick={onCompare}>Compare two dates</Button>
          {canEdit && <><Button size="sm" disabled={!found?.total || (!!rep && !rep.ready)} title={found?.total ? undefined : "A report needs stored changes. Look for changes first."} onClick={report}>Make a report</Button><Button size="sm" onClick={() => go("/predictions/")}>Predict growth</Button><Button size="sm" onClick={() => go("/monitoring/")}>Check it regularly</Button><Button size="sm" onClick={() => go("/new/")}>Detailed analysis</Button></>}
        </div>
        {rep && !rep.ready && <div className="mt-3"><JobProgress id={rep.job_id} onDone={(j) => setRep(j.status === "succeeded" ? { ...rep, ready: true } : null)} /></div>}
        {rep?.ready && <p className="mt-3 text-[13px]" role="status">The report is ready. <a href={apiUrl(`/api/area-reports/${rep.report_id}/report.html`)} target="_blank" rel="noreferrer">Open it</a> or <a href={apiUrl(`/api/area-reports/${rep.report_id}/report.pdf?download=true`)}>download the PDF</a>.</p>}
      </Section>
    </FlatSections.Provider>
  );
}
