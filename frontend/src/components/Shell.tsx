"use client";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { ReactNode, useEffect, useRef, useState } from "react";
import { AuthGate, useAuth } from "@/lib/auth";
import { useApi } from "@/lib/hooks";
import { setMode, useCurrentInvestigation } from "@/lib/mode";
import { ADVANCED_NAV, inMenu, NAV, NavItem, Page } from "@/lib/nav";
import { apply, setRail, useRail } from "@/lib/prefs";
import { openProject, ProjectList } from "@/lib/projects";
import Topbar, { useActivity } from "./Topbar";

export { ADVANCED_NAV };

/** Pages are fetched when the mouse or the keyboard reaches their link. Fetching all of them with every page cost a weak computer 40 requests. */
function Go({ href, ...rest }: React.ComponentProps<typeof Link> & { href: string }) {
  const router = useRouter();
  const ahead = () => router.prefetch(href);
  return <Link href={href} prefetch={false} onPointerEnter={ahead} onFocus={ahead} {...rest} />;
}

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
    <div ref={box} className={`relative ${bar ? "" : "mx-2 mb-2"}`}>
      <button aria-haspopup="menu" aria-expanded={open} aria-label={`Project: ${name}. Switch project`} title={name} onClick={() => setOpen(!open)} className={`flex w-full items-center gap-2 rounded-[6px] text-left ${bar ? "p-1" : `bg-rail-2 px-2 py-1.5 hover:brightness-125 ${small ? "justify-center" : ""}`}`}>
        <span aria-hidden className={`flex h-6 w-6 shrink-0 items-center justify-center rounded-[4px] text-[12px] font-semibold ${bar ? "bg-accent text-on-accent" : "bg-white/15 text-white"}`}>{name.slice(0, 1).toUpperCase()}</span>
        {!small && !bar && <><span className="min-w-0 flex-1"><span className="block truncate text-[13px] font-semibold text-white">{name}</span><span className="block text-[11.5px] text-rail-text">{now ? (now.private ? "Private project" : "Shared with this server") : ""}</span></span><svg aria-hidden width="12" height="12" viewBox="0 0 12 12" fill="none" stroke="currentColor" strokeWidth="1.5" className="text-rail-text"><path d="m3 4.5 3 3 3-3" /></svg></>}
      </button>
      {open && <div role="menu" className="pop absolute left-0 top-full z-50 mt-1 w-64 p-1">
        <ul className="max-h-72 overflow-auto">{data?.items.map((p) => <li key={p.project_id}><button role="menuitemradio" aria-checked={p.project_id === data.active} onClick={() => (p.project_id === data.active ? setOpen(false) : openProject(p.project_id).catch(() => setFailed(true)))} className={`flex w-full items-center justify-between gap-2 rounded-[4px] px-2 py-1.5 text-left text-[13px] hover:bg-wash ${p.project_id === data.active ? "font-semibold" : ""}`}><span className="truncate">{p.name}</span><span className="caption shrink-0 font-normal">{p.private ? p.role : "shared"}</span></button></li>)}</ul>
        {failed && <p role="alert" className="px-2 py-1 text-[12px] text-bad">This project could not be opened. Load the page again.</p>}
        <Link href="/projects/" role="menuitem" prefetch={false} onClick={() => setOpen(false)} className="mt-1 block border-t border-line px-2 py-2 text-[13px] no-underline">Manage projects</Link>
      </div>}
    </div>
  );
}

