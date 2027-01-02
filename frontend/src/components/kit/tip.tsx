"use client";
import * as T from "@radix-ui/react-tooltip";
import type { ReactElement, ReactNode } from "react";
import { portalRoot } from "./popover";

export const Tips = ({ children }: { children: ReactNode }) => <T.Provider delayDuration={350} skipDelayDuration={200}>{children}</T.Provider>;
/** A word or two at a button that shows only an icon. The button keeps its own accessible name. */
export function Tip({ text, side = "bottom", children, off }: { text: ReactNode; side?: "top" | "right" | "bottom" | "left"; children: ReactElement; off?: boolean }) {
  if (off) return children;
  return <T.Root><T.Trigger asChild>{children}</T.Trigger><T.Portal container={portalRoot()}><T.Content side={side} sideOffset={6} collisionPadding={8} className="z-[70] max-w-64 rounded-[4px] bg-tip px-2 py-1 text-[12px] leading-snug text-on-tip">{text}</T.Content></T.Portal></T.Root>;
}
