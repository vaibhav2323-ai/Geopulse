"use client";
import dynamic from "next/dynamic";
import Link from "@/components/Link";
import { ReactNode, useCallback, useEffect, useState } from "react";
import { api, apiBase } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { useCrumbText } from "@/lib/crumb";
import { fmtInt } from "@/lib/format";
import { Bell, CircleHelp, Menu, Search as SearchIcon } from "lucide-react";
import { Pop } from "./kit/popover";
import { trail } from "@/lib/nav";
import { setSpeed, setTheme, Speed, Theme, useSpeed, useTheme } from "@/lib/prefs";

export type Running = { job_id: string; kind: string; what: string; name: string; status: string; progress: number; message: string | null; updated_at: string; link: string | null; tiles: { total: number; done: number; failed: number; waiting: number; running: number } | null };
export type Activity = { version: string; running: Running[]; unread: number; news: { id: number; created_at: string; title: string; body: string; link: string | null; read_at: string | null }[]; waiting_for_review: number; assigned_to_me: number };

const Search = dynamic(() => import("./Search"), { ssr: false });

/** One question to the server for everything in the frame. Asked often while work runs, seldom otherwise, and never for a hidden tab. */
export function useActivity() {
  const [data, setData] = useState<Activity | null>(null);
  const [down, setDown] = useState(false);
  const speed = useSpeed();
  const load = useCallback(() => api<Activity>("/api/activity").then((a) => { setData(a); setDown(false); }).catch((e) => setDown(e.status === 0 || e.status >= 500)), []);
  const busy = !!data?.running.length;
  useEffect(() => {
    load();
    const t = setInterval(() => { if (!document.hidden) load(); }, (busy ? 6000 : 30000) * (speed === "light" ? 2 : 1));
    const now = () => { if (!document.hidden) load(); };
    window.addEventListener("geopulse:notifications", now);
    document.addEventListener("visibilitychange", now);
    return () => { clearInterval(t); window.removeEventListener("geopulse:notifications", now); document.removeEventListener("visibilitychange", now); };
  }, [load, busy, speed]);
  return { data, down, reload: load };
}

const ICON = "size-[18px]";
const TOOL = "relative inline-flex h-8 min-w-8 items-center justify-center gap-1.5 rounded-[5px] px-1.5 text-[13px] text-ink-2 hover:bg-rail-2 hover:text-ink";

export const ago = (iso: string) => { const m = Math.max(0, (Date.now() - Date.parse(iso)) / 60000); return m < 1 ? "just now" : m < 60 ? `${Math.round(m)} min ago` : m < 1440 ? `${Math.round(m / 60)} h ago` : `${Math.round(m / 1440)} days ago`; };
/** "12 of 40 parts done, 2 failed" */
export const partsText = (t: NonNullable<Running["tiles"]>) => `${fmtInt(t.done)} of ${fmtInt(t.total)} parts done${t.failed ? `, ${fmtInt(t.failed)} failed` : ""}${t.waiting ? `, ${fmtInt(t.waiting)} waiting` : ""}`;

export function Work({ job: j, onOpen }: { job: Running; onOpen?: () => void }) {
  const pct = Math.round(100 * (j.tiles ? (j.tiles.done + j.tiles.failed) / Math.max(1, j.tiles.total) : j.progress));
  const body = <><span className="flex items-baseline justify-between gap-2"><span className="min-w-0 truncate text-[13.5px] font-medium text-ink">{j.what}{j.name ? `: ${j.name}` : ""}</span><span className="num caption shrink-0">{j.status === "queued" ? "waiting" : `${pct}%`}</span></span>
    <span className="mt-1 block h-1 overflow-hidden rounded-full bg-line" role="progressbar" aria-label={`${j.what} ${j.name}`} aria-valuenow={pct} aria-valuemin={0} aria-valuemax={100}><span className="block h-full bg-accent" style={{ width: `${pct}%` }} /></span>
    <span className="caption mt-1 block">{j.tiles ? partsText(j.tiles) : j.message || (j.status === "queued" ? "Waits for a free worker" : "Working")}. Updated {ago(j.updated_at)}</span></>;
  return j.link ? <Link href={j.link} onClick={onOpen} className="block px-3.5 py-2.5 no-underline hover:bg-wash">{body}</Link> : <div className="px-3.5 py-2.5">{body}</div>;
}

