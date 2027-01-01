"use client";
import Link from "@/components/Link";
import { cloneElement, createContext, isValidElement, ReactNode, useContext, useId, useState } from "react";
import { ApiError } from "@/lib/api";
import { HELP } from "@/lib/help";

export function PageHeader({ title, description, actions, kicker }: { title: string; description?: ReactNode; actions?: ReactNode; kicker?: string }) {
  return (
    <header className="mb-5 flex flex-wrap items-end justify-between gap-x-6 gap-y-3">
      <div className="max-w-3xl">
        {kicker && <div className="kicker mb-1">{kicker}</div>}
        <h1 className="text-[23px] font-semibold leading-tight tracking-[-.01em] text-ink">{title}</h1>
        {description && <p className="mt-1 text-[14px] text-ink-2">{description}</p>}
      </div>
      {actions && <div className="flex min-w-0 max-w-full flex-wrap items-center gap-2">{actions}</div>}
    </header>
  );
}

type BtnProps = { children: ReactNode; variant?: "primary" | "secondary" | "ghost" | "danger"; size?: "sm" | "md" } & React.ButtonHTMLAttributes<HTMLButtonElement>;
const btnClass = (variant: BtnProps["variant"] = "secondary", size: BtnProps["size"] = "md") =>
  [
    "inline-flex items-center justify-center gap-1.5 rounded-[4px] font-medium transition-colors disabled:cursor-not-allowed disabled:opacity-50 whitespace-nowrap",
    size === "sm" ? "px-2.5 py-1 text-[13px]" : "px-3.5 py-[7px] text-[14px]",
    variant === "primary" && "bg-accent text-on-accent hover:bg-accent-strong",
    variant === "secondary" && "border border-line-strong bg-paper text-ink hover:border-accent hover:text-accent",
    variant === "ghost" && "text-accent hover:bg-accent-wash",
    variant === "danger" && "border border-bad/40 bg-paper text-bad hover:bg-bad-wash",
  ]
    .filter(Boolean)
    .join(" ");

export function Button({ children, variant, size, className = "", ...rest }: BtnProps) {
  return (
    <button className={`${btnClass(variant, size)} ${className}`} {...rest}>
      {children}
    </button>
  );
}

export function LinkButton({ href, children, variant, size, className = "", ...rest }: { href: string; children: ReactNode; variant?: BtnProps["variant"]; size?: BtnProps["size"]; className?: string; target?: string; download?: boolean | string }) {
  const external = /^https?:|^\/api\//.test(href) || href.includes("/api/");
  if (external)
    return (
      <a href={href} className={`${btnClass(variant, size)} no-underline ${className}`} {...rest}>
        {children}
      </a>
    );
  return (
    <Link href={href} className={`${btnClass(variant, size)} no-underline ${className}`}>
      {children}
    </Link>
  );
}

/** Inside the side panel of the map a section is separated by a line instead of a box. */
export const FlatSections = createContext(false);

export function Section({ title, description, children, actions, id, className = "" }: { title?: ReactNode; description?: ReactNode; children: ReactNode; actions?: ReactNode; id?: string; className?: string }) {
  const flat = useContext(FlatSections);
  return (
    <section id={id} className={`${flat ? "border-t border-line px-4 py-3.5" : "panel p-4"} ${className}`}>
      {(title || actions) && (
        <div className="mb-3 flex flex-wrap items-start justify-between gap-2">
          <div>
            {title && <h2 className="text-[15px] font-semibold text-ink">{title}</h2>}
            {description && <p className="caption mt-0.5 max-w-3xl">{description}</p>}
          </div>
          {actions}
        </div>
      )}
      {children}
    </section>
  );
}

/** Small "i" button that explains a term from lib/help.ts. Click or focus to open; Escape closes. */
export function Info({ term, text }: { term?: string; text?: string }) {
  const [open, setOpen] = useState(false);
  const id = useId();
  const entry = term ? HELP[term] : undefined;
  const body = text || entry?.short;
  if (!body) return null;
  return (
    <span className="relative inline-block align-middle">
      <button
        type="button"
        aria-label={`What is ${entry?.term || "this"}?`}
        aria-expanded={open}
        aria-describedby={open ? id : undefined}
        onClick={() => setOpen((o) => !o)}
        onBlur={() => setOpen(false)}
        onKeyDown={(e) => e.key === "Escape" && setOpen(false)}
        className="ml-1 inline-flex h-[15px] w-[15px] items-center justify-center rounded-full border border-line-strong text-[10px] font-semibold leading-none text-muted hover:border-accent hover:text-accent"
      >
        i
      </button>
      {open && (
        <span role="tooltip" id={id} className="absolute left-0 top-5 z-50 w-72 rounded-[6px] border border-line-strong bg-raised p-2.5 text-left text-[12.5px] font-normal normal-case leading-snug tracking-normal text-ink shadow-md">
          {entry?.term && <span className="mb-1 block font-semibold">{entry.term}</span>}
          {body}
          {entry?.formula && <span className="mt-1.5 block font-mono text-[11.5px] text-ink-2">{entry.formula}</span>}
          {entry?.unit && <span className="mt-1 block text-muted">Unit: {entry.unit}</span>}
        </span>
      )}
    </span>
  );
}

