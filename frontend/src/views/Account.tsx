"use client";
import { useState } from "react";
import { Button, ErrorPanel, Field, Loading, Note, PageHeader, Section } from "@/components/ui";
import { api, ApiError } from "@/lib/api";
import { useAuth, User } from "@/lib/auth";
import { fmtDateTime, humanize } from "@/lib/format";
import { useApi } from "@/lib/hooks";

const ROLES = [["viewer", "Viewer: can look at everything"], ["analyst", "Analyst: can also run and change things"], ["admin", "Admin: can also manage accounts"]] as const;

export default function Account() {
  const { state } = useAuth();
  if (!state?.auth_enabled) return <div><PageHeader title="Account" /><Note>Sign-in is switched off on this server, so there are no accounts to manage.</Note></div>;
  return <div className="max-w-5xl space-y-4"><PageHeader title="Account" description={`${state.user?.username} · ${state.user?.role}`} /><Password />{state.user?.role === "admin" && <><Users me={state.user} /><Audit /></>}</div>;
}

function Password() {
  const [current, setCurrent] = useState("");
  const [next, setNext] = useState("");
  const [err, setErr] = useState<ApiError | null>(null);
  const [msg, setMsg] = useState("");
  const save = (e: React.FormEvent) => {
    e.preventDefault(); setErr(null); setMsg("");
    api("/api/auth/password", { method: "POST", json: { current, new: next } }).then(() => { setMsg("Password changed. Other devices are signed out."); setCurrent(""); setNext(""); }).catch(setErr);
  };
  return (
    <Section title="Change password"><form onSubmit={save} className="grid max-w-2xl items-end gap-3 md:grid-cols-[1fr_1fr_auto]">
      <Field label="Current password"><input className="input" type="password" autoComplete="current-password" value={current} onChange={(e) => setCurrent(e.target.value)} required /></Field>
      <Field label="New password (at least 10 characters)"><input className="input" type="password" autoComplete="new-password" minLength={10} value={next} onChange={(e) => setNext(e.target.value)} required /></Field>
      <Button type="submit">Change</Button></form>{msg && <p className="mt-2 text-[13px] text-ok" role="status">{msg}</p>}<ErrorPanel error={err} compact /></Section>
  );
}

function Users({ me }: { me: User }) {
  const { data, error, reload } = useApi<User[]>("/api/admin/users");
  const [f, setF] = useState({ username: "", password: "", role: "viewer" });
  const [err, setErr] = useState<ApiError | null>(null);
  const patch = (u: User, json: object) => { setErr(null); api(`/api/admin/users/${u.user_id}`, { method: "PATCH", json }).then(reload).catch(setErr); };
  const add = (e: React.FormEvent) => { e.preventDefault(); setErr(null); api("/api/admin/users", { method: "POST", json: f }).then(() => { setF({ username: "", password: "", role: "viewer" }); reload(); }).catch(setErr); };
  return (
    <Section title="People">
      <ErrorPanel error={error} compact />{!data && !error && <Loading />}
      {data && <table className="data"><thead><tr><th>User</th><th>Role</th><th>Last sign-in</th><th /></tr></thead><tbody>
        {data.map((u) => <tr key={u.user_id}><td>{u.username}{u.disabled && <span className="caption"> (switched off)</span>}</td>
          <td><select className="input !w-auto !py-0.5" aria-label={`Role of ${u.username}`} value={u.role} disabled={u.user_id === me.user_id} onChange={(e) => patch(u, { role: e.target.value })}>{ROLES.map(([k]) => <option key={k} value={k}>{humanize(k)}</option>)}</select></td>
          <td>{u.last_login_at ? fmtDateTime(u.last_login_at) : "never"}</td><td>{u.user_id !== me.user_id && <Button size="sm" variant="ghost" onClick={() => patch(u, { disabled: !u.disabled })}>{u.disabled ? "Switch on" : "Switch off"}</Button>}</td></tr>)}
      </tbody></table>}
      <form onSubmit={add} className="mt-4 grid items-end gap-3 md:grid-cols-[1fr_1fr_1.4fr_auto]">
        <Field label="New user name"><input className="input" value={f.username} autoComplete="off" onChange={(e) => setF({ ...f, username: e.target.value })} required /></Field>
        <Field label="First password"><input className="input" type="password" autoComplete="new-password" minLength={10} value={f.password} onChange={(e) => setF({ ...f, password: e.target.value })} required /></Field>
        <Field label="Role"><select className="input" value={f.role} onChange={(e) => setF({ ...f, role: e.target.value })}>{ROLES.map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select></Field>
        <Button type="submit" variant="primary">Add</Button>
      </form>
      <ErrorPanel error={err} compact />
    </Section>
  );
}

function Audit() {
  const { data, error } = useApi<{ at: string; username: string | null; action: string; target: string | null }[]>("/api/admin/audit?limit=100");
  return <Section title="Security log" description="Sign-ins and changes, newest first."><ErrorPanel error={error} compact />{data && <div className="max-h-80 overflow-auto"><table className="data"><thead><tr><th>Time</th><th>User</th><th>Action</th><th>Target</th></tr></thead><tbody>{data.map((a, i) => <tr key={i}><td className="whitespace-nowrap">{fmtDateTime(a.at)}</td><td>{a.username || "—"}</td><td>{humanize(a.action)}</td><td className="font-mono text-[12px]">{a.target || "—"}</td></tr>)}</tbody></table></div>}</Section>;
}
