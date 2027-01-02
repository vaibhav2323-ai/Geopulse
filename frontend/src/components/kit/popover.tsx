"use client";
// A small window at a button. The code that places it (Radix, 30 KB) is loaded when the pointer or the keyboard reaches the first such button, so no page waits for it.
import { lazy, Suspense, useRef, useState, type ReactNode } from "react";

const load = () => import("./popover-body");
const Body = lazy(load);

/** A button with a small window under it. Closes with Escape, with a click beside it and when something in it was chosen. */
export function Pop({ label, button, children, className = "", body = "", wide, align = "end", open, onOpenChange }: { label: string; button: ReactNode; children: ReactNode | ((close: () => void) => ReactNode); className?: string; /** classes of the window, with its width */ body?: string; wide?: boolean; align?: "start" | "center" | "end"; open?: boolean; onOpenChange?: (o: boolean) => void }) {
  const [own, setOwn] = useState(false), at = useRef<HTMLButtonElement>(null);
  const on = open ?? own, set = onOpenChange ?? setOwn;
  const soon = () => void load().catch(() => undefined);
  return (
    <>
      <button ref={at} type="button" aria-label={label} title={label} aria-haspopup="dialog" aria-expanded={on} data-state={on ? "open" : "closed"} className={className} onPointerEnter={soon} onFocus={soon} onClick={() => set(!on)}>{button}</button>
      {on && <Suspense fallback={null}><Body at={at} align={align} label={label} className={body || (wide ? "w-[360px]" : "w-64")} onOpenChange={set}>{typeof children === "function" ? children(() => set(false)) : children}</Body></Suspense>}
    </>
  );
}