/** Expandable "What does this mean?" block for interpretation text close to a result. */
export function Explain({ title = "What does this mean?", children, open = false }: { title?: string; children: ReactNode; open?: boolean }) {
  return (
    <details open={open} className="mt-3 rounded-[4px] border border-line bg-wash/60 px-3 py-2 text-[13px] text-ink-2">
      <summary className="font-medium text-accent">{title}</summary>
      <div className="mt-2 space-y-2">{children}</div>
    </details>
  );
}

export function ErrorPanel({ error, onRetry, compact }: { error: ApiError | Error | null; onRetry?: () => void; compact?: boolean }) {
  if (!error) return null;
  const e = error as ApiError;
  return (
    <div role="alert" className={`rounded-[4px] border border-bad/30 bg-bad-wash ${compact ? "p-2.5" : "p-4"} text-[13.5px]`}>
      <div className="font-semibold text-bad">{e.message}</div>
      {e.hint && <div className="mt-1 text-ink-2">{e.hint}</div>}
      <div className="mt-2 flex flex-wrap items-center gap-3">
        {onRetry && (
          <Button size="sm" onClick={onRetry}>
            Try again
          </Button>
        )}
        {e.detail && (
          <details className="text-[12px] text-muted">
            <summary>Technical details{e.code ? ` (${e.code})` : ""}</summary>
            <pre className="mt-1 max-h-48 overflow-auto whitespace-pre-wrap font-mono text-[11.5px]">{e.detail}</pre>
          </details>
        )}
      </div>
    </div>
  );
}

export function Empty({ title, children, action }: { title: string; children?: ReactNode; action?: ReactNode }) {
  return (
    <div className="rounded-[4px] border border-dashed border-line-strong bg-paper px-5 py-8 text-center">
      <div className="text-[15px] font-semibold text-ink">{title}</div>
      {children && <div className="mx-auto mt-1 max-w-lg text-[13.5px] text-ink-2">{children}</div>}
      {action && <div className="mt-4">{action}</div>}
    </div>
  );
}

export function Loading({ label = "Loading…" }: { label?: string }) {
  return (
    <div className="flex items-center gap-2 py-6 text-[13px] text-muted" role="status">
      <span className="inline-block h-3.5 w-3.5 spin animate-spin rounded-full border-2 border-line-strong border-t-accent" />
      {label}
    </div>
  );
}

const STATUS_DOT: Record<string, string> = {
  ok: "bg-ok", warn: "bg-warn", bad: "bg-bad",
  succeeded: "bg-ok", good: "bg-ok", ready: "bg-ok", confirmed: "bg-ok", verified: "bg-ok", implemented: "bg-ok",
  running: "bg-accent", queued: "bg-muted", analyzing: "bg-accent", monitoring: "bg-accent", pending: "bg-muted", candidate: "bg-muted",
  limited: "bg-warn", needs_more_evidence: "bg-warn", escalated: "bg-warn", partial: "bg-warn", interrupted: "bg-warn",
  failed: "bg-bad", poor: "bg-bad", rejected: "bg-bad", resolved: "bg-line-strong", planned: "bg-line-strong",
};

/** Status shown as a small dot + text label (never colour alone). */
export function Status({ value, label }: { value: string; label?: string }) {
  return (
    <span className="inline-flex items-center gap-1.5 whitespace-nowrap text-[13px]">
      <span aria-hidden className={`inline-block h-2 w-2 rounded-full ${STATUS_DOT[value] || "bg-muted"}`} />
      {label || value.replace(/_/g, " ")}
    </span>
  );
}

