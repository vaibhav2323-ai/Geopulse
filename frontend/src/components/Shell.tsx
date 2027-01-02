"use client";
import Link from "@/components/Link";
import { usePathname, useRouter } from "next/navigation";
import { ReactNode, useEffect, useRef, useState } from "react";
import { AuthGate, useAuth } from "@/lib/auth";
import { useApi } from "@/lib/hooks";
import { setMode, useCurrentInvestigation } from "@/lib/mode";
import { ADVANCED_NAV, inMenu, NAV, NavItem, Page } from "@/lib/nav";
import { apply, setRail, useRail, useRoomy } from "@/lib/prefs";
import { openProject, ProjectList } from "@/lib/projects";
import { Tips } from "./kit/tip";
import Topbar, { useActivity } from "./Topbar";

export { ADVANCED_NAV };

/** Which project is open, and the others one can switch to. */
function ProjectSwitch({ small, data, bar }: { small?: boolean; data: ProjectList | null; /** in the bar on top, on a phone */ bar?: boolean }) {
  const [open, setOpen] = useState(false);
  const [failed, setFailed] = useState(false);
  const box = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!open) return;
    const out = (e: Event) => { if (e instanceof KeyboardEvent ? e.key === "Escape" : !box.current?.contains(e.target as Node)) setOpen(false); };
    document.addEventListener("pointerdown", out); document.addEventListener("keydown", out);
    return () => { document.removeEventListener("pointerdown", out); document.removeEventListener("keydown", out); };
  }, [open]);
  const now = data?.items.find((p) => p.project_id === data.active);
  const name = now?.name || (data ? "No project" : "…");
  return (
    <div ref={box} className={`relative ${bar ? "" : "mx-3 mb-1 border-b border-line pb-2"}`}>
      <button aria-haspopup="menu" aria-expanded={open} aria-label={`Project: ${name}. Switch project`} title={name} onClick={() => setOpen(!open)} className={`flex w-full items-center gap-2 rounded-md text-left ${bar ? "p-1" : `px-2 py-1.5 hover:bg-rail-2 ${small ? "justify-center" : ""}`}`}>
        <span aria-hidden className={`flex size-8 shrink-0 items-center justify-center rounded-md text-note font-semibold ${bar ? "bg-rail-2 text-ink" : "bg-rail-2 text-ink"}`}>{name.slice(0, 1).toUpperCase()}</span>
        {!small && !bar && <><span className="min-w-0 flex-1"><span className="block truncate text-data font-semibold text-ink">{name}</span><span className="block truncate text-note text-muted">{now ? (now.private ? "Private project" : "Shared with this server") : ""}</span></span><svg aria-hidden width="12" height="12" viewBox="0 0 12 12" fill="none" stroke="currentColor" strokeWidth="1.5" className="text-rail-text"><path d="m3 4.5 3 3 3-3" /></svg></>}
      </button>
      {open && <div role="menu" className="pop absolute left-0 top-full z-50 mt-1 w-64 p-1">
        <ul className="max-h-72 overflow-auto">{data?.items.map((p) => <li key={p.project_id}><button role="menuitemradio" aria-checked={p.project_id === data.active} onClick={() => (p.project_id === data.active ? setOpen(false) : openProject(p.project_id).catch(() => setFailed(true)))} className={`flex w-full items-center justify-between gap-2 rounded-md px-2 py-1.5 text-left text-note hover:bg-wash ${p.project_id === data.active ? "font-semibold" : ""}`}><span className="truncate">{p.name}</span><span className="caption shrink-0 font-normal">{p.private ? p.role : "shared"}</span></button></li>)}</ul>
        {failed && <p role="alert" className="px-2 py-1 text-note text-bad">This project could not be opened. Load the page again.</p>}
        <Link href="/projects/" role="menuitem" prefetch={false} onClick={() => setOpen(false)} className="mt-1 block border-t border-line px-2 py-2 text-note no-underline">Manage projects</Link>
      </div>}
    </div>
  );
}

