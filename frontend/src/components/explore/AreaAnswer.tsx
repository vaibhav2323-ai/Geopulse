"use client";
// The plain answer about an area: what changed, why it matters, how sure it is, what to do next, and what nobody looked at.
import type { AreaOverview, Confidence, LookAt } from "@/lib/explore";
import { Button, Note } from "@/components/ui";
import { ConfidenceMark, Pin, Thumbs } from "./Sites";

/** Weak evidence says what to do about it, so that nobody reads it as a fact. */
export function Sureness({ c }: { c: Confidence }) {
  return <span className="inline-flex flex-wrap items-center gap-x-1.5 text-[12.5px]"><ConfidenceMark c={c} />{c.level === "low" && <span className="font-semibold text-warn">check the picture</span>}</span>;
}

export default function AreaAnswer({ o, onSelect, onScan, wide = false }: { o: AreaOverview; /** Opens a place on the map. Without it the places are links. */ onSelect?: (id: string) => void; onScan?: () => void; wide?: boolean }) {
  return (
    <div className="space-y-4" aria-label="Short answer">
      <div>
        <h3 className={`font-semibold leading-snug ${wide ? "text-[19px]" : "text-[16px]"}`}>{o.headline}</h3>
        {o.said.map((s) => <p key={s} className="mt-1 text-[13.5px] text-ink-2">{s}</p>)}
      </div>
      {!o.checked.complete && <Note tone="warn">{o.checked.text}{onScan && <span className="mt-1.5 block"><Button size="sm" onClick={onScan}>{o.checked.seen_share > 0 ? "Scan the rest" : "Scan this area"}</Button></span>}</Note>}
      {o.look_first.length > 0 && <section>
        <h3 className="text-[14.5px] font-semibold">{o.important ? "Look here first" : "Places you could check"}</h3>
        <ol className={`mt-2 grid gap-3 ${wide ? "md:grid-cols-2" : ""}`}>{o.look_first.map((p) => <Place key={p.event_id} p={p} onSelect={onSelect} />)}</ol>
      </section>}
      {o.together.length > 0 && <section>
        <h3 className="text-[14.5px] font-semibold">What belongs together</h3>
        <ul className="mt-1 space-y-2 text-[13.5px]">{o.together.map((t) => <li key={t.text}>{t.text} <span className="text-ink-2">{t.why}</span></li>)}</ul>
      </section>}
      {o.counts.real > 0 && <section>
        <h3 className="text-[14.5px] font-semibold">How sure this is</h3>
        <p className="mt-1 text-[13.5px]">{o.sure.text} <span className="text-ink-2">{o.limits}</span></p>
        {o.checked.complete && <p className="mt-1 text-[13.5px] text-ink-2">{o.checked.text}</p>}
      </section>}
      {o.next.length > 0 && <section>
        <h3 className="text-[14.5px] font-semibold">What to do next</h3>
        <ol className="mt-1 list-decimal space-y-0.5 pl-5 text-[13.5px]">{o.next.map((n) => <li key={n.do}>{n.text}{n.event_id && (onSelect ? <> <button className="text-accent" onClick={() => onSelect(n.event_id!)}>Open it</button></> : <> <a href={`/?event=${n.event_id}`}>Open it on the map</a></>)}</li>)}</ol>
      </section>}
    </div>
  );
}

function Place({ p, onSelect }: { p: LookAt; onSelect?: (id: string) => void }) {
  const body = <>
    <span className="flex gap-2.5"><Pin site={p} /><span className="min-w-0 flex-1"><span className="block text-[14px] font-semibold leading-snug">{p.where || "In this area"}</span><span className="block text-[13px]">{p.what}</span></span></span>
    <Thumbs id={p.event_id} />
  </>;
  return (
    <li className="rounded-[4px] border border-line p-3">
      {onSelect ? <button className="block w-full text-left" onClick={() => onSelect(p.event_id)}>{body}</button> : <a className="block text-ink no-underline hover:no-underline" href={`/?event=${p.event_id}`}>{body}</a>}
      <p className="mt-2 text-[13px]"><strong className="font-semibold">Why it matters:</strong> {p.why}</p>
      <p className="mt-1"><Sureness c={p.confidence} /></p>
      <p className="mt-1 text-[13px]"><strong className="font-semibold">Next:</strong> {p.next}</p>
    </li>
  );
}
