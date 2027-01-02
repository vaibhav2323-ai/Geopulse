"use client";
// A small window at a button, after shadcn/ui on Radix. It is drawn at the end of the page, so no panel or scrolling box can cut it off.
import * as P from "@radix-ui/react-popover";
import type { ComponentProps, ReactNode } from "react";
import { useState } from "react";
import { cn } from "@/lib/cn";

/** In full screen only what lies inside the full-screen element is visible. */
export const portalRoot = () => (typeof document === "undefined" ? undefined : (document.fullscreenElement as HTMLElement | null) || undefined);

export const PopoverBody = ({ className, sideOffset = 6, ...rest }: ComponentProps<typeof P.Content>) => (
  <P.Portal container={portalRoot()}><P.Content sideOffset={sideOffset} collisionPadding={12} className={cn("pop z-[65] max-h-[min(560px,var(--radix-popover-content-available-height))] max-w-[calc(100vw-24px)] overflow-auto outline-none", className)} {...rest} /></P.Portal>
);

/** A button with a small window under it. Closes with Escape, with a click beside it and when something in it was chosen. */
export function Pop({ label, button, children, className = "", body = "", wide, align = "end", open, onOpenChange }: { label: string; button: ReactNode; children: ReactNode | ((close: () => void) => ReactNode); className?: string; /** classes of the window, with its width */ body?: string; wide?: boolean; align?: "start" | "center" | "end"; open?: boolean; onOpenChange?: (o: boolean) => void }) {
  const [own, setOwn] = useState(false);
  const on = open ?? own, set = onOpenChange ?? setOwn;
  return (
    <P.Root open={on} onOpenChange={set}>
      <P.Trigger aria-label={label} title={label} className={className}>{button}</P.Trigger>
      <PopoverBody align={align} aria-label={label} className={body || (wide ? "w-[360px]" : "w-64")}>{typeof children === "function" ? children(() => set(false)) : children}</PopoverBody>
    </P.Root>
  );
}
