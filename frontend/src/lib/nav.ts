// Every page of the app: its place in the menu, its icon and its way back. The menu, the path in the top bar, the search and "All tools" read this list.
import { LayoutDashboard, Map as MapIcon, ListChecks, Columns2, Layers, TrendingUp, Radar, MessageSquareText, ScanSearch, FileText, FolderKanban, ShieldCheck, LayoutGrid, type LucideIcon } from "lucide-react";

export type NavItem = { href: string; label: string };
export type Page = NavItem & { icon?: LucideIcon; hint: string; phone?: boolean; also?: string[]; admin?: boolean };

export const NAV: { group: string; items: Page[] }[] = [
  { group: "Explore", items: [
    { href: "/overview/", label: "Overview", hint: "What is happening, where, and what needs a look", phone: true, icon: LayoutDashboard },
    { href: "/", label: "Map", hint: "All changes on the map, search any place, scan an area", phone: true, icon: MapIcon },
    { href: "/events/", label: "Changes", hint: "Search, sort, filter and download every change", phone: true, also: ["/event/"], icon: ListChecks },
    { href: "/compare/", label: "Compare", hint: "Two dates of one place next to each other", icon: Columns2 },
  ] },
  { group: "Analyse", items: [
    { href: "/investigations/", label: "Analyses", hint: "Scans of areas, running and finished", phone: true, also: ["/investigation/", "/new/", "/large-areas/", "/regions/"], icon: Layers },
    { href: "/predictions/", label: "Forecasts", hint: "How much may be built in the coming years", icon: TrendingUp },
    { href: "/monitoring/", label: "Monitoring", hint: "Areas that are checked regularly, and alerts", icon: Radar },
  ] },
  { group: "Understand", items: [
    { href: "/ask/", label: "Ask", hint: "Questions in plain words, answers with sources", icon: MessageSquareText },
    { href: "/agent/", label: "Investigate", hint: "Collect the evidence about one place step by step", icon: ScanSearch },
    { href: "/reports/", label: "Reports", hint: "Reports to read, share and print", icon: FileText },
  ] },
  { group: "Manage", items: [
    { href: "/projects/", label: "Projects", hint: "Private projects and who may see them", icon: FolderKanban },
    { href: "/admin/", label: "Administration", hint: "People, invitations, security log and errors", admin: true, icon: ShieldCheck },
    { href: "/more/", label: "All tools", hint: "Every page, also the advanced tools", phone: true, also: ["/help/", "/system/", "/settings/", "/account/", "/advanced/"], icon: LayoutGrid },
  ] },
];
/** Pages that are reached from others. `up` is the page they belong to. */
export const MORE: (Page & { up: string })[] = [
  { href: "/event/", label: "", hint: "", up: "/events/" },
  { href: "/investigation/", label: "", hint: "", up: "/investigations/" },
  { href: "/new/", label: "New analysis", hint: "Choose images, method and limits yourself", up: "/investigations/" },
  { href: "/large-areas/", label: "Large areas", hint: "Split a district or state into parts and scan them all", up: "/investigations/" },
  { href: "/regions/", label: "Compare regions", hint: "Two or more scanned areas side by side", up: "/investigations/" },
  { href: "/account/", label: "Account", hint: "Password and signed-in devices", up: "/more/" },
  { href: "/settings/", label: "Settings", hint: "Appearance, speed mode and server address", up: "/more/" },
  { href: "/system/", label: "System health", hint: "Workers, queue, storage and the AI model", up: "/more/" },
  { href: "/help/", label: "Help", hint: "How it works and what the words mean", up: "/more/" },
];
export const ADVANCED_NAV: { group: string; items: NavItem[] }[] = [
  { group: "Workspace", items: [{ href: "/advanced/", label: "Overview" }, { href: "/advanced/new/", label: "Set up an analysis" }, { href: "/advanced/observations/", label: "Observation explorer" }] },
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
  return [...(main ? [main] : []), ...(sub?.label && sub.href !== main?.href ? [sub] : [])];
}