export default function Shell({ children }: { children: ReactNode }) {
  return <AuthGate><Frame>{children}</Frame></AuthGate>;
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
  const advanced = pathname.startsWith("/advanced"), map = pathname === "/";
  // The map and the advanced tools need the width themselves, and so do windows under 1100 pixels. A choice of the person counts for the other pages.
  const small = map || advanced || rail === "small";
  const admin = !state?.auth_enabled || state.user?.role === "admin";
  const items = NAV.map((g) => ({ ...g, items: g.items.filter((i) => !i.admin || (admin && state?.auth_enabled)) }));
  const phoneMore = !NAV.some((g) => g.items.some((i) => i.phone && i.href !== "/more/" && inMenu(i, pathname)));
  useEffect(() => setMode(advanced ? "advanced" : "guided"), [advanced]);
  const words = small ? "hidden" : "hidden min-[1100px]:inline";
  const wait: Record<string, [number, string] | undefined> = { "/monitoring/": activity?.unread ? [activity.unread, "unread alerts"] : undefined, "/investigations/": activity?.running.length ? [activity.running.length, "running"] : undefined, "/events/": activity?.assigned_to_me ? [activity.assigned_to_me, "wait for your check"] : undefined };

  const entry = (i: Page) => { const on = inMenu(i, pathname), n = wait[i.href]; return (
    <Go key={i.href} href={i.href} title={i.label} aria-current={on ? "page" : undefined} className={`relative flex items-center gap-2.5 rounded-[5px] py-[6px] no-underline ${small ? "justify-center px-1" : "justify-center px-1 min-[1100px]:justify-start min-[1100px]:px-2.5"} ${on ? "bg-rail-2 font-semibold text-white" : "text-rail-text hover:bg-rail-2/60 hover:text-white"}`}>
      {on && <span aria-hidden className="absolute inset-y-1.5 left-0 w-[3px] rounded-full bg-[#5cbad2]" />}
      <svg className="shrink-0" width="19" height="19" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinejoin="round" strokeLinecap="round" aria-hidden>{i.icon}</svg>
      <span className={`nav-label flex-1 truncate text-[13.5px] ${small ? "sr-only" : "max-[1099px]:sr-only"}`}>{i.label}</span>
      {n && <span className={`num rounded-full bg-[#5cbad2] px-1.5 text-[10.5px] font-semibold leading-4 text-[#06212a] ${small ? "absolute right-0 top-0" : "max-[1099px]:absolute max-[1099px]:right-0 max-[1099px]:top-0"}`} aria-label={`${n[0]} ${n[1]}`}>{n[0]}</span>}
    </Go>); };

  return (
    <div className="flex min-h-dvh">
      <a href="#main" className="sr-only focus:not-sr-only focus:fixed focus:left-2 focus:top-2 focus:z-[70] focus:bg-paper focus:p-2">Skip to content</a>
      <aside className={`sticky top-0 z-50 hidden h-dvh w-[60px] shrink-0 flex-col bg-rail md:flex ${small ? "" : "min-[1100px]:w-[220px]"}`}>
        <Go href="/overview/" aria-label="GeoPulse, open the overview" className={`flex h-12 shrink-0 items-center justify-center gap-2.5 no-underline ${small ? "" : "min-[1100px]:justify-start min-[1100px]:px-4"}`}>
          <svg width="24" height="24" viewBox="0 0 24 24" aria-hidden fill="none" stroke="#5cbad2" strokeWidth="1.7"><rect x="2" y="2" width="20" height="20" rx="4" /><path d="M2 15 8 10l5 3 9-7" /><circle cx="13" cy="13" r="1.8" fill="#5cbad2" stroke="none" /></svg>
          <span className={`text-[15.5px] font-semibold text-white ${words}`}>GeoPulse</span>
        </Go>
        {small ? <ProjectSwitch small data={projects} /> : <><div className="min-[1100px]:hidden"><ProjectSwitch small data={projects} /></div><div className="max-[1099px]:hidden"><ProjectSwitch data={projects} /></div></>}
        <nav className="main-nav min-h-0 flex-1 overflow-y-auto px-2 pb-3" aria-label="Main">
          {items.map((g) => <div key={g.group} className="nav-group pt-2.5"><div className={`nav-group-name px-2.5 pb-1 text-[11.5px] text-rail-text/70 ${small ? "hidden" : "max-[1099px]:hidden"}`}>{g.group}</div><div className="space-y-px">{g.items.map(entry)}</div></div>)}
        </nav>
      </aside>
      <div className="flex min-w-0 flex-1 flex-col">
        <Topbar path={pathname} activity={activity} down={down} reload={reload} onRail={() => setRail(rail === "small" ? "open" : "small")} project={<ProjectSwitch bar data={projects} />} />
        <div className="flex min-w-0 flex-1">
          {advanced && <aside className="hidden w-[208px] shrink-0 border-r border-line bg-paper lg:block"><div className="sticky top-12 max-h-[calc(100dvh-48px)] overflow-y-auto px-2 py-4">
            <button className="mb-3 px-2.5 text-[13px] text-accent" onClick={() => router.push(current ? `/investigation/?id=${current}` : "/overview/")}>‹ Leave the advanced tools</button>
            <nav aria-label="Advanced tools">{ADVANCED_NAV.map((g) => <div key={g.group} className="mb-3"><div className="kicker px-2.5 pb-1">{g.group}</div><div className="space-y-0.5">{g.items.map((i) => <SideLink key={i.href} item={i} active={pathname.startsWith(i.href) && !(i.href === "/advanced/" && pathname !== "/advanced/")} />)}</div></div>)}</nav>
          </div></aside>}
          <main id="main" className={map ? "min-w-0 flex-1" : "mx-auto min-w-0 max-w-[1440px] flex-1 px-4 pb-20 pt-5 md:pb-8 lg:px-7"}>{children}</main>
        </div>
      </div>
      <nav aria-label="Main, short" className="fixed inset-x-0 bottom-0 z-40 flex h-[52px] border-t border-line bg-paper md:hidden">
        {NAV.flatMap((g) => g.items).filter((i) => i.phone).map((i) => { const on = i.href === "/more/" ? phoneMore : inMenu(i, pathname); return <Go key={i.href} href={i.href} aria-current={on ? "page" : undefined} className={`flex min-w-0 flex-1 flex-col items-center justify-center gap-0.5 text-[11px] no-underline ${on ? "font-semibold text-accent-strong" : "text-ink-2"}`}><svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinejoin="round" strokeLinecap="round" aria-hidden>{i.icon}</svg>{i.label}</Go>; })}
      </nav>
    </div>
  );
}

function SideLink({ item, active }: { item: NavItem; active: boolean }) {
  return <Go href={item.href} aria-current={active ? "page" : undefined} className={`block rounded-[4px] px-2.5 py-[5px] text-[13.5px] no-underline ${active ? "bg-accent-wash font-semibold text-accent-strong" : "text-ink-2 hover:bg-wash hover:text-ink"}`}>{item.label}</Go>;
}
