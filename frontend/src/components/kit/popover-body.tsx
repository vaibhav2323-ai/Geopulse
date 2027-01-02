"use client";
// The window of a Pop, on Radix. It is drawn at the end of the page, so no panel or scrolling box can cut it off.
import * as P from "@radix-ui/react-popover";
import type { ReactNode, RefObject } from "react";
import { cn } from "@/lib/cn";

/** In full screen only what lies inside the full-screen element is visible. */
const portalRoot = () => (document.fullscreenElement as HTMLElement | null) || undefined;

export default function Body({ at, align, label, className, onOpenChange, children }: { at: RefObject<HTMLButtonElement | null>; align: "start" | "center" | "end"; label: string; className: string; onOpenChange: (o: boolean) => void; children: ReactNode }) {
  return (
    <P.Root open onOpenChange={onOpenChange}>
      <P.Anchor virtualRef={at as RefObject<HTMLButtonElement>} />
      <P.Portal container={portalRoot()}>
        <P.Content align={align} aria-label={label} sideOffset={6} collisionPadding={12} className={cn("pop z-[65] max-h-[min(560px,var(--radix-popover-content-available-height))] max-w-[calc(100vw-24px)] overflow-auto outline-none", className)}
          onInteractOutside={(e) => { if (at.current?.contains(e.target as Node)) e.preventDefault(); /* the button closes it by itself */ }}
          onEscapeKeyDown={() => requestAnimationFrame(() => at.current?.focus())}>{children}</P.Content>
      </P.Portal>
    </P.Root>
  );
}
