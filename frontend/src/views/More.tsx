"use client";
import Link from "@/components/Link";
import { ADVANCED_NAV } from "@/components/Shell";
import { PageHeader } from "@/components/ui";
import { useAuth } from "@/lib/auth";

const GROUPS: { title: string; items: [string, string, string][] }[] = [
  { title: "Work", items: [
    ["/new/", "Detailed analysis", "Choose images, index, threshold and detectors yourself"],
    ["/large-areas/", "Large areas", "Split a district, state or country into tiles"],
    ["/regions/", "Compare regions", "Two or more analysed areas side by side"],
    ["/predictions/", "Forecasts", "How much an area may be built up in the coming years"],
    ["/ask/", "Ask a question", "Counted answers, and answers with sources"],
    ["/agent/", "Investigate", "Collects evidence about one change or area step by step"],
    ["/reports/", "Reports", "Area reports, single results and downloads"],
  ] },
  { title: "Project and system", items: [
    ["/projects/", "Projects", "Private projects and who may see them"],
    ["/account/", "Account", "Password and signed-in devices"],
    ["/settings/", "Settings", "Server address and interface"],
    ["/system/", "System health", "Workers, queue, storage and the AI model"],
    ["/help/", "Help and glossary", "How it works and what the words mean"],
  ] },
];
const ADMIN: [string, string, string] = ["/admin/", "Administration", "People, invitations, projects, security log and errors"];

export default function More() {
  const { signOut, state } = useAuth();
  return (
    <div>
      <PageHeader title="All tools" />
      <div className="grid gap-x-10 gap-y-7 lg:grid-cols-2">
        {GROUPS.map((g) => <section key={g.title}><h2 className="kicker mb-1.5">{g.title}</h2><ul className="border-t border-line">{[...g.items, ...(g.title !== "Work" && state?.auth_enabled && state.user?.role === "admin" ? [ADMIN] : [])].map(([href, label, text]) => <li key={href} className="border-b border-line"><Link href={href} className="block py-2.5 no-underline hover:bg-white"><span className="text-[15px] font-semibold text-ink">{label}</span><span className="block text-[14px] text-ink-2">{text}</span></Link></li>)}</ul></section>)}
        <section className="lg:col-span-2"><h2 className="kicker mb-1.5">Advanced tools</h2><div className="grid gap-x-8 gap-y-3 border-t border-line pt-3 sm:grid-cols-2 lg:grid-cols-4">{ADVANCED_NAV.map((g) => <div key={g.group}><h3 className="text-[14px] font-semibold">{g.group}</h3><ul className="mt-1 space-y-1 text-[14.5px]">{g.items.map((i) => <li key={i.href}><Link href={i.href} className="no-underline hover:underline">{i.label}</Link></li>)}</ul></div>)}</div></section>
      </div>
      {state?.auth_enabled && <button className="mt-6 text-[15px] text-accent md:hidden" onClick={signOut}>Sign out</button>}
    </div>
  );
}
