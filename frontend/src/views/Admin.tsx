"use client";
import Link from "@/components/Link";
import { useState } from "react";
import { Button, ErrorPanel, Field, LinkButton, Loading, Note, PageHeader, Section, Segmented, Tabs } from "@/components/ui";
import { api, ApiError } from "@/lib/api";
import { useAuth, User } from "@/lib/auth";
import { fmt, fmtDate, fmtDateTime, humanize } from "@/lib/format";
import { useApi } from "@/lib/hooks";

const ROLES = [["viewer", "Standard user: looks at shared data"], ["analyst", "Analyst: also runs and reviews shared data"], ["admin", "Administrator: also manages people"]] as const;
type Tab = "people" | "projects" | "log" | "errors";

export default function Admin() {
  const { state } = useAuth();
  const [tab, setTab] = useState<Tab>("people");
  if (!state?.auth_enabled) return <div><PageHeader title="Administration" /><Note>Sign-in is switched off on this server, so there are no accounts to manage.</Note></div>;
  if (state.user?.role !== "admin") return <div><PageHeader title="Administration" /><Note tone="warn">Only administrators can open this page.</Note></div>;
  return (
    <div className="max-w-6xl">
      <PageHeader title="Administration" description="People, projects and what happened on this server." actions={<LinkButton href="/system/">System health</LinkButton>} />
      <Glance onOpen={setTab} />
      <Tabs label="Administration" value={tab} onChange={setTab} tabs={[{ key: "people", label: "People" }, { key: "projects", label: "Projects" }, { key: "log", label: "Security log" }, { key: "errors", label: "Errors" }]} />
      {tab === "people" && <div className="space-y-4"><People me={state.user} /><Invite /></div>}{tab === "projects" && <ProjectTable />}{tab === "log" && <Log />}{tab === "errors" && <Errors />}
    </div>
  );
}