/** The sign of GeoPulse: a piece of ground, and the beat of its changes across it. */
const Mark = () => <svg width="26" height="26" viewBox="0 0 26 26" aria-hidden fill="none" className="shrink-0 text-ink" strokeLinecap="round" strokeLinejoin="round"><path d="M13 2.5 23.5 8.2v9.6L13 23.5 2.5 17.8V8.2Z" stroke="currentColor" strokeWidth="1.6" /><path d="M2.8 13h5.7l2.3-4.3 4 8.6 2.4-4.3h6" stroke="#f06418" strokeWidth="1.9" /></svg>;

export default function Shell({ children }: { children: ReactNode }) {
  return <AuthGate><Tips><Frame>{children}</Frame></Tips></AuthGate>;
}

function Frame({ children }: { children: ReactNode }) {
  const pathname = usePathname() || "/";
  const router = useRouter();
  const { state } = useAuth();
  const { data: activity, down, reload } = useActivity();
  const { data: projects, reload: reloadProjects } = useApi<ProjectList>("/api/projects");
  useEffect(() => { window.addEventListener("geopulse:projects", reloadProjects); return () => window.removeEventListener("geopulse:projects", reloadProjects); }, [reloadProjects]);
  useEffect(() => { apply(); const m = window.matchMedia("(prefers-color-scheme: dark)"); m.addEventListener("change", apply); return () => m.removeEventListener("change", apply); }, []);
  const current = useCurrentInvestigation();
  const rail = useRail();
  const advanced = pathname.startsWith("/advanced"), map = pathname === "/", bare = map || pathname === "/overview/";
  // On a laptop the map keeps the width for itself until the person opens the menu. Windows under 1100 pixels always do.
  const roomy = useRoomy();
  const small = advanced || (map && !roomy ? rail !== "open" : rail === "small");
  const admin = !state?.auth_enabled || state.user?.role === "admin";
  const items = NAV.map((g) => ({ ...g, items: g.items.filter((i) => !i.admin || (admin && state?.auth_enabled)) }));
  const phoneMore = !NAV.some((g) => g.items.some((i) => i.phone && i.href !== "/more/" && inMenu(i, pathname)));
  useEffect(() => setMode(advanced ? "advanced" : "guided"), [advanced]);
  const words = small ? "hidden" : "hidden min-[1100px]:inline";
  const wait: Record<string, [number, string] | undefined> = { "/monitoring/": activity?.unread ? [activity.unread, "unread alerts"] : undefined, "/investigations/": activity?.running.length ? [activity.running.length, "running"] : undefined, "/events/": activity?.assigned_to_me ? [activity.assigned_to_me, "wait for your check"] : undefined };

  const entry = (i: Page) => { const on = inMenu(i, pathname), n = wait[i.href]; return (
    <Link key={i.href} href={i.href} title={i.label} aria-current={on ? "page" : undefined} className={`relative flex min-h-[38px] items-center gap-3 rounded-md no-underline ${small ? "justify-center px-1" : "justify-center px-1 min-[1100px]:justify-start min-[1100px]:px-3"} ${on ? "bg-accent-wash font-semibold text-ink before:absolute before:inset-y-2 before:left-0 before:w-[3px] before:rounded-full before:bg-accent" : "text-rail-text hover:bg-rail-2/60 hover:text-ink"}`}>
      {i.icon && <i.icon aria-hidden className={`size-5 shrink-0 ${on ? "text-accent" : ""}`} strokeWidth={1.75} />}
      <span className={`nav-label flex-1 truncate text-body ${small ? "sr-only" : "max-[1099px]:sr-only"}`}>{i.label}</span>
      {n && <span className={`num rounded-full bg-accent px-1.5 text-mini font-semibold leading-5 text-on-accent ${small ? "absolute right-0 top-0" : "max-[1099px]:absolute max-[1099px]:right-0 max-[1099px]:top-0"}`} aria-label={`${n[0]} ${n[1]}`}>{n[0]}</span>}
    </Link>); };

  return (
    <div className="flex min-h-dvh">
      <a href="#main" className="sr-only focus:not-sr-only focus:fixed focus:left-2 focus:top-2 focus:z-[70] focus:bg-paper focus:p-2">Skip to content</a>
      <aside className={`sticky top-0 z-50 hidden h-dvh w-[68px] shrink-0 flex-col border-r border-line bg-rail md:flex ${small ? "" : "min-[1100px]:w-[240px]"}`}>
        <Link href="/overview/" aria-label="GeoPulse, open the overview" className={`flex h-14 shrink-0 items-center justify-center gap-2.5 no-underline ${small ? "" : "min-[1100px]:justify-start min-[1100px]:px-5"}`}>
          <Mark />
          <span className={`text-title font-semibold tracking-[-.02em] text-ink ${words}`}>GeoPulse</span>
        </Link>
        {small ? <ProjectSwitch small data={projects} /> : <><div className="min-[1100px]:hidden"><ProjectSwitch small data={projects} /></div><div className="max-[1099px]:hidden"><ProjectSwitch data={projects} /></div></>}
        <nav className="main-nav min-h-0 flex-1 overflow-y-auto px-3 pb-3" aria-label="Main">
          {items.map((g) => <div key={g.group} className="nav-group pt-3"><div className={`nav-group-name px-3 pb-1 text-note font-medium text-muted ${small ? "hidden" : "max-[1099px]:hidden"}`}>{g.group}</div><div className="space-y-px">{g.items.map(entry)}</div></div>)}
        </nav>
      </aside>
      <div className="flex min-w-0 flex-1 flex-col">
        <Topbar path={pathname} activity={activity} down={down} reload={reload} onRail={() => setRail(small ? "open" : "small")} project={<ProjectSwitch bar data={projects} />} />
        <div className="flex min-w-0 flex-1">
          {advanced && <aside className="hidden w-[240px] shrink-0 border-r border-line bg-paper lg:block"><div className="sticky top-14 max-h-[calc(100dvh-56px)] overflow-y-auto px-2 py-4">
            <button className="mb-3 px-2.5 text-note text-accent" onClick={() => router.push(current ? `/investigation/?id=${current}` : "/overview/")}>‹ Leave the advanced tools</button>
            <nav aria-label="Advanced tools">{ADVANCED_NAV.map((g) => <div key={g.group} className="mb-3"><div className="kicker px-2.5 pb-1">{g.group}</div><div className="space-y-0.5">{g.items.map((i) => <SideLink key={i.href} item={i} active={pathname.startsWith(i.href) && !(i.href === "/advanced/" && pathname !== "/advanced/")} />)}</div></div>)}</nav>
          </div></aside>}
          <main id="main" className={map ? "min-w-0 flex-1" : bare ? "min-w-0 flex-1 max-md:pb-14" : "mx-auto min-w-0 max-w-[1560px] flex-1 px-4 pb-20 pt-6 md:pb-10 lg:px-8"}>{children}</main>
        </div>
      </div>
      <nav aria-label="Main, short" className="fixed inset-x-0 bottom-0 z-40 flex h-[56px] border-t border-line bg-paper md:hidden">
        {NAV.flatMap((g) => g.items).filter((i) => i.phone).map((i) => { const on = i.href === "/more/" ? phoneMore : inMenu(i, pathname); return <Link key={i.href} href={i.href} aria-current={on ? "page" : undefined} className={`flex min-w-0 flex-1 flex-col items-center justify-center gap-0.5 text-mini no-underline ${on ? "font-semibold text-accent-strong" : "text-ink-2"}`}>{i.icon && <i.icon aria-hidden className="size-5" strokeWidth={1.75} />}{i.label}</Link>; })}
      </nav>
    </div>
  );
}

function SideLink({ item, active }: { item: NavItem; active: boolean }) {
  return <Link href={item.href} aria-current={active ? "page" : undefined} className={`block rounded-md px-2.5 py-[5px] text-data no-underline ${active ? "bg-accent-wash font-semibold text-accent-strong" : "text-ink-2 hover:bg-wash hover:text-ink"}`}>{item.label}</Link>;
}
