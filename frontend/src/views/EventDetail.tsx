"use client";
import { useSearchParams } from "next/navigation";
import { useEffect, useMemo, useState } from "react";
import Claims from "@/components/Claims";
import ForecastChart from "@/components/ForecastChart";
import JobProgress from "@/components/JobProgress";
import { ConfidenceMark } from "@/components/explore/Sites";
import { Course, Pictures } from "@/components/explore/EventPictures";
import { EventLine } from "@/components/EventLine";
import Map from "@/components/Map";
import { Button, Empty, ErrorPanel, Explain, Facts, Field, Info, LinkButton, Loading, Note, PageHeader, Section, Segmented, Status } from "@/components/ui";
import { api, ApiError, apiUrl } from "@/lib/api";
import { useAuth, useCanEdit } from "@/lib/auth";
import { fmt, fmtDate, fmtDateTime, fmtSigned, humanize } from "@/lib/format";
import { EventImages, FoundEvent, Profile } from "@/lib/explore";
import { useApi } from "@/lib/hooks";
import type { Bbox, ChangeEvent, EventSummary, Meta, Page } from "@/lib/types";

const HELP_LINK = "GeoPulse links a new detection to a stored change when it lies close enough and is of a fitting kind. The sentence says what decided it.";
const STAYS: Record<string, string> = { yearly: "Normal yearly cycle", lasting: "Yes, it lasted", returned: "No, it went back", new: "Too new to say", unclear: "Unclear" };
const DET_COLOURS = ["#0e6178", "#a35f00", "#6b3fa0", "#2f7d4f", "#b42318", "#3d4a5a"];

export default function EventDetail({ advanced = false }: { advanced?: boolean }) {
  const id = useSearchParams().get("id");
  const { data: ev, error, reload, setData } = useApi<ChangeEvent>(id ? `/api/events/${id}` : null);
  const meta = useApi<Meta>("/api/meta");
  const pro = useApi<Profile>(id ? `/api/events/${id}/profile` : null).data;       // asked together with the change, because the title and the first lines come from it
  const pics = useApi<EventImages>(id ? `/api/events/${id}/images` : null);
  if (!id) return <Empty title="No event selected" action={<LinkButton href="/events/">Open the event register</LinkButton>} />;
  if (error) return <><PageHeader title={id} /><ErrorPanel error={error} onRetry={reload} /></>;
  if (!ev) return <Loading />;
  return <Detail ev={ev} pro={pro} pics={pics} meta={meta.data} advanced={advanced} onUpdate={setData} reload={reload} />;
}

