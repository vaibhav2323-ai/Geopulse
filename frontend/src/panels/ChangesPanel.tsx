import type { ColumnDef } from "@tanstack/react-table";
import { useMemo, useState } from "react";
import { useEvent, useEventAction, useEventMeta, useEvents } from "@/api/hooks";
import type { ChangeEvent } from "@/api/types";
import { DataTable, MetaGrid } from "@/components/table/DataTable";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Field, Select } from "@/components/ui/field";
import { Empty, ErrorNote, KV, Section } from "@/components/ui/section";
import { fmtDate, fmtNum } from "@/lib/utils";
import { useStore } from "@/state/store";

export function ChangesPanel() {
  const { s, d } = useStore();
  const meta = useEventMeta();
  const [state, setState] = useState("");
  const [category, setCategory] = useState("");
  const [inArea, setInArea] = useState(true);
  const events = useEvents({ state: state || undefined, category: category || undefined, bbox: inArea && s.area ? s.area.bbox.join(",") : undefined });
  const columns = useMemo<ColumnDef<ChangeEvent, any>[]>(() => [
    { accessorKey: "event_id", header: "Event" },
    { accessorKey: "change_category", header: "Type", cell: (c) => meta.data?.categories[c.getValue()] ?? c.getValue() },
    { accessorKey: "lifecycle_state", header: "State" },
    { accessorKey: "affected_area_ha", header: "Area ha", cell: (c) => fmtNum(c.getValue(), 2) },
    { accessorKey: "last_observed_at", header: "Last seen", cell: (c) => fmtDate(c.getValue()) },
  ], [meta.data]);

  return (
    <div>
      <Section title="Change events" aside={<span className="tm-num text-[10.5px] text-fg-dim">{events.data?.count ?? ""}</span>}>
        <div className="grid grid-cols-2 gap-2">
          <Field label="State"><Select value={state} onChange={setState} options={[{ value: "", label: "All" }, ...(meta.data?.lifecycle_states ?? []).map((x) => ({ value: x, label: x }))]} /></Field>
          <Field label="Type"><Select value={category} onChange={setCategory} options={[{ value: "", label: "All" }, ...Object.entries(meta.data?.categories ?? {}).map(([k, v]) => ({ value: k, label: v }))]} /></Field>
        </div>
        <label className="mt-1.5 flex items-center gap-1.5 text-[11.5px]"><input type="checkbox" checked={inArea} onChange={(e) => setInArea(e.target.checked)} disabled={!s.area} />Only in the selected area</label>
        <label className="mt-1 flex items-center gap-1.5 text-[11.5px]"><input type="checkbox" checked={s.showEvents} onChange={(e) => d({ type: "set", patch: { showEvents: e.target.checked } })} />Show events on the map</label>
        <div className="mt-2">
          {events.error && <ErrorNote error={events.error} />}
          {events.data && !events.data.count && <Empty>No change events stored in the redesign database for this filter. Events are created when an analysis finds change.</Empty>}
          {!!events.data?.count && (
            <DataTable data={events.data.events} columns={columns} rowId={(e) => e.event_id} selectedId={s.selectedEvent} testId="events-table"
              onRowClick={(e) => { d({ type: "set", patch: { selectedEvent: e.event_id } }); if (e.bbox) d({ type: "fly", bbox: e.bbox }); }} initialSort={[{ id: "last_observed_at", desc: true }]} />
          )}
        </div>
      </Section>
      {s.selectedEvent && <EventDetail id={s.selectedEvent} />}
    </div>
  );
}

