import { cn } from "@/lib/utils";
import { Tip } from "./tooltip";

export function Field({ label, tip, children, className }: { label: React.ReactNode; tip?: React.ReactNode; children: React.ReactNode; className?: string }) {
  return (
    <label className={cn("flex flex-col gap-1", className)}>
      <Tip content={tip}><span className="tm-label w-fit cursor-help">{label}</span></Tip>
      {children}
    </label>
  );
}

export function Select<T extends string>({ value, onChange, options, className, disabled, label }: {
  value: T; onChange: (v: T) => void; options: { value: T; label: string }[]; className?: string; disabled?: boolean; label?: string;
}) {
  return (
    <select aria-label={label} className={cn("tm-field", className)} value={value} disabled={disabled} onChange={(e) => onChange(e.target.value as T)}>
      {options.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
    </select>
  );
}
