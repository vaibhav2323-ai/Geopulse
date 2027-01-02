"use client";
import { FAMILIES, Family } from "@/lib/explore";

type Kind = Exclude<Family, "other">;
/** The four kinds of change as buttons. The same words and colours on every page. None pressed means all kinds. */
export default function KindChips({ value, onChange, flat = false }: { value: Family[]; onChange: (v: Kind[]) => void; /** On a page instead of on the map. */ flat?: boolean }) {
  return <>{FAMILIES.map((f) => { const on = value.includes(f.key), all = value.length === 0; return (
    <button key={f.key} aria-pressed={on} onClick={() => onChange((on ? value.filter((x) => x !== f.key) : [...value, f.key]) as Kind[])} className={`chip ${flat ? "!shadow-[0_0_0_1px_var(--color-line-strong)] aria-pressed:!shadow-[0_0_0_1.5px_var(--color-accent)]" : ""}`}>
      <span aria-hidden className="h-2.5 w-2.5 rounded-[3px]" style={{ background: on || all ? f.color : "transparent", boxShadow: `inset 0 0 0 1.6px ${f.color}` }} />{f.label}</button>); })}</>;
}
