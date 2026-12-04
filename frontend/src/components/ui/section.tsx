import * as Collapsible from "@radix-ui/react-collapsible";
import { ChevronRight } from "lucide-react";
import { useState } from "react";
import { cn } from "@/lib/utils";

/** Compact expandable section for the right panel. */
export function Section({ title, aside, defaultOpen = true, children, className }: {
  title: React.ReactNode; aside?: React.ReactNode; defaultOpen?: boolean; children: React.ReactNode; className?: string;
}) {
  const [open, setOpen] = useState(defaultOpen);
  return (
    <Collapsible.Root open={open} onOpenChange={setOpen} className={cn("border-b border-line", className)}>
      <Collapsible.Trigger className="flex w-full items-center gap-1.5 px-3 py-2 text-left hover:bg-surface-2">
        <ChevronRight className={cn("size-3 text-fg-dim transition-transform", open && "rotate-90")} />
        <span className="tm-label flex-1 !text-fg-muted">{title}</span>
        {aside}
      </Collapsible.Trigger>
      <Collapsible.Content className="px-3 pb-3">{children}</Collapsible.Content>
    </Collapsible.Root>
  );
}

export function KV({ k, v, tip }: { k: React.ReactNode; v: React.ReactNode; tip?: string }) {
  return (
    <div className="flex items-baseline justify-between gap-3 py-[3px]" title={tip}>
      <span className="text-fg-muted">{k}</span>
      <span className="tm-num text-right text-fg">{v}</span>
    </div>
  );
}

export function Empty({ children }: { children: React.ReactNode }) {
  return <div className="rounded-sm border border-dashed border-line px-3 py-3 text-[12px] text-fg-muted">{children}</div>;
}

export function ErrorNote({ error }: { error: unknown }) {
  const msg = error instanceof Error ? error.message : String(error);
  return <div className="rounded-sm border border-danger/40 bg-danger/5 px-2.5 py-2 text-[12px] text-danger break-words [overflow-wrap:anywhere]">{msg}</div>;
}