function Detail({ ev, pro, pics, meta, advanced, onUpdate, reload }: { ev: ChangeEvent; pro: Profile | null; pics: { data: EventImages | null; error: ApiError | null; loading: boolean }; meta: Meta | null; advanced: boolean; onUpdate: (e: ChangeEvent) => void; reload: () => void }) {
  const dates = useMemo(() => Array.from(new Set(ev.detection_records.map((d) => d.after.date))).sort(), [ev]);
  const detFc: GeoJSON.FeatureCollection = useMemo(() => ({
    type: "FeatureCollection",
    features: ev.detection_records.map((d) => ({ type: "Feature", id: d.detection_id, geometry: d.geometry as GeoJSON.Geometry,
      properties: { id: d.detection_id, colour: DET_COLOURS[dates.indexOf(d.after.date) % DET_COLOURS.length] } })),
  }), [ev, dates]);
  const evFc: GeoJSON.FeatureCollection = { type: "FeatureCollection", features: ev.geometry ? [{ type: "Feature", properties: {}, geometry: ev.geometry as GeoJSON.Geometry }] : [] };
  const bbox = ev.bbox ? ([ev.bbox[0] - 0.003, ev.bbox[1] - 0.003, ev.bbox[2] + 0.003, ev.bbox[3] + 0.003] as Bbox) : null;
  const ow = ev.onset_window;
  const site = pro?.site;
  // The map library is the largest file of the page. It waits until both pictures are there, at most 3 seconds.
  const [late, setLate] = useState(false), [loaded, setLoaded] = useState(0);
  useEffect(() => { const t = setTimeout(() => setLate(true), 3000); return () => clearTimeout(t); }, []);
  const mapNow = late || loaded > 1 || (!pics.loading && (pics.data?.images.length || 0) < 2);
  return (
    <div>
      <PageHeader
        kicker={ev.event_id}
        title={site?.headline || ev.category_label?.replace(/ \(.*\)$/, "") || "Change"}
        description={<>{site?.where || ev.roi_name}. First seen {fmtDate(ev.first_observed_at)}, last seen {fmtDate(ev.last_observed_at)}.</>}
        actions={<div className="flex flex-wrap items-center gap-3">{advanced && <Status value={ev.lifecycle_state} label={`Lifecycle: ${humanize(ev.lifecycle_state)}`} />}<Status value={ev.review_status} label={`Review: ${ev.review_status === "pending" ? "not checked" : humanize(ev.review_status).toLowerCase()}`} /><LinkButton size="sm" href={`/?event=${ev.event_id}`}>Show on the map</LinkButton><LinkButton size="sm" href={apiUrl(`/api/events/${ev.event_id}`)} target="_blank">Data (JSON)</LinkButton></div>}
      />
      <div className="grid grid-cols-1 items-start gap-4 lg:grid-cols-[minmax(0,1.25fr)_minmax(0,1fr)]">
        <div className="min-w-0 space-y-4">
        <Section title="Before and after"><div onLoadCapture={() => setLoaded((n) => n + 1)}><Pictures id={ev.event_id} first={pics} /></div></Section>
        <Section title="Where" description="Black outline: the event's combined footprint. Coloured outlines: individual detections, one colour per image date.">
          {!mapNow ? <div className="h-[380px] rounded-[6px] border border-line bg-[#eef0f2]" /> : <Map height={380} bbox={bbox} vectors={[{ id: "dets", data: detFc, colorProp: "colour", width: 1.4, fill: true }, { id: "event", data: evFc, color: "#16212e", width: 2 }]} basemap="imagery" ariaLabel="Event map" />}
          <div className="mt-2 flex flex-wrap gap-3 text-[13.5px]">
            {dates.map((d, i) => <span key={d} className="inline-flex items-center gap-1.5"><span className="inline-block h-3 w-3 rounded-[2px]" style={{ background: DET_COLOURS[i % DET_COLOURS.length] }} />detected {fmtDate(d)}</span>)}
          </div>
        </Section>
        </div>
        <Section title="What was observed">
          {site && <div className="mb-3 rounded-[6px] bg-wash px-3 py-2.5"><ConfidenceMark c={site.confidence} /><ul className="mt-1 space-y-0.5 text-[14px]">{site.confidence.for.map((t) => <li key={t} className="flex gap-2"><span aria-label="Speaks for it" className="w-3 shrink-0 font-semibold text-ok">+</span>{t}</li>)}{site.confidence.against.map((t) => <li key={t} className="flex gap-2"><span aria-label="Speaks against it" className="w-3 shrink-0 font-semibold text-warn">−</span>{t}</li>)}</ul></div>}
          <Facts cols={1} rows={[
            { label: "Signal", value: ev.category_label, term: ev.index },
            { label: "Affected area", value: `${fmt(ev.affected_area_ha, 2)} ha`, term: "affected_area" },
            { label: "Change started between", value: ow ? `${fmtDate(ow.after)} and ${fmtDate(ow.before)}` : "—", term: "onset_window" },
            { label: "Did it stay?", value: ev.persistence ? STAYS[ev.persistence.kind] : "not checked", hint: ev.persistence?.text || "Analyses of areas up to 200 km² check this by themselves. For this change alone, read 5 years of images under Forecast" },
            ...(ev.growth && ev.growth.steps.length > 1 ? [{ label: "Course", value: ev.growth.pattern === "growing" ? "It grew" : "It stayed on the same ground", hint: `${fmt(ev.growth.steps[0].total_ha, 2)} ha on ${fmtDate(ev.growth.steps[0].date)}, ${fmt(ev.growth.steps[ev.growth.steps.length - 1].total_ha, 2)} ha on ${fmtDate(ev.growth.steps[ev.growth.steps.length - 1].date)}` }] : []),
            { label: "Supporting detections / image dates", value: `${ev.confidence.supporting_detections} / ${ev.confidence.supporting_observation_dates}`, term: "detection" },
            { label: "Evidence score (heuristic, not a probability)", value: fmt(ev.confidence.evidence_score ?? null, 2), term: "evidence_score" },
            { label: "Uncertainty flags", value: ev.uncertainty.flags.length ? ev.uncertainty.flags.map(humanize).join(", ") : "none", term: "uncertainty_flags" },
            { label: "Forecast", value: ev.forecast.status === "ok" ? "available, see below" : humanize(ev.forecast.status), hint: ev.forecast.reason },
          ]} />
          {ev.uncertainty.association_ambiguity && <div className="mt-2"><Note tone="warn">A detection matched more than one event. Review for a possible merge.</Note></div>}
          {ev.uncertainty.notes.length > 0 && <details className="mt-2 text-[13.5px]"><summary className="text-accent">{ev.uncertainty.notes.length} note{ev.uncertainty.notes.length === 1 ? "" : "s"} about uncertainty</summary><ul className="caption mt-1 max-h-48 list-disc overflow-auto pl-4">{Array.from(new Set(ev.uncertainty.notes)).map((n) => <li key={n}>{n}</li>)}</ul></details>}
          <Explain>
            <p>This event groups changed patches that appeared in the same place in {dates.length} image comparison{dates.length === 1 ? "" : "s"}. The signal says the {ev.index?.toUpperCase()} index {ev.change_category.includes("loss") || ev.change_category.includes("decrease") ? "fell" : "rose"} by at least the threshold; it does not establish the cause.</p>
            <p>Semantic before/after land use: <strong>{humanize(String(ev.semantic_states?.status || "not established"))}</strong>. Add land-cover context or an explanation to support a review decision.</p>
          </Explain>
        </Section>
      </div>

      <div className="mt-4 grid grid-cols-1 gap-4 xl:grid-cols-3">
        <ReviewPanel ev={ev} meta={meta} advanced={advanced} onUpdate={onUpdate} reload={reload} />
        <Explanation ev={ev} reload={reload} />
        <EventForecast ev={ev} reload={reload} />
      </div>

      <div className="mt-4 grid grid-cols-1 gap-4 xl:grid-cols-3">
        <Course ev={ev} />
        <Around title="Connected changes" items={pro?.related} empty="No other change was found within 500 m." note={(x) => x.distance_m ? `${Math.round(x.distance_m)} m away` : "touching"} advanced={advanced} />
        <OneSite ev={ev} items={pro?.related} reload={reload} />
        <div className="space-y-4">
          <Around title="Similar changes elsewhere" items={pro?.similar} empty="No similar change is stored yet." advanced={advanced} />
          <Section title="Investigations and reports">{pro?.reports.length ? <ul className="space-y-1 text-[14.5px]">{pro.reports.map((r) => <li key={r.report_id}><a href={`/agent/?id=${r.report_id}`}>{r.title}</a></li>)}</ul> : <p className="caption">This change has not been investigated yet.</p>}</Section>
        </div>
      </div>

      <div className="mt-4 grid grid-cols-1 gap-4 ">
        <Section title="Detections" description="Each row is one changed patch between two images.">
          <div className="overflow-x-auto">
            <table className="data">
              <thead><tr><th>Detection</th><th>Earlier → later image</th><th className="text-right">Area (ha)</th><th className="text-right">Mean Δ</th><th className="text-right">Score</th><th>Flags</th><th>Why it belongs to this change <Info text={HELP_LINK} /></th></tr></thead>
              <tbody>
                {ev.detection_records.map((d) => (
                  <tr key={d.detection_id}>
                    <td className="font-mono text-[13px]">{d.detection_id}</td>
                    <td className="whitespace-nowrap">{fmtDate(d.before.date)} → {fmtDate(d.after.date)}</td>
                    <td className="num text-right">{fmt(d.area_ha, 2)}</td>
                    <td className="num text-right">{fmtSigned(d.mean_delta)}</td>
                    <td className="num text-right">{fmt(d.evidence_score, 2)}</td>
                    <td className="caption">{d.uncertainty_flags.map((f) => humanize(f)).join(", ") || "—"}</td>
                    <td className="min-w-[220px] text-[13.5px] text-ink-2">{d.association?.reason || "First detection of this change"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Section>
        <div className="grid min-w-0 grid-cols-1 gap-4 xl:grid-cols-2">
        <Section title="Record of decisions and notes" description="Everything that was done to this record, oldest first.">
          <ol className="max-h-[420px] space-y-2 overflow-auto text-[14px]">
            {ev.history.map((h, i) => (
              <li key={i} className="border-l-2 border-line pl-3">
                <div><span className="font-semibold">{humanize(h.action.toLowerCase())}</span> <span className="caption">· {fmtDateTime(h.at)} · {h.actor}</span></div>
                <div className="caption">{Object.entries(h.details).filter(([, v]) => v !== null && v !== "").map(([k, v]) => `${humanize(k)}: ${Array.isArray(v) ? v.join(", ") : String(v)}`).join(" · ")}</div>
              </li>
            ))}
          </ol>
        </Section>
        <Section title="Added evidence and explanations" description="Context records are not ground truth; explanations start as unverified hypotheses.">
          {ev.evidence_records.length === 0 && ev.hypotheses.length === 0 && <p className="caption">No evidence or explanations yet.</p>}
          {ev.evidence_records.map((r) => (
            <div key={r.evidence_id} className="mb-3">
              <div className="text-[14px] font-semibold">{humanize(r.kind)} {r.year ? `· ${r.year}` : ""}</div>
              <div className="caption">{r.source}{r.caveat ? ` · ${r.caveat}` : ""}</div>
              {Array.isArray(r.composition) && (
                <table className="data mt-1"><thead><tr><th>Class</th><th className="text-right">Area (ha)</th><th className="text-right">%</th></tr></thead>
                  <tbody>{(r.composition as { class_name: string; area_ha: number; pct: number }[]).map((c) => <tr key={c.class_name}><td>{c.class_name}</td><td className="num text-right">{fmt(c.area_ha, 2)}</td><td className="num text-right">{fmt(c.pct, 1)}</td></tr>)}</tbody></table>
              )}
            </div>
          ))}
          {ev.hypotheses.map((h) => <div key={h.hypothesis_id} className="text-[14px]"><span className="font-mono text-[13px] text-muted">{h.hypothesis_id}</span> [{h.status}] {h.statement} <span className="caption">· {h.created_by}</span></div>)}
        </Section>
        </div>
      </div>


      {advanced && (
        <details className="panel mt-4 p-4">
          <summary className="font-semibold">Provenance (processing parameters and software)</summary>
          <pre className="mt-2 max-h-96 overflow-auto whitespace-pre-wrap font-mono text-[13px]">{JSON.stringify(ev.provenance, null, 2)}</pre>
        </details>
      )}
      {!advanced && <p className="caption mt-4">Lifecycle changes, merge, split and land-cover evidence are in <a href={`/advanced/event/?id=${ev.event_id}`}>Advanced Workspace › Event management</a>.</p>}
    </div>
  );
}

function Around({ title, items, empty, note, advanced }: { title: string; items?: FoundEvent[]; empty: string; note?: (x: FoundEvent) => string; advanced: boolean }) {
  return <Section title={title}>{!items ? <Loading /> : !items.length ? <p className="caption">{empty}</p> : <ul className="-my-1">{items.slice(0, 5).map((x) => <EventLine key={x.event_id} e={x} note={note?.(x)} href={`${advanced ? "/advanced" : ""}/event/?id=${x.event_id}`} />)}</ul>}</Section>;
}

/** Building events near this one that a person may join with it. The share comes from labels that people drew, so the page can say how often such a pair is one site. */
function OneSite({ ev, items, reload }: { ev: ChangeEvent; items?: FoundEvent[]; reload: () => void }) {
  const canEdit = useCanEdit();
  const [ask, setAsk] = useState("");
  const [err, setErr] = useState<ApiError | null>(null);
  const near = (items || []).filter((x) => x.one_site).slice(0, 4);
  if (!near.length || ev.lifecycle_state === "resolved") return null;
  const join = (id: string) => { setErr(null); api(`/api/events/${ev.event_id}/merge`, { method: "POST", json: { other_event_id: id, actor: "analyst", note: "Joined as one building site" } }).then(() => { setAsk(""); reload(); }).catch(setErr); };
  return (
    <Section title="Maybe one building site" description="Building events this close together were parts of one site in some of the cases that people checked. GeoPulse cannot tell which, so look at the pictures first.">
      <ul className="divide-y divide-line">{near.map((x) => <li key={x.event_id} className="flex flex-wrap items-center justify-between gap-x-4 gap-y-1 py-2 text-[14.5px]">
        <span><a href={`/event/?id=${x.event_id}`}>{x.name}</a><span className="caption block">{x.distance_m ? `${Math.round(x.distance_m)} m away` : "touching"}, {fmtDate(x.first)} to {fmtDate(x.last)}. One site in {x.one_site} of 10 such cases.</span></span>
        {canEdit && (ask === x.event_id ? <span className="flex gap-2"><Button size="sm" variant="primary" onClick={() => join(x.event_id)}>Yes, join them</Button><Button size="sm" onClick={() => setAsk("")}>No</Button></span>
          : <Button size="sm" onClick={() => setAsk(x.event_id)} aria-label={`Join with ${x.name}`}>Join</Button>)}
      </li>)}</ul>
      <ErrorPanel error={err} compact />
    </Section>
  );
}

export function Explanation({ ev, reload }: { ev: ChangeEvent; reload: () => void }) {
  const canEdit = useCanEdit();
  const [job, setJob] = useState<string | null>(null);
  const [err, setErr] = useState<ApiError | null>(null);
  const x = ev.explanation;
  const start = () => { setErr(null); api<{ job_id: string }>(`/api/events/${ev.event_id}/explain`, { method: "POST" }).then((j) => setJob(j.job_id)).catch(setErr); };
  return (
    <Section title="AI explanation" description="Written by the AI model on this server from this event's evidence, then checked sentence by sentence."
      actions={canEdit ? <><Button size="sm" onClick={start} disabled={!!job}>{x ? "Write again" : "Explain this change"}</Button><LinkButton size="sm" href={`/agent/?event=${ev.event_id}`}>Investigate</LinkButton></> : undefined}>
      {job && <JobProgress id={job} onDone={(j) => { if (j.status === "succeeded") { setJob(null); reload(); } }} />}
      <ErrorPanel error={err} compact />
      {!x && !job && <p className="caption">Not written yet. The explanation covers what changed, where, how it developed and which evidence supports it.</p>}
      {x && <div className="space-y-3"><Claims data={x} />{x.model && <p className="caption">{x.model.model}{x.generated_at ? `, ${fmtDateTime(x.generated_at)}` : ""}</p>}</div>}
    </Section>
  );
}

export function EventForecast({ ev, reload }: { ev: ChangeEvent; reload: () => void }) {
  const f = ev.forecast;
  const canEdit = useCanEdit();
  const [job, setJob] = useState<string | null>(null);
  const [err, setErr] = useState<ApiError | null>(null);
  const more = <>
    {canEdit && !job && <div className="mt-3"><Button size="sm" onClick={() => { setErr(null); api<{ job_id: string }>(`/api/events/${ev.event_id}/forecast`, { method: "POST" }).then((j) => setJob(j.job_id)).catch(setErr); }}>{f.status === "ok" ? "Update from new images" : "Read 5 years of images"}</Button></div>}
    {job && <div className="mt-3"><JobProgress id={job} onDone={(j) => { if (j.status === "succeeded") { setJob(null); reload(); } }} /></div>}
    <ErrorPanel error={err} compact />
  </>;
  const [q, setQ] = useState<"index" | "area">("index");
  if (f.status !== "ok" || !f.points || !f.index) return <Section title="Forecast"><p className="text-[14.5px] text-ink-2">No forecast is possible: {f.reason || "not calculated for this event"}.</p>{more}</Section>;
  const area = f.area?.points ? f.area : null;
  const hist = (ev.observation_series?.[f.index] || []).filter((p) => p.mean !== null).map((p) => ({ x: p.date.slice(0, 10), value: p.mean as number }));
  return (
    <Section title="Forecast" description="A model output, not an observation." actions={area ? <Segmented label="Forecast of" value={q} onChange={setQ} options={[{ key: "index", label: f.index.toUpperCase() }, { key: "area", label: "Area" }]} /> : undefined}>
      {q === "index" || !area ? <ForecastChart key="i" name={`Mean ${f.index.toUpperCase()}`} unit="index" history={hist} forecast={f.points.map((p) => ({ x: p.date, value: p.value, low: p.low, high: p.high }))} />
        : <ForecastChart key="a" name="Affected area" unit="ha" history={(area.history || []).map((h) => ({ x: h.date, value: h.ha }))} forecast={(area.points || []).map((p) => ({ x: p.date, value: p.value, low: p.low, high: p.high }))} />}
      <ul className="caption mt-2 list-disc space-y-0.5 pl-4">
        {q === "index" && f.backtest && <li>The {humanize(f.model || "")} model was chosen because it had the smallest error in {f.backtest.comparisons} test forecasts on this event&apos;s own past (mean error {fmt(f.backtest.mae[f.model || ""], 3)}).</li>}
        {q === "index" && f.points.some((p) => p.beyond_tested_horizon) && <li>Values more than 14 months ahead are beyond what was tested.</li>}
        {q === "area" && area?.note && <li>{area.note}</li>}
        <li>{f.note}</li>
      </ul>
      {more}
    </Section>
  );
}

function ReviewPanel({ ev, meta, advanced, onUpdate, reload }: { ev: ChangeEvent; meta: Meta | null; advanced: boolean; onUpdate: (e: ChangeEvent) => void; reload: () => void }) {
  const { state: auth } = useAuth();
  const canEdit = useCanEdit();
  const signedIn = !!auth?.auth_enabled;      // the server then writes the account name into the history itself
  const [actor, setActor] = useState("analyst");
  const [note, setNote] = useState("");
  const [hyp, setHyp] = useState("");
  const [state, setState] = useState("");
  const [review, setReview] = useState(ev.review_status);
  const [mergeWith, setMergeWith] = useState("");
  const [split, setSplit] = useState<string[]>([]);
  const [err, setErr] = useState<ApiError | null>(null);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState("");
  const others = useApi<Page<EventSummary>>(advanced ? `/api/events?category=${ev.change_category}&include_resolved=false&page_size=200` : null);

  const act = async (fn: () => Promise<unknown>, done: string) => {
    setBusy(true);
    setErr(null);
    setMsg("");
    try {
      await fn();
      setMsg(done);
      setNote("");
      setHyp("");
      reload();
    } catch (e) {
      setErr(e as ApiError);
    } finally {
      setBusy(false);
    }
  };
  const patch = (body: Record<string, unknown>) => api<ChangeEvent>(`/api/events/${ev.event_id}`, { method: "PATCH", json: { actor, ...body } }).then(onUpdate);

  if (!canEdit) return <Section title="Review"><p className="caption">You can look at this project but not change it.</p></Section>;
  return (
    <Section title="Review" description="Your decision and note are stored in the record with your name. Everybody in this project can read them.">
      <div className="space-y-3">
        {!signedIn && <Field label="Your name or initials"><input className="input" value={actor} onChange={(e) => setActor(e.target.value)} maxLength={60} /></Field>}
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
          <Field label="Review status" term="review_status">
            <select className="input" value={review} onChange={(e) => setReview(e.target.value)}>{meta?.review_statuses.map((s) => <option key={s} value={s}>{humanize(s)}</option>)}</select>
          </Field>
          {advanced && (
            <Field label="Move lifecycle to" term="lifecycle">
              <select className="input" value={state} onChange={(e) => setState(e.target.value)}>
                <option value="">(keep {humanize(ev.lifecycle_state)})</option>
                {ev.allowed_transitions.map((s) => <option key={s} value={s}>{humanize(s)}</option>)}
              </select>
            </Field>
          )}
        </div>
        <Field label="Note (reason)"><input className="input" value={note} onChange={(e) => setNote(e.target.value)} maxLength={2000} placeholder="e.g. visible construction in both images" /></Field>
        <Button variant="primary" disabled={busy} onClick={() => act(() => patch({ review_status: review !== ev.review_status ? review : undefined, lifecycle_state: state || undefined, note: note || undefined }), "Saved.")}>Save</Button>
        <div className="border-t border-line pt-3">
          <Field label="Add a possible explanation (hypothesis)" help="Recorded with status 'unknown' until evidence supports or contradicts it.">
            <input className="input" value={hyp} onChange={(e) => setHyp(e.target.value)} maxLength={2000} placeholder="e.g. new housing construction" />
          </Field>
          <Button size="sm" className="mt-2" disabled={busy || !hyp.trim()} onClick={() => act(() => patch({ hypothesis: hyp }), "Explanation added.")}>Add explanation</Button>
        </div>
        {advanced && (
          <>
            <div className="border-t border-line pt-3">
              <div className="label mb-1">Context</div>
              <Button size="sm" disabled={busy} onClick={() => act(() => api(`/api/events/${ev.event_id}/evidence/landcover?actor=${encodeURIComponent(actor)}`, { method: "POST" }), "Land-cover context attached.")}>Add land-cover context (2017–2025)</Button>
              <p className="caption mt-1">Reads Impact Observatory 10 m annual land cover for the event polygon (needs internet access from the backend).</p>
            </div>
            <div className="border-t border-line pt-3">
              <Field label="Merge another event into this one" help="Only events with the same signal can be merged. The other event is resolved with a pointer to this one.">
                <select className="input" value={mergeWith} onChange={(e) => setMergeWith(e.target.value)}>
                  <option value="">Choose an event…</option>
                  {others.data?.items.filter((o) => o.event_id !== ev.event_id).map((o) => <option key={o.event_id} value={o.event_id}>{o.event_id} · {fmt(o.affected_area_ha, 1)} ha · {fmtDate(o.last_observed_at)}</option>)}
                </select>
              </Field>
              <Button size="sm" className="mt-2" disabled={busy || !mergeWith} onClick={() => act(() => api(`/api/events/${ev.event_id}/merge`, { method: "POST", json: { other_event_id: mergeWith, actor, note } }), `Merged ${mergeWith}.`)}>Merge</Button>
            </div>
            <div className="border-t border-line pt-3">
              <div className="label mb-1">Split detections into a new event</div>
              {ev.detection_records.length < 2 ? <p className="caption">Needs at least two detections.</p> : (
                <>
                  <div className="space-y-0.5">{ev.detection_records.map((d) => (
                    <label key={d.detection_id} className="flex items-center gap-2 text-[13.5px]"><input type="checkbox" checked={split.includes(d.detection_id)} onChange={(e) => setSplit(e.target.checked ? [...split, d.detection_id] : split.filter((x) => x !== d.detection_id))} /><span className="font-mono">{d.detection_id}</span> · {fmtDate(d.after.date)} · {fmt(d.area_ha, 2)} ha</label>
                  ))}</div>
                  <Button size="sm" className="mt-2" disabled={busy || !split.length || split.length === ev.detection_records.length} onClick={() => act(() => api(`/api/events/${ev.event_id}/split`, { method: "POST", json: { detection_ids: split, actor, note } }).then(() => setSplit([])), "Split into a new event.")}>Split</Button>
                </>
              )}
            </div>
          </>
        )}
        {msg && <p className="text-[14px] text-ok" role="status">{msg}</p>}
        <ErrorPanel error={err} compact />
        <a className="caption block" href={apiUrl(`/api/events/${ev.event_id}`)} target="_blank" rel="noreferrer">View the raw event document (JSON) <Info text="The complete stored record, schema 1.0, exactly as the database holds it." /></a>
      </div>
    </Section>
  );
}
