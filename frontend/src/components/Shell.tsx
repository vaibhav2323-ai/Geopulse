"use client";
import Link from "@/components/Link";
import { usePathname, useRouter } from "next/navigation";
import { Fragment, ReactNode, useEffect, useRef, useState } from "react";
import { api, apiBase } from "@/lib/api";
import { AuthGate, useAuth } from "@/lib/auth";
import { useApi } from "@/lib/hooks";
import { setMode, useCurrentInvestigation } from "@/lib/mode";
import { openProject, ProjectList } from "@/lib/projects";

type NavItem = { href: string; label: string };

type MainItem = NavItem & { icon: ReactNode; also?: string[]; phone?: boolean; /** The heading above this entry when the menu is wide. */ group?: string };
const MAIN_NAV: MainItem[] = [
  { href: "/overview/", group: "Explore", label: "Overview", phone: true, icon: <><rect x="3.5" y="3.5" width="7" height="9" rx="1" /><rect x="13.5" y="3.5" width="7" height="5" rx="1" /><rect x="13.5" y="11.5" width="7" height="9" rx="1" /><rect x="3.5" y="15.5" width="7" height="5" rx="1" /></> },
  { href: "/", label: "Map", phone: true, icon: <path d="M3 6.5 9 4l6 2.5L21 4v13.5L15 20l-6-2.5L3 20Z M9 4v13.5 M15 6.5V20" /> },
  { href: "/events/", label: "Changes", phone: true, also: ["/event/"], icon: <><path d="M9 6h11M9 12h11M9 18h11" /><circle cx="4.5" cy="6" r="1.2" /><circle cx="4.5" cy="12" r="1.2" /><circle cx="4.5" cy="18" r="1.2" /></> },
  { href: "/compare/", label: "Compare", icon: <><rect x="3.5" y="4.5" width="17" height="15" rx="1.5" /><path d="M12 2.5v19 M6.5 12h2.5 M15 12h2.5" /></> },
  { href: "/investigations/", group: "Analyse", label: "Analyses", phone: true, also: ["/investigation/", "/new/", "/large-areas/", "/regions/"], icon: <><path d="M12 3 21 8l-9 5-9-5Z" /><path d="M3 12.5 12 17.5l9-5" /><path d="M3 17 12 22l9-5" /></> },
  { href: "/predictions/", label: "Forecasts", icon: <path d="M3 19 9 12l4 3.5L21 6 M15.5 6H21v5.5" /> },
  { href: "/monitoring/", label: "Monitoring", phone: true, icon: <><circle cx="12" cy="12" r="8.5" /><path d="M12 7v5l3.5 2" /></> },
  { href: "/ask/", group: "Understand", label: "Ask", icon: <path d="M4 4.5h16v11.5H11L6.5 20v-4H4Z M8 9h8 M8 12h5" /> },
  { href: "/agent/", label: "Investigate", icon: <><circle cx="10.5" cy="10.5" r="6.5" /><path d="M15.5 15.5 21 21" /></> },
  { href: "/reports/", label: "Reports", icon: <path d="M6 3h8.5L19 7.5V21H6Z M14 3v5h5 M9 13h7 M9 17h5" /> },
  { href: "/more/", label: "More", phone: true, also: ["/help/", "/system/", "/settings/", "/account/", "/projects/", "/admin/", "/advanced/"], icon: <><circle cx="5" cy="12" r="1.6" fill="currentColor" /><circle cx="12" cy="12" r="1.6" fill="currentColor" /><circle cx="19" cy="12" r="1.6" fill="currentColor" /></> },
];

