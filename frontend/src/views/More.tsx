"use client";
import Link from "next/link";
import { ADVANCED_NAV } from "@/components/Shell";
import { PageHeader } from "@/components/ui";
import { useAuth } from "@/lib/auth";

const GROUPS: { title: string; items: [string, string, string][] }[] = [
  { title: "Work", items: [
    ["/new/", "Detailed analysis", "Choose images, index, threshold and detectors yourself"],
    ["/large-areas/", "Large areas", "Split a district, state or country into tiles"],
    ["/events/", "All changes as a table", "Filter by status, review and signal, and export"],
    ["/regions/", "Compare regions", "Two or more analysed areas side by side"],
    ["/ask/", "Ask a question", "Answers from stored changes and documents, with sources"],
    ["/agent/", "Investigation agent", "Investigates one change or area step by step"],
  ] },
  { title: "System", items: [
    ["/help/", "Help and glossary", "How it works and what the words mean"],
    ["/system/", "System health", "Workers, queue, storage and the AI model"],
    ["/settings/", "Settings", "Server address and interface"],
    ["/account/", "Account", "Password, and users for administrators"],
  ] },
];

export default function More() {
  const { signOut, state } = useAuth();
  return (
    <div>
      <PageHeader title="All tools" />
      <div className="grid gap-x-10 gap-y-7 lg:grid-cols-2">
        {GROUPS.map((g) => <section key={g.title}><h2 className="kicker mb-1.5">{g.title}</h2><ul className="border-t border-line">{g.items.map(([href, label, text]) => <li key={href} className="border-b border-line"><Link href={href} className="block py-2.5 no-underline hover:bg-white"><span className="text-[14px] font-semibold text-ink">{label}</span><span className="block text-[13px] text-ink-2">{text}</span></Link></li>)}</ul></section>)}
        <section className="lg:col-span-2"><h2 className="kicker mb-1.5">Advanced tools</h2><div className="grid gap-x-8 gap-y-3 border-t border-line pt-3 sm:grid-cols-2 lg:grid-cols-4">{ADVANCED_NAV.map((g) => <div key={g.group}><h3 className="text-[13px] font-semibold">{g.group}</h3><ul className="mt-1 space-y-1 text-[13.5px]">{g.items.map((i) => <li key={i.href}><Link href={i.href} className="no-underline hover:underline">{i.label}</Link></li>)}</ul></div>)}</div></section>
      </div>
      {state?.auth_enabled && <button className="mt-6 text-[14px] text-accent md:hidden" onClick={signOut}>Sign out</button>}
    </div>
  );
}
