"use client";
import { useState } from "react";
import { Button, ErrorPanel, Field, LinkButton, Loading, Note, PageHeader, Section, Tabs } from "@/components/ui";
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
      {data && <table className="data"><thead><tr><th>User</th><th>Role</th><th>Shared workspace</th><th>Last sign-in</th><th /></tr></thead><tbody>
        {data.map((u) => <tr key={u.user_id}><td>{u.username}{u.disabled && <span className="caption"> (switched off)</span>}</td>
          <td><select className="input !w-auto !py-0.5" aria-label={`Role of ${u.username}`} value={u.role} disabled={u.user_id === me.user_id} onChange={(e) => patch(u, { role: e.target.value })}>{ROLES.map(([k, l]) => <option key={k} value={k}>{l.split(":")[0]}</option>)}</select></td>
          <td><label className="inline-flex items-center gap-2"><input type="checkbox" checked={u.role === "admin" || !!u.shared_access} disabled={u.role === "admin"} onChange={(e) => patch(u, { shared_access: e.target.checked })} />may open it</label></td>
          <td>{u.last_login_at ? fmtDateTime(u.last_login_at) : "never"}</td><td>{u.user_id !== me.user_id && <Button size="sm" variant="ghost" onClick={() => patch(u, { disabled: !u.disabled })}>{u.disabled ? "Switch on" : "Switch off"}</Button>}</td></tr>)}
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

function Invite() {
  const [f, setF] = useState({ role: "viewer", shared_access: true });
  const [link, setLink] = useState<{ url: string; until: string } | null>(null);
  const [copied, setCopied] = useState(false);
  const [err, setErr] = useState<ApiError | null>(null);
  const make = () => { setErr(null); setCopied(false); api<{ code: string; expires_at: string }>("/api/admin/invites", { method: "POST", json: f }).then((i) => setLink({ url: `${window.location.origin}/#invite=${i.code}`, until: i.expires_at })).catch(setErr); };
  return (
    <Section title="Invite somebody" description="The link creates one account. The person chooses the name and password.">
      <div className="flex flex-wrap items-end gap-3">
        <Field label="Role"><select className="input" value={f.role} onChange={(e) => setF({ ...f, role: e.target.value })}>{ROLES.map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select></Field>
        <label className="flex items-center gap-2 pb-2 text-[13.5px]"><input type="checkbox" checked={f.shared_access} onChange={(e) => setF({ ...f, shared_access: e.target.checked })} />May open the shared workspace</label>
        <Button onClick={make}>Create a link</Button>
      </div>
      {link && <div className="mt-3"><Field label="Link for the person" help={`Shown only now. It works once, until ${fmtDate(link.until)}.`}><input className="input font-mono !text-[12.5px]" readOnly value={link.url} onFocus={(e) => e.target.select()} /></Field><Button size="sm" className="mt-2" onClick={() => navigator.clipboard?.writeText(link.url).then(() => setCopied(true)).catch(() => undefined)}>{copied ? "Copied" : "Copy"}</Button></div>}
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

function Log() {
  const [page, setPage] = useState(0);
  const { data, error } = useApi<{ at: string; username: string | null; action: string; target: string | null }[]>(`/api/admin/audit?limit=50&offset=${page * 50}`);
  return <Section title="Security log" description="Sign-ins and changes, newest first."><ErrorPanel error={error} compact />{!data && !error && <Loading />}{data && <><table className="data"><thead><tr><th>Time</th><th>User</th><th>Action</th><th>About</th></tr></thead><tbody>{data.map((a, i) => <tr key={i}><td className="whitespace-nowrap">{fmtDateTime(a.at)}</td><td>{a.username || "—"}</td><td>{humanize(a.action)}</td><td className="font-mono text-[12px]">{a.target || "—"}</td></tr>)}</tbody></table>
    <div className="mt-3 flex gap-2"><Button size="sm" disabled={!page} onClick={() => setPage(page - 1)}>Newer</Button><Button size="sm" disabled={data.length < 50} onClick={() => setPage(page + 1)}>Older</Button></div></>}</Section>;
}

function Errors() {
  const { data, error } = useApi<{ id: number; at: string; method: string | null; path: string | null; kind: string; detail: string; username: string | null }[]>("/api/admin/errors");
  return <Section title="Unexpected errors" description="Faults inside the server, the last 50. Wrong input from a user is not listed."><ErrorPanel error={error} compact />{!data && !error && <Loading />}{data?.length === 0 && <p className="text-[13.5px]">No unexpected error was recorded.</p>}
    <ul className="divide-y divide-line">{data?.map((e) => <li key={e.id} className="py-2 text-[13px]"><details><summary><span className="caption mr-2">{fmtDateTime(e.at)}</span><span className="font-medium">{e.kind}</span> <span className="font-mono text-[12px]">{e.method} {e.path}</span></summary><pre className="mt-1 max-h-64 overflow-auto whitespace-pre-wrap font-mono text-[11.5px] text-ink-2">{e.detail}</pre></details></li>)}</ul></Section>;
}
