import { cn } from "@/lib/utils";

const tones = {
  neutral: "border-line text-fg-muted",
  ok: "border-ok/40 text-ok",
  warn: "border-warn/40 text-warn",
  danger: "border-danger/40 text-danger",
  accent: "border-accent/40 text-accent",
} as const;

export function Badge({ tone = "neutral", className, children }: { tone?: keyof typeof tones; className?: string; children: React.ReactNode }) {
  return (
    <span className={cn("inline-flex h-[18px] items-center rounded-sm border px-1.5 text-[10.5px] font-medium tracking-wide", tones[tone], className)}>
      {children}
    </span>
  );
}
