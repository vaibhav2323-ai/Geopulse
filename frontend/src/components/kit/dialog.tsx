"use client";
import { X } from "lucide-react";
import * as D from "@radix-ui/react-dialog";
import type { ReactNode } from "react";
import { cn } from "@/lib/cn";
import { portalRoot } from "./popover";

/** A window over the page. The page behind it stays out of reach until it is closed. `full` uses the whole screen, for pictures. */
export default function Dialog({ open, onClose, title, note, children, full, className }: { open: boolean; onClose: () => void; title: string; note?: ReactNode; children: ReactNode; full?: boolean; className?: string }) {
  return (
    <D.Root open={open} onOpenChange={(o) => !o && onClose()}>
      <D.Portal container={portalRoot()}>
        <D.Overlay className="fixed inset-0 z-[60] bg-black/60" />
        <D.Content aria-describedby={undefined} className={cn("pop fixed z-[61] flex flex-col overflow-hidden outline-none", full ? "inset-3 max-md:inset-0 max-md:rounded-none" : "left-1/2 top-[12vh] max-h-[76vh] w-[min(480px,calc(100vw-24px))] -translate-x-1/2", className)}>
          <div className="flex shrink-0 items-center gap-3 border-b border-line px-4 py-2.5"><D.Title className="min-w-0 truncate text-[15px] font-semibold">{title}</D.Title>{note && <span className="caption min-w-0 truncate">{note}</span>}<D.Close aria-label="Close" className="ml-auto inline-flex size-8 items-center justify-center rounded-[5px] text-ink-2 hover:bg-wash hover:text-ink"><X aria-hidden className="size-4" /></D.Close></div>
          <div className="min-h-0 flex-1 overflow-auto">{children}</div>
        </D.Content>
      </D.Portal>
    </D.Root>
  );
}
