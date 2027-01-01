"use client";
import Link from "@/components/Link";
import { ADVANCED_NAV, MORE, NAV } from "@/lib/nav";
import { PageHeader } from "@/components/ui";
import { useAuth } from "@/lib/auth";

export default function More() {
  const { signOut, state } = useAuth();
  const admin = state?.auth_enabled && state.user?.role === "admin";
  const groups = [...NAV.map((g) => ({ title: g.group, items: [...g.items, ...MORE.filter((m) => m.label && m.up !== "/more/" && g.items.some((i) => i.href === m.up))] })), { title: "This app", items: MORE.filter((m) => m.label && m.up === "/more/") }]
    .map((g) => ({ ...g, items: g.items.filter((i) => i.href !== "/more/" && (!i.admin || admin) && (i.href !== "/account/" || state?.auth_enabled)) }));
  return (
    <div>
      <PageHeader title="All tools" description="Every page of GeoPulse. The search at the top of the page finds them too." />
      <div className="grid gap-x-10 gap-y-7 md:grid-cols-2">
        {groups.map((g) => <section key={g.title}><h2 className="kicker mb-1.5">{g.title}</h2><ul className="border-t border-line">{g.items.map((i) => <li key={i.href} className="border-b border-line"><Link href={i.href} prefetch={false} className="block py-2.5 no-underline hover:bg-paper"><span className="text-[14px] font-semibold text-ink">{i.label}</span><span className="block text-[13px] text-ink-2">{i.hint}</span></Link></li>)}</ul></section>)}
        <section className="md:col-span-2"><h2 className="kicker mb-1.5">Advanced tools</h2><div className="grid gap-x-8 gap-y-3 border-t border-line pt-3 sm:grid-cols-2 lg:grid-cols-4">{ADVANCED_NAV.map((g) => <div key={g.group}><h3 className="text-[13px] font-semibold">{g.group}</h3><ul className="mt-1 space-y-1 text-[13.5px]">{g.items.map((i) => <li key={i.href}><Link href={i.href} prefetch={false} className="no-underline hover:underline">{i.label}</Link></li>)}</ul></div>)}</div></section>
      </div>
      {state?.auth_enabled && <button className="mt-6 text-[14px] text-accent md:hidden" onClick={signOut}>Sign out</button>}
    </div>
  );
}
