"use client";
import StaticMap, { boxOf } from "@/components/StaticMap";
import { Kind } from "@/components/Insight";
import Link from "@/components/Link";
import { useRouter, useSearchParams } from "next/navigation";
import { ReactNode, useEffect, useState } from "react";
import AreaChooser, { Area } from "@/components/AreaChooser";
import type { Claim, ClaimSet } from "@/components/Claims";
import AreaAnswer, { Sureness } from "@/components/explore/AreaAnswer";
import { Thumbs } from "@/components/explore/Sites";
import type { AreaOverview, LookAt } from "@/lib/explore";
import JobProgress from "@/components/JobProgress";
import { Button, ErrorPanel, Field, LinkButton, Loading, Note, PageHeader, Section, Status } from "@/components/ui";
import { api, ApiError } from "@/lib/api";
import { useCanEdit } from "@/lib/auth";
import { fmtDateTime, humanize } from "@/lib/format";
import { useApi, usePoll } from "@/lib/hooks";

type Step = { n: number; action: string; arguments: Record<string, string>; reason: string; planned_by: string; status: string; result: string; seconds?: number };
type Doc = ClaimSet & { overview?: AreaOverview; place?: LookAt; steps: Step[]; uncertainty: string; reasons: string[]; main_event?: string; enough?: boolean; plan?: { need: string; status: string }[]; suggestion?: { action: string; kinds: string[] }; stages?: { name: string; status: "done" | "working" | "waiting" }[]; not_available?: string[]; limits?: string[]; message?: string; error?: string; without_ai?: string | null; open_guesses?: { event_id: string; place: string; text: string; because: string; test: string }[] };
type Report = { report_id: string; title: string; question: string; status: string; job_id: string; created_by: string; created_at: string; doc: Partial<Doc> };

export default function Agent() {
  const id = useSearchParams().get("id");
  return id ? <ReportView id={id} /> : <Start />;
}

function Start() {
  const eventId = useSearchParams().get("event") || "";
  const router = useRouter();
  const canEdit = useCanEdit();
  const list = useApi<Report[]>("/api/agent/investigations");
  const [q, setQ] = useState(eventId ? "What happened here, how did it develop, and how sure is it?" : "What changed in this area, and which changes belong together?");
  const [area, setArea] = useState<Area | null>(null);
  const [err, setErr] = useState<ApiError | null>(null);
  const [busy, setBusy] = useState(false);
  const start = async () => {
    setBusy(true); setErr(null);
    try {
      const r = await api<{ report_id: string }>("/api/agent/investigations", { method: "POST", json: { question: q, event_id: eventId || null, geometry: eventId ? null : area?.geometry, name: eventId ? null : area?.name || null } });
      router.push(`/agent/?id=${r.report_id}`);
    } catch (e) { setErr(e as ApiError); setBusy(false); }
  };
  const ideas = eventId ? IDEAS_ONE : IDEAS;
  const remove = (r: Report) => api(`/api/agent/investigations/${r.report_id}`, { method: "DELETE" }).then(list.reload).catch(setErr);
  return (
    <div className="space-y-6">
      <PageHeader title="Investigate" description="For questions that need more than one look. GeoPulse collects the evidence step by step and keeps four things apart: what was seen, what the AI model reads into it, what may explain it, and what nobody has checked." />
      {canEdit && <Section title={eventId ? `About change ${eventId}` : "New investigation"}>
        <div className="space-y-4">
          <Field label="What do you want to find out?"><textarea className="input" rows={2} value={q} maxLength={500} onChange={(e) => setQ(e.target.value)} /></Field>
          <ul className="flex flex-wrap gap-1.5" aria-label="Examples">{ideas.map((x) => <li key={x}><button type="button" aria-pressed={q === x} className={`rounded-full border px-2.5 py-1 text-left text-[12.5px] ${q === x ? "border-accent bg-accent-wash" : "border-line-strong hover:border-accent"}`} onClick={() => setQ(x)}>{x}</button></li>)}</ul>
          {!eventId && <AreaChooser value={area} onChange={setArea} height={260} />}
          <div className="flex flex-wrap items-center gap-3"><Button variant="primary" onClick={start} disabled={busy || q.trim().length < 5 || (!eventId && !area)}>{busy ? "Starting…" : "Start investigation"}</Button>
            <span className="caption">The facts come within seconds. The explanation by the AI model can take a few minutes on a small computer.</span></div>
          <ErrorPanel error={err} compact />
        </div>
      </Section>}
      <Section title="Earlier investigations">
        <ErrorPanel error={list.error} compact />
        {list.data?.length === 0 && <p className="caption">None yet. Everybody in this project can read the investigations here.</p>}
        {!!list.data?.length && <ul className="divide-y divide-line">{list.data.map((r) => <li key={r.report_id} className="flex items-start justify-between gap-4 py-2.5">
          <span className="min-w-0"><a className="text-[14px] font-medium" href={`/agent/?id=${r.report_id}`}>{r.question}</a><span className="caption block">{r.created_by}, {fmtDateTime(r.created_at)}</span></span>
          <span className="flex shrink-0 items-center gap-3"><Status value={r.status} />{canEdit && r.status !== "running" && <button className="caption hover:text-bad" aria-label={`Delete the investigation ${r.question}`} onClick={() => remove(r)}>Delete</button>}</span></li>)}</ul>}
      </Section>
    </div>
  );
}

