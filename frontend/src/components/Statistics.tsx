"use client";
import { EventLine } from "./EventLine";
import { Facts } from "./ui";
import type { FoundEvent } from "@/lib/explore";

export type Counted = { intent: string; answered: boolean; text: string; facts: { label: string; value: string | number }[]; table: { columns: string[]; rows: (string | number | null)[][]; link?: string; chart?: string } | null; events: FoundEvent[]; filters: { what: string; where: string; when: string }; coverage: string | null; method: string };

/** An answer that the database counted. It says what was counted, over which images, and how. */
export default function Statistics({ s }: { s: Counted }) {
  const t = s.table, bar = t ? t.columns.findIndex((_, i) => i > 0 && t.rows.every((r) => typeof r[i] === "number")) : -1;
  const top = t && bar > 0 ? Math.max(...t.rows.map((r) => Number(r[bar])), 1) : 1;
  return (
    <div>
      <p className="text-[16px] leading-relaxed">{s.text}</p>
      {!!s.facts.length && <div className="mt-3"><Facts cols={2} rows={s.facts.map((f) => ({ label: f.label, value: typeof f.value === "number" ? f.value.toLocaleString("en-GB") : f.value }))} /></div>}
      {t && <div className="mt-3 overflow-x-auto"><table className="data"><thead><tr>{t.columns.map((c, i) => <th key={c} className={i && typeof t.rows[0]?.[i] === "number" ? "!text-right" : ""}>{c}</th>)}{bar > 0 && <th className="w-[28%] max-sm:hidden" aria-hidden />}</tr></thead>
        <tbody>{t.rows.map((r, i) => <tr key={i}>{r.map((v, j) => <td key={j} className={typeof v === "number" ? "num text-right" : ""}>{typeof v === "number" ? (t.columns[j] === "Year" ? v : v.toLocaleString("en-GB")) : v ?? "—"}</td>)}{bar > 0 && <td aria-hidden className="max-sm:hidden"><span className="mt-1.5 block h-2 rounded-r-[4px] bg-accent" style={{ width: `${(100 * Number(r[bar])) / top}%` }} /></td>}</tr>)}</tbody></table></div>}
      {!!s.events.length && <ul className="mt-3 border-t border-line">{s.events.map((e) => <EventLine key={e.event_id} e={e} />)}</ul>}
      <div className="mt-3 space-y-0.5 text-[12.5px] text-muted"><p>Counted: {s.filters.what}, {s.filters.where}, {s.filters.when}.</p>{s.coverage && <p>{s.coverage}</p>}<p>{s.method}</p></div>
    </div>
  );
}