function EventDetail({ id }: { id: string }) {
  const ev = useEvent(id);
  const meta = useEventMeta();
  const act = useEventAction(id);
  const [note, setNote] = useState("");
  const [actor, setActor] = useState(() => localStorage.getItem("tm-actor") ?? "analyst");
  const [hyp, setHyp] = useState("");
  const [other, setOther] = useState("");
  const [split, setSplit] = useState<string[]>([]);
  const sameCat = useEvents({ category: ev.data?.change_category });
  const e = ev.data;
  if (ev.error) return <Section title="Event"><ErrorNote error={ev.error} /></Section>;
  if (!e) return null;
  const next = meta.data?.allowed_transitions[e.lifecycle_state] ?? [];
  const run = (action: string, body: Record<string, unknown>) => { localStorage.setItem("tm-actor", actor); act.mutate({ action, body: { ...body, actor } }); };
  return (
    <>
      <Section title={`Event ${e.event_id}`}>
        <div className="mb-1.5 flex flex-wrap gap-1"><Badge>{e.category_label ?? e.change_category}</Badge><Badge tone="warn">{e.lifecycle_state}</Badge><Badge tone="ok">{e.review_status}</Badge></div>
        <KV k="Area That Changed" v={`${fmtNum(e.affected_area_ha, 2)} ha`} />
        <KV k="First seen" v={fmtDate(e.first_observed_at)} />
        <KV k="Last seen" v={fmtDate(e.last_observed_at)} />
        {e.onset_window && <KV k="Change happened between" v={`${fmtDate(e.onset_window.after)} and ${fmtDate(e.onset_window.before)}`} />}
        <KV k="Evidence score" v={fmtNum(e.confidence?.evidence_score, 2)} tip="Heuristic score from the event engine, not a probability" />
        <KV k="Detections" v={e.detection_records.length} />
        {!!e.uncertainty?.flags.length && <p className="mt-1 text-[11px] text-warn">Uncertainty: {e.uncertainty.flags.join(", ")}</p>}
      </Section>
      <Section title="Review and lifecycle">
        <div className="grid grid-cols-[1fr_2fr] gap-2">
          <Field label="Your name / initials"><input className="tm-field" value={actor} maxLength={60} onChange={(x) => setActor(x.target.value)} /></Field>
          <Field label="Note (reason)"><input className="tm-field" value={note} onChange={(x) => setNote(x.target.value)} /></Field>
        </div>
        <div className="mt-2"><span className="tm-label">Move to</span>
          <div className="mt-1 flex flex-wrap gap-1">{next.map((st) => <Button key={st} size="sm" disabled={act.isPending} onClick={() => run("transition", { new_state: st, note })}>{st}</Button>)}
            {!next.length && <span className="text-[11px] text-fg-dim">No further states.</span>}</div>
        </div>
        <div className="mt-2"><span className="tm-label">Review</span>
          <div className="mt-1 flex flex-wrap gap-1">{(meta.data?.review_statuses ?? []).filter((r) => r !== e.review_status).map((r) => <Button key={r} size="sm" disabled={act.isPending} onClick={() => run("review", { status: r, note })}>{r}</Button>)}</div>
        </div>
        <Field label="Add hypothesis" className="mt-2"><div className="flex gap-1.5"><input className="tm-field flex-1" value={hyp} onChange={(x) => setHyp(x.target.value)} placeholder="e.g. construction of a new building" />
          <Button size="sm" disabled={!hyp.trim() || act.isPending} onClick={() => { run("hypotheses", { statement: hyp }); setHyp(""); }}>Add</Button></div></Field>
        <Field label="Merge with event" className="mt-2"><div className="flex gap-1.5"><Select className="flex-1" value={other} onChange={setOther} options={[{ value: "", label: "Choose a change of the same type" }, ...(sameCat.data?.events ?? []).filter((o) => o.event_id !== e.event_id).map((o) => ({ value: o.event_id, label: `${o.event_id} · ${fmtNum(o.affected_area_ha, 2)} ha · ${fmtDate(o.last_observed_at)}` }))]} />
          <Button size="sm" disabled={!other.trim() || act.isPending} onClick={() => run("merge", { other_event_id: other.trim(), note })}>Merge</Button></div></Field>
        {e.detection_records.length > 1 && (
          <div className="mt-2"><span className="tm-label">Split detections into a new event</span>
            <div className="mt-1 max-h-28 space-y-0.5 overflow-y-auto">{e.detection_records.map((r) => (
              <label key={r.detection_id} className="flex items-center gap-1.5 text-[11px]"><input type="checkbox" checked={split.includes(r.detection_id)} onChange={() => setSplit(split.includes(r.detection_id) ? split.filter((x) => x !== r.detection_id) : [...split, r.detection_id])} />
                <span className="tm-num">{r.detection_id}</span><span className="text-fg-dim">{fmtDate(r.before?.date)} → {fmtDate(r.after?.date)} · {fmtNum(r.area_ha, 2)} ha</span></label>))}</div>
            <Button size="sm" className="mt-1" disabled={!split.length || act.isPending} onClick={() => { run("split", { detection_ids: split, note }); setSplit([]); }}>Split</Button>
          </div>
        )}
        <Button size="sm" className="mt-2" disabled={act.isPending} onClick={() => run("evidence/landcover", {})}>Attach land-cover evidence</Button>
        {act.isPending && <p className="mt-1 text-[11px] text-fg-muted">Saving…</p>}
        {act.error && <div className="mt-1"><ErrorNote error={act.error} /></div>}
      </Section>
      <Section title="Hypotheses and evidence" defaultOpen={false}>
        {(e.hypotheses ?? []).map((h, i) => <div key={i} className="border-b border-line/50 py-1 text-[11.5px]">{h.statement} <span className="text-fg-dim">· {h.status ?? ""} {h.actor ?? ""}</span></div>)}
        {(e.evidence_records ?? []).map((r, i) => <div key={i} className="border-b border-line/50 py-1"><MetaGrid obj={r} /></div>)}
        {!e.hypotheses?.length && !e.evidence_records?.length && <Empty>None yet.</Empty>}
      </Section>
      <Section title="History" defaultOpen={false}>
        {(e.history ?? []).map((h, i) => (
          <div key={i} className="border-b border-line/50 py-1 text-[11px]">
            <span className="tm-num text-fg-dim">{String(h.at ?? "").slice(0, 19).replace("T", " ")}</span> <span className="font-medium">{h.action}</span> <span className="text-fg-dim">{h.actor}</span>
            {h.details?.from !== undefined && <span> {String(h.details.from)} → {String(h.details.to)}</span>}
            {h.details?.note && <span className="text-fg-muted"> · {String(h.details.note)}</span>}
          </div>))}
        {!e.history?.length && <Empty>No history.</Empty>}
      </Section>
      <Section title="Advanced Details" defaultOpen={false}><MetaGrid obj={e as unknown as Record<string, unknown>} skip={["geometry", "history", "hypotheses", "evidence_records", "detection_records", "observations"]} /></Section>
    </>
  );
}
