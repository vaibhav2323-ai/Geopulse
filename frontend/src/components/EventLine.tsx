"use client";
import Link from "@/components/Link";
import { familyColor, FoundEvent } from "@/lib/explore";
import { fmt, fmtDate } from "@/lib/format";

/** One change in a list: kind, place, size and date. */
export function EventLine({ e, note, href }: { e: FoundEvent; note?: string; href?: string }) {
  return <li className="border-b border-line last:border-0"><Link href={href || `/event/?id=${e.event_id}`} className="flex gap-2.5 py-2 no-underline hover:bg-wash"><span aria-hidden className="mt-[6px] h-2.5 w-2.5 shrink-0 rounded-full" style={{ background: familyColor(e.family) }} /><span className="min-w-0"><span className="block text-[13.5px] font-medium text-ink">{e.name}</span><span className="caption block">{[e.place, `${fmt(e.area_ha, 1)} ha`, `first seen ${fmtDate(e.first)}`, note].filter(Boolean).join(", ")}</span></span></Link></li>;
}