export const ADVANCED_NAV: { group: string; items: NavItem[] }[] = [
  { group: "Workspace", items: [
    { href: "/advanced/", label: "Overview" },
    { href: "/advanced/new/", label: "Set up an analysis" },
    { href: "/advanced/observations/", label: "Observation explorer" },
  ] },
  { group: "Analysis", items: [
    { href: "/advanced/compare/", label: "Compare dates" },
    { href: "/advanced/history/", label: "Change history" },
    { href: "/advanced/areas/", label: "Area-wise statistics" },
    { href: "/advanced/inspect/", label: "Pixel inspector" },
    { href: "/advanced/pairs/", label: "Image pairs & quality" },
  ] },
  { group: "Events & context", items: [
    { href: "/advanced/events/", label: "Event management" },
    { href: "/advanced/context/", label: "Land cover & OSM" },
    { href: "/advanced/copernicus/", label: "Copernicus & radar" },
    { href: "/advanced/rois/", label: "Saved areas & watchlist" },
  ] },
  { group: "System", items: [
    { href: "/advanced/exports/", label: "All exports" },
    { href: "/advanced/tools/", label: "Image-pair tool" },
    { href: "/advanced/diagnostics/", label: "Diagnostics" },
    { href: "/system/", label: "System health" },
  ] },
];

function NavLink({ item, active }: { item: NavItem; active: boolean }) {
  return (
    <Link
      href={item.href}
      aria-current={active ? "page" : undefined}
      className={`block rounded-[6px] px-2.5 py-[5px] text-[14.5px] no-underline ${active ? "bg-accent-wash font-semibold text-accent-strong" : "text-ink-2 hover:bg-wash hover:text-ink"}`}
    >
      {item.label}
    </Link>
  );
}

function BackendStatus() {
  const [state, setState] = useState<"checking" | "ok" | "down">("checking");
  const [version, setVersion] = useState<string>("");
  useEffect(() => {
    let alive = true;
    const check = () =>
      api<{ version: string }>("/api/health")
        .then((h) => alive && (setState("ok"), setVersion(h.version)))
        .catch(() => alive && setState("down"));
    check();
    const t = setInterval(check, 30000);
    return () => {
      alive = false;
      clearInterval(t);
    };
  }, []);
  return (
    <Link href="/settings/" className="flex items-center gap-1 text-ink-2 no-underline hover:text-ink" title={state === "ok" ? `Version ${version}, ${apiBase() || "same address"}` : "Settings"}>
      <span aria-hidden className={`inline-block h-2 w-2 rounded-full ${state === "ok" ? "bg-ok" : state === "down" ? "bg-bad" : "bg-line-strong"}`} />
      {state === "ok" ? "Connected" : state === "down" ? "No server" : "…"}
    </Link>
  );
}

function useUnread() {
  const [unread, setUnread] = useState(0);
  useEffect(() => {
    let alive = true;
    const load = () => api<{ unread: number }>("/api/notifications?limit=1").then((n) => alive && setUnread(n.unread)).catch(() => undefined);
    load();
    const t = setInterval(load, 30000);
    window.addEventListener("geopulse:notifications", load);
    return () => {
      alive = false;
      clearInterval(t);
      window.removeEventListener("geopulse:notifications", load);
    };
  }, []);
  return unread;
}

/** Which project is open, and the others one can switch to. */
function ProjectSwitch({ wide, data }: { wide: boolean; data: ProjectList | null }) {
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
    <div ref={box} className="relative mx-1.5 mb-2">
      <button aria-haspopup="menu" aria-expanded={open} aria-label={`Project: ${name}. Switch project`} title={name} onClick={() => setOpen(!open)} className={`flex w-full items-center gap-2 rounded-[8px] border border-line bg-wash px-2 py-1.5 text-left hover:border-line-strong ${wide ? "" : "justify-center"}`}>
        <span aria-hidden className="flex h-6 w-6 shrink-0 items-center justify-center rounded-[6px] bg-accent text-[13px] font-semibold text-white">{name.slice(0, 1).toUpperCase()}</span>
        {wide && <><span className="min-w-0 flex-1"><span className="block truncate text-[14px] font-semibold text-ink">{name}</span><span className="block text-[12.5px] text-muted">{now ? (now.private ? "Private project" : "Shared with this server") : ""}</span></span><span aria-hidden className="text-[12px] text-muted">▾</span></>}
      </button>
      {open && <div role="menu" className="absolute left-0 top-full z-50 mt-1 w-64 rounded-[10px] border border-line-strong bg-white p-1 shadow-open">
        <ul className="max-h-72 overflow-auto">{data?.items.map((p) => <li key={p.project_id}><button role="menuitemradio" aria-checked={p.project_id === data.active} onClick={() => (p.project_id === data.active ? setOpen(false) : openProject(p.project_id).catch(() => setFailed(true)))} className={`flex w-full items-center justify-between gap-2 rounded-[6px] px-2 py-1.5 text-left text-[14px] hover:bg-wash ${p.project_id === data.active ? "font-semibold" : ""}`}><span className="truncate">{p.name}</span><span className="caption shrink-0 font-normal">{p.private ? p.role : "shared"}</span></button></li>)}</ul>
        {failed && <p role="alert" className="px-2 py-1 text-[13px] text-bad">This project could not be opened. Load the page again.</p>}
        <Link href="/projects/" role="menuitem" onClick={() => setOpen(false)} className="mt-1 block border-t border-line px-2 py-2 text-[14px] no-underline">Manage projects</Link>
      </div>}
    </div>
  );
}

