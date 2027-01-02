"use client";
// The parts of a workstation: panes that stand side by side with a line between them, each with a title bar, and bars of tools.
import type { LucideIcon } from "lucide-react";
import type { ReactNode } from "react";
import { cn } from "@/lib/cn";
import { familyColor } from "@/lib/explore";

/** A pane. Its title bar stays, its content scrolls when the pane has a fixed height. */
export function Pane({ title, note, tools, children, className, body = "p-4", label }: { title: ReactNode; note?: ReactNode; tools?: ReactNode; children: ReactNode; className?: string; /** classes of the content */ body?: string; label?: string }) {
  return (
    <section aria-label={label || (typeof title === "string" ? title : undefined)} className={cn("flex min-w-0 flex-col bg-paper", className)}>
      <div className="flex min-h-9 shrink-0 flex-wrap items-center gap-x-3 gap-y-1 border-b border-line bg-bar px-4 py-1">
        <h2 className="text-[13.5px] font-semibold">{title}</h2>{note && <span className="min-w-0 truncate text-[13px] text-muted">{note}</span>}{tools && <div className="ml-auto flex items-center gap-1">{tools}</div>}
      </div>
      <div className={cn("min-w-0", !/\bh-\[/.test(body) && "min-h-0 flex-1", body)}>{children}</div>
    </section>
  );
}
/** Panes beside or below each other. The line between them is the ground showing through. */
export const Panes = ({ children, className }: { children: ReactNode; className?: string }) => <div className={cn("grid gap-px border-b border-line bg-line", className)}>{children}</div>;

export const Bar = ({ children, label, className }: { children: ReactNode; label: string; className?: string }) => <div role="toolbar" aria-label={label} className={cn("flex min-h-10 items-center gap-1 border-b border-line bg-bar px-2 py-1", className)}>{children}</div>;
export const BarLine = () => <span aria-hidden className="mx-1 h-5 w-px shrink-0 bg-line-strong" />;

const TOOL = "inline-flex h-8 shrink-0 items-center gap-1.5 whitespace-nowrap rounded-[4px] px-2 text-[13.5px] disabled:opacity-45";
export const toolClass = (on?: boolean) => cn(TOOL, on ? "bg-rail-2 font-medium text-ink shadow-[inset_0_0_0_1px_var(--color-line-strong)]" : "text-ink-2 hover:bg-rail-2 hover:text-ink");
/** A button in a bar. With `icon` alone the words are its name and its tooltip. */
export function Tool({ icon: Icon, label, on, menu, onClick, children, disabled, title }: { icon?: LucideIcon; label: string; on?: boolean; /** opens a box, instead of switching something on */ menu?: boolean; onClick: () => void; children?: ReactNode; disabled?: boolean; title?: string }) {
  return <button type="button" disabled={disabled} onClick={onClick} aria-label={children ? undefined : label} title={title || label} {...(menu ? { "aria-expanded": !!on } : { "aria-pressed": on })} className={toolClass(on)}>{Icon && <Icon aria-hidden className="size-4" strokeWidth={1.75} />}{children}</button>;
}

/** The sign of a kind of change: colour and shape, so that it can be told apart without the colour. */
export function KindSign({ family, size = 11, className }: { family: string; size?: number; className?: string }) {
  const c = familyColor(family);
  return <svg aria-hidden width={size} height={size} viewBox="0 0 12 12" className={cn("shrink-0", className)} fill={c}>{family === "vegetation" ? <circle cx="6" cy="6" r="5" /> : family === "water" ? <path d="M6 .5 11.5 6 6 11.5 .5 6Z" /> : family === "radar" ? <path d="M6 1 11.5 11H.5Z" /> : <rect x="1" y="1" width="10" height="10" />}</svg>;
}

/** Names and values in lines, for measurements and records. */
export function Values({ rows, className }: { rows: [name: ReactNode, value: ReactNode, unit?: string][]; className?: string }) {
  return <dl className={cn("text-[13.5px]", className)}>{rows.map(([k, v, u], i) => <div key={i} className="grid grid-cols-[minmax(0,0.9fr)_minmax(0,1.3fr)] gap-x-3 border-b border-line py-[5px] last:border-b-0"><dt className="text-ink-2">{k}</dt><dd className="num min-w-0 font-medium">{v}{u && <span className="ml-1 font-normal text-muted">{u}</span>}</dd></div>)}</dl>;
}

export const degrees = (lat: number, lon: number, digits = 4) => `${Math.abs(lat).toFixed(digits)}° ${lat >= 0 ? "N" : "S"}, ${Math.abs(lon).toFixed(digits)}° ${lon >= 0 ? "E" : "W"}`;
/** Width and height of a box in kilometres. */
export const sizeKm = ([w, s, e, n]: [number, number, number, number]): [number, number] => [(e - w) * 111.32 * Math.cos((((s + n) / 2) * Math.PI) / 180), (n - s) * 110.57];