const IDEAS = ["What changed in this area, and which changes belong together?", "Where is new building going on, and how sure is it?", "Where were plants lost, and did they come back?", "How did this area develop over the years?"];
const IDEAS_ONE = ["What happened here, how did it develop, and how sure is it?", "Is this real, or only the season?", "Are there similar changes elsewhere?"];

/** The four answers about a single change. */
function OnePlace({ p }: { p: LookAt }) {
  return (
    <div className="space-y-2 text-[14px]">
      <h3 className="text-[19px] font-semibold leading-snug">{p.where || "This place"}: {p.headline[0].toLowerCase() + p.headline.slice(1)}</h3>
      <p>{p.what}</p>
      <div className="max-w-xl"><Thumbs id={p.event_id} /></div>
      <p><strong className="font-semibold">Why it matters:</strong> {p.why}</p>
      <p className="flex flex-wrap items-center gap-x-2"><Sureness c={p.confidence} /><span className="text-[13px] text-ink-2">{[...p.confidence.for, ...p.confidence.against].join(". ")}.</span></p>
      <p><strong className="font-semibold">Next:</strong> {p.next} <a href={`/?event=${p.event_id}`}>Open it on the map</a></p>
    </div>
  );
}

const NAMES: Record<string, string> = { list_events: "Find the stored changes", event_history: "Read the history of a change", compare_dates: "Compare two dates", related_events: "Look for changes close by", landcover_history: "Read the yearly land-cover maps", radar_check: "Check with radar", area_timeline: "Count the years", optical_radar: "Compare optical images with radar", similar_events: "Look for similar changes", area_prediction: "Read the stored forecast of the area", search_records: "Search records and documents", forecast: "Read the stored forecast of the change" };

/** One kind of statement. The label and the sentence under it say how much it can be trusted. */
function Part({ title, kind, what, children }: { title: string; kind: "measured" | "model" | "possible"; what: string; children: ReactNode }) {
  return <section className="border-t border-line pt-4 first:border-0 first:pt-0"><h3 className="flex items-center gap-2 text-[15px] font-semibold">{title}<Kind type={kind} /></h3><p className="caption mb-2 mt-0.5">{what}</p>{children}</section>;
}

function Lines({ rows, d, open }: { rows: Claim[]; d: Partial<Doc>; open: (id: string) => void }) {
  const source = (id: string) => d.evidence?.find((e) => e.id === id);
  return <ul className="space-y-2.5">{rows.map((c, i) => <li key={i} className="text-[14px]">{c.text}{" "}{c.evidence.map((id) => <button key={id} className="num mr-1 rounded-[3px] border border-line-strong px-1 text-[11.5px] text-accent hover:border-accent" title={source(id)?.source} aria-label={`Show evidence ${id}`} onClick={() => open(id)}>{id}</button>)}</li>)}</ul>;
}

