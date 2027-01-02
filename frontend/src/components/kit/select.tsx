"use client";
// A choice from a list, after shadcn/ui on Radix. For places where a browser's own list would be cut off or look foreign. Plain forms keep the browser's own.
import { Check, ChevronDown } from "lucide-react";
import * as S from "@radix-ui/react-select";
import type { ReactNode } from "react";
import { cn } from "@/lib/cn";
import { portalRoot } from "./popover";

export type Option = { value: string; label: ReactNode; note?: ReactNode; disabled?: boolean };
export default function Select({ label, value, options, onChange, className, placeholder, disabled }: { label: string; value: string; options: Option[]; onChange: (v: string) => void; className?: string; placeholder?: string; disabled?: boolean }) {
  return (
    <S.Root value={value} onValueChange={onChange} disabled={disabled}>
      <S.Trigger aria-label={label} className={cn("inline-flex h-8 min-w-0 items-center justify-between gap-2 rounded-[5px] border border-line-strong bg-paper px-2.5 text-left text-[13px] text-ink hover:border-accent disabled:opacity-50 data-[placeholder]:text-muted [&>span]:truncate", className)}>
        <S.Value placeholder={placeholder} /><S.Icon asChild><ChevronDown aria-hidden className="size-3.5 shrink-0 text-muted" /></S.Icon>
      </S.Trigger>
      <S.Portal container={portalRoot()}><S.Content position="popper" sideOffset={4} collisionPadding={12} className="pop z-[65] max-h-[min(340px,var(--radix-select-content-available-height))] min-w-[var(--radix-select-trigger-width)] max-w-[calc(100vw-24px)] overflow-hidden">
        <S.Viewport className="p-1">{options.map((o) => <S.Item key={o.value} value={o.value} disabled={o.disabled} className="flex cursor-default select-none items-center gap-2 rounded-[4px] py-1.5 pl-2 pr-2.5 text-[13px] outline-none data-[disabled]:opacity-45 data-[highlighted]:bg-accent-wash">
          <span className="w-4 shrink-0"><S.ItemIndicator><Check aria-hidden className="size-3.5 text-accent" /></S.ItemIndicator></span><S.ItemText>{o.label}</S.ItemText>{o.note && <span className="caption ml-auto pl-3">{o.note}</span>}</S.Item>)}</S.Viewport>
      </S.Content></S.Portal>
    </S.Root>
  );
}
