"use client";
import { useRouter } from "next/navigation";
import { useEffect, useMemo, useRef, useState } from "react";
import { api } from "@/lib/api";
import { openOnMap } from "@/lib/explore";
import { ADVANCED_NAV, MORE, NAV } from "@/lib/nav";
import type { Bbox } from "@/lib/types";

type Item = { title: string; sub?: string; link: string; area?: { name: string; bbox: Bbox }; place?: { name: string; label: string; bbox: Bbox } };
type Group = { key: string; name: string; total?: number; items: Item[] };
const PAGES: Item[] = [...NAV.flatMap((g) => g.items), ...MORE.filter((m) => m.hint), ...ADVANCED_NAV.flatMap((g) => g.items.map((i) => ({ ...i, hint: "Advanced tools", admin: false })))].map((i) => ({ title: i.label, sub: "hint" in i ? i.hint : "", link: i.href, admin: "admin" in i && i.admin }) as Item);

/** One box for everything: changes, scanned areas, analyses, reports, places and pages. Arrow keys choose, Enter opens. */
export default function Search({ onClose, admin }: { onClose: () => void; admin: boolean }) {
  const router = useRouter();
  const [q, setQ] = useState("");
  const [got, setGot] = useState<{ q: string; groups: Group[] }>({ q: "", groups: [] });
  const [at, setAt] = useState(0);
  const [failed, setFailed] = useState(false);
  const input = useRef<HTMLInputElement>(null);
  const before = useRef<Element | null>(null);
  const text = q.trim();
  useEffect(() => { before.current = document.activeElement; input.current?.focus(); return () => (before.current as HTMLElement | null)?.focus?.(); }, []);
  useEffect(() => {
    if (!text) return;
    const stop = new AbortController();
    const t = setTimeout(() => { api<{ groups: Group[] }>(`/api/search?q=${encodeURIComponent(text)}`, { signal: stop.signal }).then((r) => { setGot({ q: text, groups: r.groups }); setFailed(false); }).catch(() => { if (!stop.signal.aborted) setFailed(true); }); }, 160);
    return () => { clearTimeout(t); stop.abort(); };
  }, [text]);
  const groups = useMemo<Group[]>(() => {
    const low = text.toLowerCase();
    const pages = PAGES.filter((i) => (admin || i.link !== "/admin/") && (!low || `${i.title} ${i.sub}`.toLowerCase().includes(low))).slice(0, low ? 5 : 8);
    const out: Group[] = text ? got.groups : [];
    return [...out, ...(text.length > 3 ? [{ key: "ask", name: "Ask", items: [{ title: `Ask: ${text}`, sub: "Answer from the stored evidence", link: `/ask/?q=${encodeURIComponent(text)}` }] }] : []), ...(pages.length ? [{ key: "pages", name: text ? "Pages" : "Go to", items: pages }] : [])];
  }, [text, got, admin]);
  const flat = groups.flatMap((g) => g.items);
  const pick = (i: Item) => { onClose(); if (i.area) openOnMap(i.area, router.push); else if (i.place) openOnMap({ name: i.place.label.split(",")[0], bbox: i.place.bbox }, router.push); else router.push(i.link); };
  const key = (e: React.KeyboardEvent) => {
    if (e.key === "Escape") { e.preventDefault(); onClose(); }
    else if (e.key === "ArrowDown" || e.key === "ArrowUp") { e.preventDefault(); setAt((v) => (flat.length ? (v + (e.key === "ArrowDown" ? 1 : flat.length - 1)) % flat.length : 0)); }
    else if (e.key === "Enter" && flat[at]) { e.preventDefault(); pick(flat[at]); }
    else if (e.key === "Tab") e.preventDefault();        // the window is open, so the page behind it stays out of reach
  };
  useEffect(() => { document.getElementById(`find-${at}`)?.scrollIntoView({ block: "nearest" }); }, [at]);
  return (
    <div className="fixed inset-0 z-[60] flex justify-center bg-shade/45 px-3 pt-[9vh]" onPointerDown={(e) => e.target === e.currentTarget && onClose()}>
      <div role="dialog" aria-modal aria-label="Search everything" className="pop flex h-fit max-h-[74vh] w-full max-w-[620px] flex-col overflow-hidden" onKeyDown={key}>
        <input ref={input} value={q} onChange={(e) => { setQ(e.target.value); setAt(0); }} role="combobox" aria-expanded aria-controls="find-list" aria-activedescendant={flat.length ? `find-${at}` : undefined} aria-label="Search changes, areas, places and pages" placeholder="A place, an area, a kind of change, a number or a page" maxLength={100} className="w-full border-b border-line bg-transparent px-4 py-3.5 text-[16px] text-ink outline-none placeholder:text-muted" />
        <div id="find-list" role="listbox" aria-label="Results" className="min-h-0 flex-1 overflow-y-auto py-1.5">
          {groups.map((g) => { const from = flat.indexOf(g.items[0]); return <div key={g.key} role="group" aria-label={g.name}><div className="caption px-4 pb-0.5 pt-2 font-semibold">{g.name}{g.total && g.total > g.items.length ? `, ${g.total.toLocaleString("en-GB")} in all` : ""}</div>{g.items.map((i, n) => <div key={i.link + i.title + n} id={`find-${from + n}`} role="option" aria-selected={at === from + n} onPointerMove={() => setAt(from + n)} onClick={() => pick(i)} className={`flex cursor-pointer items-baseline gap-3 px-4 py-1.5 ${at === from + n ? "bg-accent-wash" : ""}`}><span className="min-w-0 truncate text-[14px] text-ink">{i.title}</span><span className="caption min-w-0 flex-1 truncate">{i.sub}</span></div>)}</div>; })}
          {failed && <p role="alert" className="px-4 py-2 text-[13px] text-bad">The search did not answer. Pages can still be opened.</p>}
          {text && !failed && got.q === text && !got.groups.length && <p className="px-4 py-2 text-[13px] text-ink-2">Nothing in this project matches “{text}”.</p>}
        </div>
        <div className="caption flex gap-4 border-t border-line px-4 py-2 max-md:hidden"><span>↑ ↓ choose</span><span>Enter open</span><span>Esc close</span></div>
      </div>
    </div>
  );
}