function ReportView({ id }: { id: string }) {
  const { data: r, error, reload } = usePoll<Report>(`/api/agent/investigations/${id}`, (x) => x?.status === "running", 1500);
  const router = useRouter();
  const canEdit = useCanEdit();
  const [err, setErr] = useState<ApiError | null>(null);
  const [cited, setCited] = useState<string | null>(null);
  useEffect(() => { if (cited) document.getElementById(`source-${cited}`)?.scrollIntoView({ block: "center" }); }, [cited]);
  if (error) return <ErrorPanel error={error} onRetry={reload} />;
  if (!r) return <Loading />;
  const d = r.doc, running = r.status === "running", over = !running;
  const facts = d.observations?.filter((c) => c.counted) || [], read = d.observations?.filter((c) => !c.counted) || [], ideas = d.interpretations || [], ahead = d.predictions || [];
  const places = d.overview?.look_first || (d.place ? [d.place] : []);
  const again = () => api<{ report_id: string }>(`/api/agent/investigations/${id}/again`, { method: "POST" }).then((x) => router.push(`/agent/?id=${x.report_id}`)).catch(setErr);
  const shown = [...new Set([...facts, ...read, ...ideas, ...ahead].flatMap((c) => c.evidence))];
  return (
    <div className="space-y-4">
      <PageHeader kicker="Investigation" title={r.question} description={`Started ${fmtDateTime(r.created_at)} by ${r.created_by}`} actions={<>{over && canEdit && <Button size="sm" onClick={again}>Run again</Button>}<Button size="sm" onClick={() => window.print()}>Print</Button><LinkButton href="/agent/" size="sm">All investigations</LinkButton></>} />
      <ErrorPanel error={err} compact />
      {r.status === "cancelled" && <Note>This investigation was cancelled. What was found until then is below.</Note>}
      {d.message && <Note tone="warn">{d.message}{d.suggestion?.action === "analyse" && <> Choose the area on the <Link href="/">map</Link> and press “Scan the whole area”{d.suggestion.kinds.length ? ` with ${d.suggestion.kinds.join(" and ")} chosen under Options` : ""}. Then ask again.</>}</Note>}
      <div className="grid gap-5 lg:grid-cols-[minmax(0,1fr)_300px]">
        <div className="min-w-0 space-y-4">
          {d.overview && <Section title="Short answer"><AreaAnswer o={d.overview} wide /></Section>}
          {d.place && <Section title="Short answer"><OnePlace p={d.place} /></Section>}
          {!!d.evidence?.length && d.enough !== false && <Section title="What the evidence says"><div className="space-y-5">
            {facts.length > 0 && <Part title="Facts" kind="measured" what="Counted or read directly from the stored records, without the AI model."><Lines rows={facts} d={d} open={setCited} /></Part>}
            {read.length > 0 && <Part title="What the AI model reads in them" kind="model" what="Written by the AI model. Every number and date was compared with the sources."><Lines rows={read} d={d} open={setCited} /></Part>}
            {ahead.length > 0 && <Part title="Forecasts" kind="model" what="Model results about the future, not observations."><Lines rows={ahead} d={d} open={setCited} /></Part>}
            {ideas.length > 0 && <Part title="Possible explanations" kind="possible" what="Written by the AI model. Satellites show that something changed, not why."><Lines rows={ideas} d={d} open={setCited} /></Part>}
            {d.without_ai && <Note>The AI model was not available, so its readings and explanations are missing. Everything else is complete. {d.without_ai}</Note>}
            {running && !read.length && !ideas.length && <p className="caption" role="status">The AI model adds its reading at the end.</p>}
          </div></Section>}
          {!!d.open_guesses?.length && <Section title="Not checked yet" description="Other explanations that something in the stored data speaks for. Nobody has confirmed or ruled them out.">
            <ul className="divide-y divide-line">{d.open_guesses.map((g, i) => <li key={i} className="py-2.5 text-[14px] first:pt-0"><p><span className="font-medium">{g.text}</span> at <a href={`/event/?id=${g.event_id}`}>{g.place}</a></p><p className="text-[13px] text-ink-2">Speaks for it: {g.because}. To find out: {g.test}</p></li>)}</ul></Section>}
          {!!d.evidence?.length && <Section>
            <details open={!!cited}><summary className="text-[14px] font-semibold text-accent">All sources ({d.evidence.length})</summary>
              <ul className="mt-3 divide-y divide-line text-[13px]">{d.evidence.map((e) => <li key={e.id} id={`source-${e.id}`} className={`px-2 py-2 ${cited === e.id ? "bg-accent-wash" : ""}`}><span className="num mr-2 font-semibold">{e.id}</span>{e.text}<span className="caption block">{e.source}{e.date ? `, ${e.date}` : ""}{shown.includes(e.id) ? "" : ". Read, but not used in a statement"}{e.ref.event_id && <> · <a href={`/event/?id=${e.ref.event_id}`}>Open the change</a></>}{e.ref.url && /^https?:/.test(e.ref.url) && <> · <a href={e.ref.url} target="_blank" rel="noreferrer noopener">Open the source</a></>}</span></li>)}</ul></details>
            {!!d.rejected?.length && <details className="mt-3"><summary className="text-[13.5px] text-accent">{d.rejected.length} sentence{d.rejected.length > 1 ? "s" : ""} of the AI model left out</summary><p className="caption mt-1">The check against the sources failed.</p><ul className="mt-1 space-y-1 text-[13px] text-ink-2">{d.rejected.map((c, i) => <li key={i}>“{c.text}” <span className="caption">{c.reason}</span></li>)}</ul></details>}
          </Section>}
        </div>
        <aside className="min-w-0 space-y-4">
          {(running || r.status === "failed") && <Section title={running ? "Working on it" : "It did not finish"}><JobProgress id={r.job_id} onDone={reload} />{r.status === "failed" && canEdit && <Button size="sm" className="mt-3" onClick={again}>Try again</Button>}</Section>}
          {places.length > 0 && <StaticMap className="h-52 rounded-[4px] border border-line" label="The places of this investigation" bbox={boxOf(places.map((p) => [p.lon - 0.006, p.lat - 0.006, p.lon + 0.006, p.lat + 0.006]))} dots={places.map((p, i) => ({ lon: p.lon, lat: p.lat, family: p.family, rank: places.length > 1 ? i + 1 : undefined, href: `/event/?id=${p.event_id}`, label: p.headline }))} />}
          {over && !!d.reasons?.length && d.enough !== false && <Section title="How sure this is"><p className="text-[14px]"><span className="font-semibold">{d.uncertainty === "low" ? "Well supported" : d.uncertainty === "medium" ? "Partly supported" : "Weakly supported"}.</span> The main change rests on: {d.reasons.join("; ")}. {d.main_event && <a href={`/event/?id=${d.main_event}`}>Open it</a>}</p></Section>}
          {d.stages && <Section title="Steps">
            <ol className="space-y-1.5 text-[13px]" aria-label="Stages">{d.stages.map((s) => <li key={s.name} aria-current={running && s.status === "working" ? "step" : undefined} className={s.status === "waiting" ? "text-muted" : ""}><span aria-hidden className={`mr-2 inline-block w-3 ${s.status === "done" ? "text-ok" : "text-accent"}`}>{s.status === "done" ? "✓" : s.status === "working" && running ? "…" : "○"}</span>{s.name}<span className="sr-only">, {s.status}</span></li>)}</ol>
            {!!d.steps?.length && <details className="mt-3"><summary className="text-[13px] text-accent">{d.steps.length} checks and why they were made</summary><ol className="mt-2 space-y-2.5 text-[12.5px]">{d.steps.map((s) => <li key={s.n}><span className="font-medium">{NAMES[s.action] || humanize(s.action)}</span>{s.seconds ? <span className="caption num"> {s.seconds} s</span> : null}<span className="block text-ink-2">{s.reason}</span><span className={`block ${s.status === "failed" ? "text-warn" : "text-muted"}`}>{s.status === "failed" ? `Not available: ${s.result.replace(/^\w+(Error|Exception): /, "")}` : s.result}</span></li>)}</ol></details>}
          </Section>}
          {d.limits?.length ? <div className="caption space-y-1">{d.limits.map((l) => <p key={l}>{l}</p>)}</div> : null}
        </aside>
      </div>
    </div>
  );
}
