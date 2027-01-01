// Every page of the app: its place in the menu, its icon and its way back. The menu, the path in the top bar, the search and "All tools" read this list.
import type { ReactNode } from "react";

export type NavItem = { href: string; label: string };
export type Page = NavItem & { icon?: ReactNode; hint: string; phone?: boolean; also?: string[]; admin?: boolean };
const p = (d: string) => <path d={d} />;

export const NAV: { group: string; items: Page[] }[] = [
  { group: "Explore", items: [
    { href: "/overview/", label: "Overview", hint: "What is happening, where, and what needs a look", phone: true, icon: p("M4 13h6V4H4Zm0 7h6v-4H4Zm10 0h6v-9h-6Zm0-16v4h6V4Z") },
    { href: "/", label: "Map", hint: "All changes on the map, search any place, scan an area", phone: true, icon: p("M3 6.5 9 4l6 2.5L21 4v13.5L15 20l-6-2.5L3 20Z M9 4v13.5 M15 6.5V20") },
    { href: "/events/", label: "Changes", hint: "Search, sort, filter and download every change", phone: true, also: ["/event/"], icon: p("M8.5 6H20M8.5 12H20M8.5 18H20M4 6h.01M4 12h.01M4 18h.01") },
    { href: "/compare/", label: "Compare", hint: "Two dates of one place next to each other", icon: p("M12 3v18M4 6h5v12H4Zm11 0h5v12h-5Z") },
  ] },
  { group: "Analyse", items: [
    { href: "/investigations/", label: "Analyses", hint: "Scans of areas, running and finished", phone: true, also: ["/investigation/", "/new/", "/large-areas/", "/regions/"], icon: p("M12 3 21 8l-9 5-9-5Z M3 12.5 12 17.5l9-5 M3 17l9 5 9-5") },
    { href: "/predictions/", label: "Forecasts", hint: "How much may be built in the coming years", icon: p("M3 19 9 12l4 3.5L21 6 M15.5 6H21v5.5") },
    { href: "/monitoring/", label: "Monitoring", hint: "Areas that are checked regularly, and alerts", icon: p("M12 7v5l3.5 2 M12 3.5a8.5 8.5 0 1 0 0 17 8.5 8.5 0 0 0 0-17Z") },
  ] },
  { group: "Understand", items: [
    { href: "/ask/", label: "Ask", hint: "Questions in plain words, answers with sources", icon: p("M4 4.5h16v11.5H11L6.5 20v-4H4Z M8 9h8 M8 12h5") },
    { href: "/agent/", label: "Investigate", hint: "Collect the evidence about one place step by step", icon: p("M10.5 4a6.5 6.5 0 1 0 0 13 6.5 6.5 0 0 0 0-13Z M15.5 15.5 21 21") },
    { href: "/reports/", label: "Reports", hint: "Reports to read, share and print", icon: p("M6 3h8.5L19 7.5V21H6Z M14 3v5h5 M9 13h7 M9 17h5") },
  ] },
  { group: "Manage", items: [
    { href: "/projects/", label: "Projects", hint: "Private projects and who may see them", icon: p("M3.5 6h6l2 2.5h9V19h-17Z") },
    { href: "/admin/", label: "Administration", hint: "People, invitations, security log and errors", admin: true, icon: p("M12 3.5 19 6v5.5c0 4.5-3 7.5-7 9-4-1.5-7-4.5-7-9V6Z M9 12l2.2 2.2L15.2 10") },
    { href: "/more/", label: "All tools", hint: "Every page, also the advanced tools", phone: true, also: ["/help/", "/system/", "/settings/", "/account/", "/advanced/"], icon: p("M5 5h4v4H5ZM15 5h4v4h-4ZM5 15h4v4H5Zm10 0h4v4h-4Z") },
  ] },
];
/** Pages that are reached from others. `up` is the page they belong to. */
export const MORE: (Page & { up: string })[] = [
  { href: "/event/", label: "Change", hint: "", up: "/events/" },
  { href: "/investigation/", label: "Result", hint: "", up: "/investigations/" },
  { href: "/new/", label: "New analysis", hint: "Choose images, method and limits yourself", up: "/investigations/" },
  { href: "/large-areas/", label: "Large areas", hint: "Split a district or state into parts and scan them all", up: "/investigations/" },
  { href: "/regions/", label: "Compare regions", hint: "Two or more scanned areas side by side", up: "/investigations/" },
  { href: "/account/", label: "Account", hint: "Password and signed-in devices", up: "/more/" },
  { href: "/settings/", label: "Settings", hint: "Appearance, speed mode and server address", up: "/more/" },
  { href: "/system/", label: "System health", hint: "Workers, queue, storage and the AI model", up: "/more/" },
  { href: "/help/", label: "Help", hint: "How it works and what the words mean", up: "/more/" },
];
export const ADVANCED_NAV: { group: string; items: NavItem[] }[] = [
  { group: "Workspace", items: [{ href: "/advanced/", label: "Overview" }, { href: "/advanced/new/", label: "Configure investigation" }, { href: "/advanced/observations/", label: "Observation explorer" }] },
  { group: "Analysis", items: [{ href: "/advanced/compare/", label: "Compare dates" }, { href: "/advanced/history/", label: "Change history" }, { href: "/advanced/areas/", label: "Area-wise statistics" }, { href: "/advanced/inspect/", label: "Pixel inspector" }, { href: "/advanced/pairs/", label: "Image pairs & quality" }] },
  { group: "Events & context", items: [{ href: "/advanced/events/", label: "Event management" }, { href: "/advanced/context/", label: "Land cover & OSM" }, { href: "/advanced/copernicus/", label: "Copernicus & radar" }, { href: "/advanced/rois/", label: "Saved areas & watchlist" }] },
  { group: "System", items: [{ href: "/advanced/exports/", label: "All exports" }, { href: "/advanced/tools/", label: "Image-pair tool" }, { href: "/advanced/diagnostics/", label: "Diagnostics" }, { href: "/system/", label: "System health" }] },
];

export const inMenu = (i: Page, path: string) => (i.href === "/" ? path === "/" : [i.href, ...(i.also || [])].some((h) => path.startsWith(h)));

/** The way from the top to this page, without the name of the thing that is open. */
export function trail(path: string): NavItem[] {
  const main = NAV.flatMap((g) => g.items).find((i) => inMenu(i, path));
  const sub = MORE.find((i) => path.startsWith(i.href));
  if (path.startsWith("/advanced/")) {
    const a = ADVANCED_NAV.flatMap((g) => g.items).find((i) => i.href === path || (i.href !== "/advanced/" && path.startsWith(i.href)));
    return [{ href: "/advanced/", label: "Advanced tools" }, ...(a && a.href !== "/advanced/" ? [a] : [])];
  }
  return [...(main ? [main] : []), ...(sub && sub.href !== main?.href ? [sub] : [])];
}