export function Choice<T extends string>({ label, value, options, onChange }: { label: string; value: T; options: [T, string][]; onChange: (v: T) => void }) {
  return <fieldset className="px-3.5 py-2"><legend className="caption float-left mb-1 w-full">{label}</legend><div className="flex clear-both rounded-[5px] border border-line-strong p-0.5">{options.map(([k, l]) => <button key={k} role="radio" aria-checked={value === k} onClick={() => onChange(k)} className={`flex-1 rounded-[3px] px-1.5 py-1 text-[12.5px] ${value === k ? "bg-accent text-on-accent" : "text-ink-2 hover:text-ink"}`}>{l}</button>)}</div></fieldset>;
}

export default function Topbar({ path, activity, down, reload, onRail, project }: { path: string; activity: Activity | null; down: boolean; reload: () => void; onRail: () => void; project: ReactNode }) {
  const { state, signOut } = useAuth();
  const theme = useTheme(), speed = useSpeed();
  const last = useCrumbText();
  const [find, setFind] = useState(false);
  const way = trail(path);
  useEffect(() => {
    const k = (e: KeyboardEvent) => {
      const typing = (e.target as HTMLElement)?.closest?.("input, textarea, select, [contenteditable]");
      if ((e.key.toLowerCase() === "k" && (e.ctrlKey || e.metaKey)) || (e.key === "/" && !typing)) { e.preventDefault(); setFind(true); }
    };
    document.addEventListener("keydown", k);
    return () => document.removeEventListener("keydown", k);
  }, []);
  const title = last || way[way.length - 1]?.label;
  useEffect(() => { document.title = title ? `${title} · GeoPulse` : "GeoPulse"; }, [title]);
  const run = activity?.running || [];
  const read = () => api("/api/notifications/read", { method: "POST", json: {} }).then(reload).catch(() => undefined);
  const user = state?.user;
  return (
    <div className="topbar sticky top-0 z-40 flex h-12 items-center gap-1 border-b border-line bg-wash px-2 md:px-3">
      <button onClick={onRail} aria-label="Make the menu wider or narrower" title="Menu" className={`${TOOL} max-md:hidden`}><Menu aria-hidden className={ICON} /></button>
      <div className="md:hidden">{project}</div>
      <nav aria-label="Path" className="min-w-0 flex-1"><ol className="flex min-w-0 items-center gap-1.5 text-[14.5px]">
        {way.map((i, n) => { const end = n === way.length - 1 && !last; return <li key={i.href} className={`flex items-center gap-1.5 whitespace-nowrap ${end ? "" : "max-sm:hidden"}`}>{n > 0 && <span aria-hidden className="text-muted">/</span>}{end ? <span aria-current="page" className="font-semibold text-ink">{i.label}</span> : <Link href={i.href} prefetch={false} className="text-ink-2 no-underline hover:text-accent">{i.label}</Link>}</li>; })}
        {last && <li className="flex min-w-0 items-center gap-1.5"><span aria-hidden className="text-muted max-sm:hidden">/</span><span aria-current="page" className="truncate font-semibold text-ink">{last}</span></li>}
      </ol></nav>
      <button onClick={() => setFind(true)} aria-label="Search everything" title="Search changes, areas, places and pages (Ctrl K)" className="inline-flex h-8 items-center gap-2 rounded-[5px] border border-line-strong bg-paper px-2.5 text-[14px] text-muted hover:border-accent md:w-[min(280px,26vw)] max-md:border-0 max-md:bg-transparent">
        <SearchIcon aria-hidden className="size-4" /><span className="flex-1 truncate text-left max-md:hidden">Search everything</span><kbd aria-hidden className="rounded-[3px] border border-line-strong px-1 font-sans text-[11px] max-lg:hidden">Ctrl K</kbd>
      </button>
      {down && <Link href="/settings/" role="status" className="flex items-center gap-1.5 whitespace-nowrap rounded-[5px] bg-bad-wash px-2 py-1 text-[12.5px] font-medium text-bad no-underline"><span aria-hidden className="h-2 w-2 rounded-full bg-bad" />No server</Link>}
      {run.length > 0 && <Pop wide label={`${run.length} ${run.length === 1 ? "job is" : "jobs are"} running or waiting`} className={TOOL} button={<><span aria-hidden className="spin h-3.5 w-3.5 animate-spin rounded-full border-2 border-line-strong border-t-accent" /><span className="num max-lg:hidden">{run.length} running</span></>}>
        {(close) => <><h2 className="px-3.5 pb-1 pt-3 text-[14px] font-semibold">Work in progress</h2><div className="divide-y divide-line">{run.map((j) => <Work key={j.job_id} job={j} onOpen={close} />)}</div><p className="caption border-t border-line px-3.5 py-2">You can leave the page. The work goes on.</p></>}
      </Pop>}
      <Pop wide label={activity?.unread ? `${activity.unread} unread messages` : "Messages"} className={TOOL} button={<><Bell aria-hidden className={ICON} />{!!activity?.unread && <span className="num absolute right-0 top-0 min-w-4 rounded-full bg-accent px-1 text-center text-[10px] font-semibold leading-4 text-on-accent">{activity.unread > 99 ? "99+" : activity.unread}</span>}</>}>
        {(close) => <><div className="flex items-center justify-between px-3.5 pb-1 pt-3"><h2 className="text-[14px] font-semibold">Messages</h2>{!!activity?.unread && <button className="text-[12.5px] text-accent" onClick={read}>Mark all as read</button>}</div>
          {!!activity && activity.assigned_to_me + activity.waiting_for_review > 0 && <div className="border-b border-line px-3.5 pb-2 text-[13px] text-ink-2">{activity.assigned_to_me > 0 && <Link href="/events/?view=assigned" onClick={close} className="block font-medium">{fmtInt(activity.assigned_to_me)} {activity.assigned_to_me === 1 ? "change waits" : "changes wait"} for your check</Link>}<Link href="/events/?review=pending&sort=priority" onClick={close} className="block">{fmtInt(activity.waiting_for_review)} changes were not checked by anybody yet</Link></div>}
          {activity?.news.length ? <ul className="divide-y divide-line">{activity.news.map((n) => { const text = <><span className="flex gap-2"><span aria-hidden className={`mt-[7px] h-1.5 w-1.5 shrink-0 rounded-full ${n.read_at ? "" : "bg-accent"}`} /><span className="min-w-0"><span className={`block text-[13.5px] text-ink ${n.read_at ? "" : "font-semibold"}`}>{n.title}</span><span className="line-clamp-2 text-[12.5px] text-ink-2">{n.body}</span><span className="caption block">{ago(n.created_at)}</span></span></span></>; return <li key={n.id}>{n.link ? <Link href={n.link} onClick={close} className="block px-3.5 py-2 no-underline hover:bg-wash">{text}</Link> : <div className="px-3.5 py-2">{text}</div>}</li>; })}</ul> : <p className="px-3.5 py-4 text-[13px] text-ink-2">No messages yet. Have an area checked regularly, and alerts arrive here.</p>}
          <Link href="/monitoring/?tab=alerts" onClick={close} className="block border-t border-line px-3.5 py-2 text-[13px] no-underline">All alerts</Link></>}
      </Pop>
      <Link href="/help/" prefetch={false} aria-label="Help" title="Help" className={`${TOOL} no-underline max-md:hidden`}><CircleHelp aria-hidden className={ICON} /></Link>
      <Pop label="Account and appearance" className={TOOL} button={<span className="flex h-7 w-7 items-center justify-center rounded-full bg-accent-wash text-[12px] font-semibold text-accent-strong">{(user?.username || "L").slice(0, 1).toUpperCase()}</span>}>
        {(close) => <div className="py-1.5"><div className="border-b border-line px-3.5 pb-2 pt-1"><div className="truncate text-[13.5px] font-semibold">{user?.username || "This computer"}</div><div className="caption">{state?.auth_enabled ? ({ admin: "Administrator", analyst: "Analyst", viewer: "Viewer" } as Record<string, string>)[user?.role || ""] : "No sign-in is needed here"}</div></div>
          <Choice<Theme> label="Appearance" value={theme} onChange={setTheme} options={[["system", "System"], ["light", "Light"], ["dark", "Dark"]]} />
          <Choice<Speed> label="Speed mode" value={speed} onChange={setSpeed} options={[["light", "Lightweight"], ["balanced", "Balanced"], ["high", "Detailed"]]} />
          <ul className="border-t border-line pt-1 text-[13.5px]">{([["/account/", "Account"], ["/settings/", "Settings"], ["/system/", "System health"], ["/help/", "Help"]] as const).filter(([h]) => h !== "/account/" || state?.auth_enabled).map(([h, l]) => <li key={h}><Link href={h} prefetch={false} onClick={close} className="block px-3.5 py-1.5 text-ink no-underline hover:bg-wash">{l}</Link></li>)}
            {state?.auth_enabled && <li><button onClick={signOut} className="block w-full px-3.5 py-1.5 text-left hover:bg-wash">Sign out</button></li>}</ul>
          <p className="caption border-t border-line px-3.5 pt-1.5">Version {activity?.version || "…"}{apiBase() ? `, ${apiBase()}` : ""}</p></div>}
      </Pop>
      {find && <Search onClose={() => setFind(false)} admin={user?.role === "admin"} />}
    </div>
  );
}