function People({ me }: { me: User }) {
  const { data, error, reload } = useApi<User[]>("/api/admin/users");
  const [f, setF] = useState({ username: "", password: "", role: "viewer" });
  const [err, setErr] = useState<ApiError | null>(null);
  const [msg, setMsg] = useState("");
  const patch = (u: User, json: object) => { setErr(null); setMsg(""); api(`/api/admin/users/${u.user_id}`, { method: "PATCH", json }).then(() => { setMsg(`Saved for ${u.username}.`); reload(); }).catch(setErr); };
  const add = (e: React.FormEvent) => { e.preventDefault(); setErr(null); setMsg(""); api("/api/admin/users", { method: "POST", json: f }).then(() => { setMsg(`Account ${f.username} created.`); setF({ username: "", password: "", role: "viewer" }); reload(); }).catch(setErr); };
  return (
    <Section title="People" description="The role counts in the shared workspace. In a private project its owner decides who may do what.">
      <ErrorPanel error={error} compact />{!data && !error && <Loading />}
      {data && <table className="data"><thead><tr><th>User</th><th>Role</th><th>Shared workspace</th><th>Last sign-in</th><th><span className="sr-only">Actions</span></th></tr></thead><tbody>
        {data.map((u) => <tr key={u.user_id}><td>{u.username}{u.disabled && <span className="caption"> (switched off)</span>}</td>
          <td><select className="input !w-auto !py-0.5" aria-label={`Role of ${u.username}`} value={u.role} disabled={u.user_id === me.user_id} onChange={(e) => patch(u, { role: e.target.value })}>{ROLES.map(([k, l]) => <option key={k} value={k}>{l.split(":")[0]}</option>)}</select></td>
          <td><label className="inline-flex items-center gap-2"><input type="checkbox" checked={u.role === "admin" || !!u.shared_access} disabled={u.role === "admin"} onChange={(e) => patch(u, { shared_access: e.target.checked })} />may open it</label></td>
          <td>{u.last_login_at ? fmtDateTime(u.last_login_at) : "never"}</td><td>{u.user_id !== me.user_id && <span className="flex gap-1"><Button size="sm" variant="ghost" aria-label={`End every sign-in of ${u.username}`} title="Ends every sign-in of this person, for example after a lost laptop" onClick={() => { setErr(null); setMsg(""); api<{ ended: number }>(`/api/admin/users/${u.user_id}/sign-out`, { method: "POST" }).then((r) => setMsg(r.ended ? `${u.username} was signed out on ${r.ended} device${r.ended === 1 ? "" : "s"}.` : `${u.username} was not signed in anywhere.`)).catch(setErr); }}>Sign out</Button><Button size="sm" variant="ghost" aria-label={`${u.disabled ? "Switch on" : "Switch off"} the account of ${u.username}`} onClick={() => patch(u, { disabled: !u.disabled })}>{u.disabled ? "Switch on" : "Switch off"}</Button></span>}</td></tr>)}
      </tbody></table>}
      <h3 className="mb-2 mt-5 text-[13.5px] font-semibold">Create an account yourself</h3>
      <form onSubmit={add} className="grid items-end gap-3 md:grid-cols-[1fr_1fr_1.4fr_auto]">
        <Field label="User name"><input className="input" value={f.username} autoComplete="off" autoCapitalize="none" onChange={(e) => setF({ ...f, username: e.target.value })} required /></Field>
        <Field label="First password (10 characters or more)"><input className="input" type="password" autoComplete="new-password" minLength={10} value={f.password} onChange={(e) => setF({ ...f, password: e.target.value })} required /></Field>
        <Field label="Role"><select className="input" value={f.role} onChange={(e) => setF({ ...f, role: e.target.value })}>{ROLES.map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select></Field>
        <Button type="submit" variant="primary">Add</Button>
      </form>
      {msg && <p role="status" className="mt-2 text-[13px] text-ok">{msg}</p>}<div className="mt-2"><ErrorPanel error={err} compact /></div>
    </Section>
  );
}

type Invitation = { id: string; role: string; shared_access: boolean; created_by: string; created_at: string; expires_at: string; used_by: string | null; used_at: string | null; state: "open" | "used" | "expired" };

function Invite() {
  const [f, setF] = useState({ role: "viewer", shared_access: true });
  const [link, setLink] = useState<{ url: string; until: string } | null>(null);
  const [copied, setCopied] = useState(false);
  const [err, setErr] = useState<ApiError | null>(null);
  const list = useApi<Invitation[]>("/api/admin/invites");
  const make = () => { setErr(null); setCopied(false); api<{ code: string; expires_at: string }>("/api/admin/invites", { method: "POST", json: f }).then((i) => { setLink({ url: `${window.location.origin}/#invite=${i.code}`, until: i.expires_at }); list.reload(); }).catch(setErr); };
  return (
    <Section title="Invite somebody" description="The link creates one account. The person chooses the name and password.">
      <div className="flex flex-wrap items-end gap-3">
        <Field label="Role"><select className="input" value={f.role} onChange={(e) => setF({ ...f, role: e.target.value })}>{ROLES.map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select></Field>
        <label className="flex items-center gap-2 pb-2 text-[13.5px]"><input type="checkbox" checked={f.shared_access} onChange={(e) => setF({ ...f, shared_access: e.target.checked })} />May open the shared workspace</label>
        <Button onClick={make}>Create a link</Button>
      </div>
      {link && <div className="mt-3"><Field label="Link for the person" help={`Shown only now. It works once, until ${fmtDate(link.until)}.`}><input className="input font-mono !text-[12.5px]" readOnly value={link.url} onFocus={(e) => e.target.select()} /></Field><Button size="sm" className="mt-2" onClick={() => navigator.clipboard?.writeText(link.url).then(() => setCopied(true)).catch(() => undefined)}>{copied ? "Copied" : "Copy"}</Button></div>}
      {!!list.data?.length && <div className="mt-4 overflow-x-auto"><table className="data"><thead><tr><th>Made</th><th>By</th><th>Role</th><th>State</th><th><span className="sr-only">Actions</span></th></tr></thead><tbody>{list.data.map((i) => <tr key={i.id}><td className="whitespace-nowrap">{fmtDate(i.created_at)}</td><td>{i.created_by}</td><td>{ROLES.find(([k]) => k === i.role)?.[1].split(":")[0]}{i.shared_access ? "" : ", private projects only"}</td>
        <td>{i.state === "used" ? `Used by ${i.used_by} on ${fmtDate(i.used_at)}` : i.state === "open" ? `Open until ${fmtDate(i.expires_at)}` : "Expired"}</td><td className="text-right">{i.state === "open" && <Button size="sm" variant="ghost" onClick={() => { setErr(null); api(`/api/admin/invites/${i.id}`, { method: "DELETE" }).then(list.reload).catch(setErr); }}>Withdraw</Button>}</td></tr>)}</tbody></table></div>}
      <ErrorPanel error={err} compact />
    </Section>
  );
}

function ProjectTable() {
  const [err, setErr] = useState<ApiError | null>(null);
  const { data, error, reload } = useApi<{ project_id: string; name: string; owner: string; created_at: string; archived_at: string | null; deleted_at: string | null; members: number; size_mb: number }[]>("/api/admin/projects");
  return <Section title="Private projects" description="You see names and sizes here. The contents stay closed to you unless an owner adds you."><ErrorPanel error={error || err} compact />{!data && !error && <Loading />}{data?.length === 0 && <p className="caption">Nobody has created a private project yet.</p>}
    {!!data?.length && <table className="data"><thead><tr><th>Project</th><th>Created by</th><th className="!text-right">Members</th><th className="!text-right">Size (MB)</th><th>Created</th><th>State</th></tr></thead><tbody>{data.map((p) => <tr key={p.project_id}><td>{p.name}<span className="caption block font-mono">{p.project_id}</span></td><td>{p.owner}</td><td className="num text-right">{p.members}</td><td className="num text-right">{fmt(p.size_mb, 1)}</td><td>{fmtDate(p.created_at)}</td><td>{p.deleted_at ? `in the trash since ${fmtDate(p.deleted_at)}` : p.archived_at ? `archived ${fmtDate(p.archived_at)}` : "in use"}{p.archived_at && <Button size="sm" variant="ghost" className="ml-2" onClick={() => { setErr(null); api(`/api/admin/projects/${p.project_id}/restore`, { method: "POST" }).then(reload).catch(setErr); }}>Restore</Button>}</td></tr>)}</tbody></table>}</Section>;
}

type Entry = { at: string; username: string | null; action: string; target: string | null; detail: Record<string, unknown> | null };
const WORDS: Record<string, string> = { login: "Signed in", login_failed: "Sign-in refused", access_denied: "Access refused", rate_limited: "Too many requests", session_ended: "Sign-in ended", signed_out_everywhere: "Signed out everywhere", password_changed: "Password changed", registered: "Account created by invitation", first_admin_created: "First administrator created", user_created: "Account created", user_changed: "Account changed", invite_created: "Invitation made", invite_revoked: "Invitation withdrawn", project_member_set: "Project member added or changed", project_member_removed: "Project member removed" };
const GROUPS = [{ key: "all", label: "Everything" }, { key: "refused", label: "Refused" }, { key: "sign_in", label: "Sign-ins" }, { key: "people", label: "People and rights" }, { key: "work", label: "Work" }] as const;
type Group = (typeof GROUPS)[number]["key"];

/** The state of the server in a line, so that an administrator sees at once whether something needs attention. */
function Glance({ onOpen }: { onOpen: (t: Tab) => void }) {
  const h = useApi<{ problems: { level: string; text: string }[] }>("/api/admin/health"), refused = useApi<Entry[]>("/api/admin/audit?group=refused&limit=200"), errors = useApi<{ at: string }[]>("/api/admin/errors");
  const [since] = useState(() => Date.now() - 86400000);
  const day = (x: { at: string }[] | null) => x?.filter((e) => Date.parse(e.at) > since).length;
  const n = day(refused.data), e = day(errors.data), p = h.data?.problems.length;
  const cell = (label: string, value: number | undefined, note: string, act: React.ReactNode) => <div className="border-line px-4 py-3 max-sm:border-t sm:border-l sm:first:border-l-0 max-sm:first:border-t-0"><p className="text-[12.5px] text-ink-2">{label}</p><p className="num text-[20px] font-semibold leading-tight">{value ?? "…"}</p><p className="caption">{note} {act}</p></div>;
  return <div className="panel mb-5 grid sm:grid-cols-3">
    {cell("Parts that need attention", p, p ? h.data!.problems[0].text : "All parts answer.", <Link href="/system/">System health</Link>)}
    {cell("Refused in the last 24 hours", n === 200 ? 200 : n, "Failed sign-ins and blocked requests.", <button className="text-accent" onClick={() => onOpen("log")}>Security log</button>)}
    {cell("Unexpected errors in the last 24 hours", e, e ? "Faults inside the server." : "None.", <button className="text-accent" onClick={() => onOpen("errors")}>Errors</button>)}
  </div>;
}

function Log() {
  const [page, setPage] = useState(0);
  const [group, setGroup] = useState<Group>("all");
  const { data, error } = useApi<Entry[]>(`/api/admin/audit?limit=50&offset=${page * 50}${group === "all" ? "" : `&group=${group}`}`);
  return <Section title="Security log" description="Newest first. Passwords and invitation codes are never written here."><div className="mb-3 max-w-full overflow-x-auto"><Segmented label="What to show" value={group} onChange={(g) => { setGroup(g); setPage(0); }} options={[...GROUPS]} /></div>
    <ErrorPanel error={error} compact />{!data && !error && <Loading />}{data?.length === 0 && <p className="caption">Nothing of this kind was recorded.</p>}{!!data?.length && <><div className="overflow-x-auto"><table className="data"><thead><tr><th>Time</th><th>User</th><th>What happened</th><th>About</th><th className="max-md:hidden">Details</th></tr></thead><tbody>{data.map((a, i) => <tr key={i}><td className="whitespace-nowrap">{fmtDateTime(a.at)}</td><td>{a.username || "not signed in"}</td><td>{WORDS[a.action] || humanize(a.action)}</td><td className="font-mono text-[12px]">{a.target || ""}</td><td className="caption max-md:hidden">{a.detail && Object.entries(a.detail).filter(([, v]) => v !== null && v !== "").map(([k, v]) => `${k.replace(/_/g, " ")}: ${Array.isArray(v) ? v.join(", ") : String(v)}`).join(", ")}</td></tr>)}</tbody></table></div>
    <div className="mt-3 flex gap-2"><Button size="sm" disabled={!page} onClick={() => setPage(page - 1)}>Newer</Button><Button size="sm" disabled={data.length < 50} onClick={() => setPage(page + 1)}>Older</Button></div></>}</Section>;
}

function Errors() {
  const { data, error } = useApi<{ id: number; at: string; method: string | null; path: string | null; kind: string; detail: string; username: string | null }[]>("/api/admin/errors");
  return <Section title="Unexpected errors" description="Faults inside the server, the last 50. Wrong input from a user is not listed."><ErrorPanel error={error} compact />{!data && !error && <Loading />}{data?.length === 0 && <p className="text-[13.5px]">No unexpected error was recorded.</p>}
    <ul className="divide-y divide-line">{data?.map((e) => <li key={e.id} className="py-2 text-[13px]"><details><summary><span className="caption mr-2">{fmtDateTime(e.at)}</span><span className="font-medium">{e.kind}</span> <span className="font-mono text-[12px]">{e.method} {e.path}</span></summary><pre className="mt-1 max-h-64 overflow-auto whitespace-pre-wrap font-mono text-[11.5px] text-ink-2">{e.detail}</pre></details></li>)}</ul></Section>;
}
