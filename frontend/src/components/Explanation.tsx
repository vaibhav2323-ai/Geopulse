"use client";
import type { Claim, ClaimSet } from "./Claims";

/** What the AI model adds to the plain answer. The sentences that were only counted are in the answer already and stay with the technical details. */
export default function Explanation({ data, title = "What may explain it" }: { data: Partial<ClaimSet>; title?: string }) {
  const own = (x?: Claim[]) => (x || []).filter((c) => !c.counted);
  const seen = own(data.observations), ideas = own(data.interpretations), next = own(data.predictions);
  if (!seen.length && !ideas.length && !next.length) return null;
  return (
    <section>
      <h3 className="text-[14.5px] font-semibold">{title}</h3>
      <p className="caption">Written by the AI model from the stored records. Satellites show that something changed, not why, so treat this as an idea to check.</p>
      <ul className="mt-1.5 space-y-1.5 text-[14px]">{[...seen, ...ideas, ...next].map((c, i) => <li key={i} className="border-l-[3px] border-line-strong pl-3">{c.text}</li>)}</ul>
    </section>
  );
}