export default function Shell({ children }: { children: ReactNode }) {
  return <AuthGate><Frame>{children}</Frame></AuthGate>;
}

function Frame({ children }: { children: ReactNode }) {
  const pathname = usePathname() || "/";
  const { state, signOut } = useAuth();
  const unread = useUnread();
  const { data: projects, reload: reloadProjects } = useApi<ProjectList>("/api/projects");
  useEffect(() => { window.addEventListener("geopulse:projects", reloadProjects); return () => window.removeEventListener("geopulse:projects", reloadProjects); }, [reloadProjects]);
  const router = useRouter();
  const current = useCurrentInvestigation();
  const here = (i: MainItem) => (i.href === "/" ? pathname === "/" : [i.href, ...(i.also || [])].some((h) => pathname.startsWith(h)));
  const advanced = pathname.startsWith("/advanced");
  const map = pathname === "/";
  const [narrow, setNarrow] = useState(false);
  useEffect(() => { queueMicrotask(() => setNarrow(localStorage.getItem("gp-menu") === "narrow")); }, []);
  const roomy = !map && !advanced, wide = roomy && !narrow;       // the map and the advanced tools need the width themselves
  const phoneOnly = MAIN_NAV.some((i) => !i.phone && here(i));      // on a phone these pages are reached through "More"
  useEffect(() => setMode(advanced ? "advanced" : "guided"), [advanced]);
  const isActive = (href: string) => pathname.startsWith(href) && !(href === "/advanced/" && pathname !== "/advanced/");

  return (
    <div className="flex min-h-dvh flex-col-reverse md:flex-row">
      <a href="#main" className="sr-only focus:not-sr-only focus:absolute focus:left-2 focus:top-2 focus:z-50 focus:bg-white focus:p-2">Skip to content</a>
      <aside className={`sticky bottom-0 z-40 shrink-0 border-t border-line bg-white md:top-0 md:h-dvh md:w-[84px] md:border-r md:border-t-0 ${wide ? "xl:w-[228px]" : ""}`}>
        <div className="flex h-full flex-row md:flex-col">
          <Link href="/overview/" aria-label="GeoPulse, open the overview" className={`hidden items-center gap-2.5 pb-3 pt-3.5 no-underline md:flex md:justify-center ${wide ? "xl:justify-start xl:px-4" : ""}`}>
            <svg width="26" height="26" viewBox="0 0 24 24" aria-hidden><rect x="2" y="2" width="20" height="20" rx="3" fill="none" stroke="#0e6178" strokeWidth="1.6" /><path d="M2 15 L8 10 L13 13 L22 6" fill="none" stroke="#0e6178" strokeWidth="1.6" /><circle cx="13" cy="13" r="2" fill="#0e6178" /></svg>
            <span className={`hidden text-[17px] font-semibold text-ink ${wide ? "xl:inline" : ""}`}>GeoPulse</span>
          </Link>
          <div className={`hidden ${wide ? "md:block xl:hidden" : "md:block"}`}><ProjectSwitch wide={false} data={projects} /></div>
          {wide && <div className="hidden xl:block"><ProjectSwitch wide data={projects} /></div>}
          <nav className={`main-nav flex min-h-0 w-full flex-1 flex-row justify-around md:flex-col md:justify-start md:gap-0.5 md:overflow-y-auto md:px-1.5 ${wide ? "wide" : ""}`} aria-label="Main">
            {MAIN_NAV.map((i) => { const on = here(i) || (i.href === "/more/" && phoneOnly); return (<Fragment key={i.href}>
              {i.group && wide && <span className="nav-group kicker hidden px-2.5" aria-hidden>{i.group}</span>}
              <Link href={i.href} title={i.label} aria-current={here(i) ? "page" : undefined} className={`relative min-w-0 flex-col items-center gap-0.5 rounded-[8px] px-1 py-1.5 text-[12.5px] no-underline ${i.phone ? "flex" : "hidden md:flex"} ${wide ? "xl:flex-row xl:gap-2.5 xl:px-2.5 xl:py-[7px] xl:text-[14.5px]" : ""} ${here(i) ? "font-semibold text-accent-strong md:bg-accent-wash" : on ? "text-ink-2 max-md:font-semibold max-md:text-accent-strong" : "text-ink-2 hover:bg-wash hover:text-ink"}`}>
                <svg className="shrink-0" width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinejoin="round" strokeLinecap="round" aria-hidden>{i.icon}</svg>
                <span className="nav-label">{i.label}</span>
                {i.href === "/monitoring/" && unread > 0 && <span className={`num absolute right-2 top-0.5 rounded-full bg-accent px-1.5 text-[12px] font-semibold leading-4 text-white ${wide ? "xl:top-2.5" : ""}`} aria-label={`${unread} unread alerts`}>{unread}</span>}
              </Link></Fragment>); })}
          </nav>
          <div className={`hidden flex-col items-center gap-1 border-t border-line px-1 py-2 text-[12.5px] md:flex ${wide ? "xl:items-start xl:px-4 xl:text-[13.5px]" : ""}`}>
            {roomy && <button className="hidden items-center gap-1.5 text-ink-2 hover:text-ink xl:inline-flex" aria-expanded={wide} title={wide ? "Make the menu narrow" : "Make the menu wide"} onClick={() => { localStorage.setItem("gp-menu", wide ? "narrow" : "wide"); setNarrow(wide); }}><svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden>{wide ? <path d="M14 6l-6 6 6 6 M19 5v14" /> : <path d="M10 6l6 6-6 6 M5 5v14" />}</svg>{wide ? "Narrow menu" : "Wide"}</button>}
            <BackendStatus />
            {state?.auth_enabled && state.user && <><Link href="/account/" title={`${state.user.username}, ${state.user.role}`} className="max-w-full truncate text-ink-2 no-underline hover:text-ink">{state.user.username}</Link><button className="text-accent" onClick={signOut}>Sign out</button></>}
          </div>
        </div>
      </aside>
      {advanced && (
        <aside className="hidden w-[208px] shrink-0 border-r border-line bg-white lg:block">
          <div className="sticky top-0 h-dvh overflow-y-auto px-2 py-4">
            <button className="mb-3 px-2.5 text-[14px] text-accent" onClick={() => router.push(current ? `/investigation/?id=${current}` : "/overview/")}>‹ Leave the advanced tools</button>
            <nav aria-label="Advanced tools">{ADVANCED_NAV.map((g) => <div key={g.group} className="mb-3"><div className="kicker px-2.5 pb-1">{g.group}</div><div className="space-y-0.5">{g.items.map((i) => <NavLink key={i.href} item={i} active={isActive(i.href)} />)}</div></div>)}</nav>
          </div>
        </aside>
      )}
      <div className="min-w-0 flex-1">
        <main id="main" className={map ? "" : "mx-auto max-w-[1480px] px-5 py-5 max-md:min-h-[calc(100dvh-52px)] lg:px-8"}>{children}</main>
      </div>
    </div>
  );
}
