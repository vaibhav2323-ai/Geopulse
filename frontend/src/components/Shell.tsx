"use client";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { ReactNode, useEffect, useState } from "react";
import { api, apiBase } from "@/lib/api";
import { AuthGate, useAuth } from "@/lib/auth";
import { setMode, useCurrentInvestigation } from "@/lib/mode";

type NavItem = { href: string; label: string };

type MainItem = NavItem & { icon: ReactNode; also?: string[] };
const MAIN_NAV: MainItem[] = [
  { href: "/", label: "Map", icon: <path d="M3 6.5 9 4l6 2.5L21 4v13.5L15 20l-6-2.5L3 20Z M9 4v13.5 M15 6.5V20" /> },
  { href: "/investigations/", label: "Analyses", also: ["/investigation/", "/new/", "/large-areas/"], icon: <><path d="M4 5h16M4 12h16M4 19h10" /></> },
  { href: "/predictions/", label: "Predictions", icon: <path d="M3 19 9 12l4 3.5L21 6 M15.5 6H21v5.5" /> },
  { href: "/monitoring/", label: "Monitoring", icon: <><circle cx="12" cy="12" r="8.5" /><path d="M12 7v5l3.5 2" /></> },
  { href: "/reports/", label: "Reports", also: ["/agent/"], icon: <path d="M6 3h8.5L19 7.5V21H6Z M14 3v5h5 M9 13h7 M9 17h5" /> },
  { href: "/more/", label: "More", also: ["/events/", "/event/", "/ask/", "/regions/", "/help/", "/system/", "/settings/", "/account/", "/advanced/"], icon: <><circle cx="5" cy="12" r="1.6" fill="currentColor" /><circle cx="12" cy="12" r="1.6" fill="currentColor" /><circle cx="19" cy="12" r="1.6" fill="currentColor" /></> },
];

export const ADVANCED_NAV: { group: string; items: NavItem[] }[] = [
  { group: "Workspace", items: [
    { href: "/advanced/", label: "Overview" },
    { href: "/advanced/new/", label: "Configure investigation" },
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
      className={`block rounded-[4px] px-2.5 py-[5px] text-[13.5px] no-underline ${active ? "bg-accent-wash font-semibold text-accent-strong" : "text-ink-2 hover:bg-wash hover:text-ink"}`}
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

export default function Shell({ children }: { children: ReactNode }) {
  return <AuthGate><Frame>{children}</Frame></AuthGate>;
}

function Frame({ children }: { children: ReactNode }) {
  const pathname = usePathname() || "/";
  const { state, signOut } = useAuth();
  const unread = useUnread();
  const router = useRouter();
  const current = useCurrentInvestigation();
  const here = (i: MainItem) => (i.href === "/" ? pathname === "/" : [i.href, ...(i.also || [])].some((h) => pathname.startsWith(h)));
  const advanced = pathname.startsWith("/advanced");
  const map = pathname === "/";
  useEffect(() => setMode(advanced ? "advanced" : "guided"), [advanced]);
  const isActive = (href: string) => pathname.startsWith(href) && !(href === "/advanced/" && pathname !== "/advanced/");

  return (
    <div className="flex min-h-dvh flex-col-reverse md:flex-row">
      <a href="#main" className="sr-only focus:not-sr-only focus:absolute focus:left-2 focus:top-2 focus:z-50 focus:bg-white focus:p-2">Skip to content</a>
      <aside className="sticky bottom-0 z-40 shrink-0 border-t border-line bg-white md:top-0 md:h-dvh md:w-[84px] md:border-r md:border-t-0">
        <div className="flex h-full flex-row md:flex-col">
          <Link href="/" aria-label="GeoPulse, open the map" className="hidden flex-col items-center gap-0.5 pb-3 pt-3.5 no-underline md:flex">
            <svg width="26" height="26" viewBox="0 0 24 24" aria-hidden><rect x="2" y="2" width="20" height="20" rx="3" fill="none" stroke="#0e6178" strokeWidth="1.6" /><path d="M2 15 L8 10 L13 13 L22 6" fill="none" stroke="#0e6178" strokeWidth="1.6" /><circle cx="13" cy="13" r="2" fill="#0e6178" /></svg>
            <span className="text-[12px] font-semibold text-ink">GeoPulse</span>
          </Link>
          <nav className="flex w-full flex-1 flex-row justify-around md:flex-col md:justify-start md:gap-0.5 md:px-1.5" aria-label="Main">
            {MAIN_NAV.map((i) => { const on = here(i); return (
              <Link key={i.href} href={i.href} aria-current={on ? "page" : undefined} className={`relative flex min-w-0 flex-col items-center gap-0.5 rounded-[5px] px-1 py-1.5 text-[11px] no-underline ${on ? "font-semibold text-accent-strong md:bg-accent-wash" : "text-ink-2 hover:bg-wash hover:text-ink"}`}>
                <svg width="21" height="21" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinejoin="round" strokeLinecap="round" aria-hidden>{i.icon}</svg>
                {i.label}
                {i.href === "/monitoring/" && unread > 0 && <span className="num absolute right-2 top-0.5 rounded-full bg-accent px-1.5 text-[10px] font-semibold leading-4 text-white" aria-label={`${unread} unread alerts`}>{unread}</span>}
              </Link>); })}
          </nav>
          <div className="hidden flex-col items-center gap-1 border-t border-line px-1 py-2 text-[11px] md:flex">
            <BackendStatus />
            {state?.auth_enabled && state.user && <><Link href="/account/" title={`${state.user.username}, ${state.user.role}`} className="max-w-[76px] truncate text-ink-2 no-underline hover:text-ink">{state.user.username}</Link><button className="text-accent" onClick={signOut}>Sign out</button></>}
          </div>
        </div>
      </aside>
      {advanced && (
        <aside className="hidden w-[208px] shrink-0 border-r border-line bg-white lg:block">
          <div className="sticky top-0 h-dvh overflow-y-auto px-2 py-4">
            <button className="mb-3 px-2.5 text-[13px] text-accent" onClick={() => router.push(current ? `/investigation/?id=${current}` : "/")}>‹ Leave the advanced tools</button>
            <nav aria-label="Advanced tools">{ADVANCED_NAV.map((g) => <div key={g.group} className="mb-3"><div className="kicker px-2.5 pb-1">{g.group}</div><div className="space-y-0.5">{g.items.map((i) => <NavLink key={i.href} item={i} active={isActive(i.href)} />)}</div></div>)}</nav>
          </div>
        </aside>
      )}
      <div className="min-w-0 flex-1">
        <main id="main" className={map ? "" : "mx-auto max-w-[1360px] px-5 py-5 max-md:min-h-[calc(100dvh-52px)] lg:px-8"}>{children}</main>
      </div>
    </div>
  );
}