/** Label/value rows grouped in a definition list. Used instead of one card per number. */
export function Facts({ rows, cols = 2 }: { rows: { label: ReactNode; value: ReactNode; term?: string; hint?: ReactNode }[]; cols?: 1 | 2 | 3 | 4 }) {
  const grid = { 1: "grid-cols-1", 2: "sm:grid-cols-2", 3: "sm:grid-cols-2 lg:grid-cols-3", 4: "sm:grid-cols-2 lg:grid-cols-4" }[cols];
  return (
    <dl className={`grid grid-cols-1 gap-x-6 ${grid}`}>
      {rows.map((r, i) => (
        <div key={i} className="flex items-baseline justify-between gap-3 border-b border-line py-1.5">
          <dt className="text-[13px] text-ink-2">
            {r.label}
            {r.term && <Info term={r.term} />}
          </dt>
          <dd className="num min-w-0 text-right text-[13.5px] font-medium text-ink [&_span]:whitespace-normal">
            {r.value}
            {r.hint && <div className="caption font-normal">{r.hint}</div>}
          </dd>
        </div>
      ))}
    </dl>
  );
}

export function Tabs<T extends string>({ tabs, value, onChange, label }: { tabs: { key: T; label: string }[]; value: T; onChange: (k: T) => void; label: string }) {
  return (
    <div role="tablist" aria-label={label} className="mb-4 flex flex-wrap gap-0 border-b border-line">
      {tabs.map((t) => (
        <button
          key={t.key}
          role="tab"
          aria-selected={value === t.key}
          onClick={() => onChange(t.key)}
          className={`-mb-px border-b-2 px-3.5 py-2 text-[14px] ${value === t.key ? "border-accent font-semibold text-ink" : "border-transparent text-ink-2 hover:text-accent"}`}
        >
          {t.label}
        </button>
      ))}
    </div>
  );
}

export function Field({ label, term, help, children, error, htmlFor }: { label: string; term?: string; help?: ReactNode; children: ReactNode; error?: string | null; htmlFor?: string }) {
  // Associate the label with a single native form control so screen readers (and tests) can find it by its label.
  const auto = useId();
  let body = children;
  let target = htmlFor;
  if (!target && isValidElement<{ id?: string }>(children) && typeof children.type === "string" && ["input", "select", "textarea"].includes(children.type)) {
    target = children.props.id || auto;
    body = cloneElement(children, { id: target });
  }
  return (
    <div className="space-y-1">
      <label htmlFor={target} className="label flex items-center">
        {label}
        {term && <Info term={term} />}
      </label>
      {body}
      {help && <div className="caption">{help}</div>}
      {error && <div className="text-[12px] text-bad">{error}</div>}
    </div>
  );
}

export function Segmented<T extends string>({ options, value, onChange, label }: { options: { key: T; label: string }[]; value: T; onChange: (v: T) => void; label: string }) {
  return (
    <div role="radiogroup" aria-label={label} className="inline-flex rounded-[4px] border border-line-strong bg-paper p-0.5">
      {options.map((o) => (
        <button
          key={o.key}
          role="radio"
          aria-checked={value === o.key}
          onClick={() => onChange(o.key)}
          className={`rounded-[3px] px-2.5 py-1 text-[13px] ${value === o.key ? "bg-accent text-on-accent" : "text-ink-2 hover:text-accent"}`}
        >
          {o.label}
        </button>
      ))}
    </div>
  );
}

/** The pages of a long list. Shown only when there is more than one. */
export function Pager({ page, size, total, onChange }: { page: number; size: number; total: number; onChange: (p: number) => void }) {
  const last = Math.max(1, Math.ceil(total / size));
  if (last === 1) return null;
  return (
    <nav aria-label="Pages" className="mt-3 flex items-center gap-2 text-[13px]">
      <Button size="sm" disabled={page <= 1} onClick={() => onChange(page - 1)}>Previous</Button>
      <span className="text-ink-2">Page {page} of {last}</span>
      <Button size="sm" disabled={page >= last} onClick={() => onChange(page + 1)}>Next</Button>
    </nav>
  );
}

/** A bar for work that is going on. The number stands next to it, so the bar is for the eye only. */
export function Bar({ share, failed = 0 }: { share: number; failed?: number }) {
  return <span aria-hidden className="flex h-1.5 w-full overflow-hidden rounded-full bg-line"><span className="bg-accent" style={{ width: `${Math.min(100, Math.max(2, share * 100))}%` }} /><span className="bg-bad" style={{ width: `${failed * 100}%` }} /></span>;
}

export function Note({ children, tone = "neutral" }: { children: ReactNode; tone?: "neutral" | "warn" }) {
  return (
    <div className={`rounded-[4px] border-l-[3px] px-3 py-2 text-[13px] ${tone === "warn" ? "border-warn bg-warn-wash text-ink" : "border-accent bg-accent-wash text-ink"}`}>
      {children}
    </div>
  );
}
