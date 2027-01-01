"use client";
import { useState } from "react";
import { Info } from "./ui";
import { fmtDate } from "@/lib/format";

export type Claim = { text: string; evidence: string[]; section?: string | null; moved?: string; reason?: string; citation_completed?: boolean; counted?: boolean };
export type EvidenceItem = { id: string; kind: string; text: string; source: string; date: string | null; ref: { event_id?: string; url?: string | null; kind?: string; ref_id?: string } };
export type ClaimSet = { observations: Claim[]; interpretations: Claim[]; predictions: Claim[]; rejected: Claim[]; evidence: EvidenceItem[] };

const GROUPS: { key: "observations" | "predictions" | "interpretations"; title: string; info: string; bar: string }[] = [
  { key: "observations", title: "Confirmed by the evidence", info: "Each sentence only uses numbers, dates and facts that are in the evidence it names.", bar: "border-ok" },
  { key: "predictions", title: "Predictions", info: "Model results about the future. They are not observations.", bar: "border-accent" },
  { key: "interpretations", title: "Possible explanations, not confirmed", info: "Satellites show that something changed, not why. Treat these as ideas to check.", bar: "border-warn" },
];

/** AI sentences with their sources. Clicking a source number shows the evidence behind it. */
export default function Claims({ data }: { data: ClaimSet }) {
  const [open, setOpen] = useState<string | null>(null);
  const [all, setAll] = useState(false);
  const cited = new Set(GROUPS.flatMap((g) => data[g.key].flatMap((c) => c.evidence)));
  const shown = data.evidence.filter((e) => all || !cited.size || cited.has(e.id));       // before the first statement: everything that is being read
  return (
    <div className="space-y-4">
      {GROUPS.map((g) => data[g.key].length > 0 && (
        <div key={g.key}>
          <h3 className="mb-1.5 text-[13.5px] font-semibold">{g.title}<Info text={g.info} /></h3>
          <ul className="space-y-1.5">
            {data[g.key].map((c, i) => (
              <li key={i} className={`border-l-[3px] ${g.bar} pl-3 text-[14px]`}>
                {c.text}{" "}
                {c.evidence.map((id) => (
                  <button key={id} onClick={() => setOpen(open === id ? null : id)} aria-expanded={open === id} aria-label={`Show evidence ${id}`} className={`num mr-1 rounded-[3px] border px-1 text-[11.5px] ${open === id ? "border-accent bg-accent text-white" : "border-line-strong text-accent hover:border-accent"}`}>{id}</button>
                ))}
                {c.counted && <span className="caption">counted, not written by the AI model</span>}
                {c.moved && <span className="caption block">Moved here because it {c.moved}.</span>}
              </li>
            ))}
          </ul>
        </div>
      ))}
      <div>
        <div className="mb-1.5 flex items-center justify-between">
          <h3 className="text-[13.5px] font-semibold">Sources</h3>
          {cited.size > 0 && data.evidence.length > cited.size && <button className="text-[12.5px] text-accent" onClick={() => setAll(!all)}>{all ? "Show cited only" : `Show all ${data.evidence.length}`}</button>}
        </div>
        <ul className="divide-y divide-line rounded-[4px] border border-line text-[13px]">
          {shown.map((e) => (
            <li key={e.id} className={`px-3 py-2 ${open === e.id ? "bg-accent-wash" : ""}`}>
              <span className="num mr-2 font-semibold">{e.id}</span>
              <span className="caption mr-2">{e.kind}{e.date ? ` · ${fmtDate(e.date)}` : ""}</span>
              <span className={open === e.id ? "" : "line-clamp-2"}>{e.text}</span>
              <span className="caption mt-0.5 block break-words">
                {e.source}
                {(e.ref.event_id || (e.ref.kind === "event" && e.ref.ref_id)) && <> · <a href={`/event/?id=${e.ref.event_id || e.ref.ref_id}`}>open event</a></>}
                {e.ref.kind === "prediction" && e.ref.ref_id && <> · <a href={`/predictions/?id=${e.ref.ref_id}`}>open prediction</a></>}
                {e.ref.url && /^https?:/.test(e.ref.url) && <> · <a href={e.ref.url} target="_blank" rel="noreferrer noopener">open source</a></>}
              </span>
            </li>
          ))}
        </ul>
      </div>
      {data.rejected.length > 0 && (
        <details className="text-[13px]">
          <summary className="text-accent">{data.rejected.length} sentence{data.rejected.length === 1 ? "" : "s"} removed by the evidence check</summary>
          <ul className="mt-1.5 list-disc space-y-1 pl-5 text-ink-2">{data.rejected.map((c, i) => <li key={i}><s>{c.text}</s> <span className="caption">This sentence {c.reason}.</span></li>)}</ul>
        </details>
      )}
    </div>
  );
}

export function Uncertainty({ level, reasons }: { level: string; reasons: string[] }) {
  const tone = level === "low" ? "text-ok" : level === "medium" ? "text-warn" : "text-bad";
  return (
    <p className="text-[13.5px]">
      Uncertainty: <strong className={tone}>{level}</strong> <span className="caption">({reasons.join("; ")})</span>
    </p>
  );
}
