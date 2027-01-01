"use client";
import { useState } from "react";
import { Button, ErrorPanel, Field, LinkButton, Loading, Note, PageHeader, Section } from "@/components/ui";
import { api, ApiError } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { fmtDateTime } from "@/lib/format";
import { useApi } from "@/lib/hooks";

const ROLE = { viewer: "Standard user", analyst: "Analyst", admin: "Administrator" };

export default function Account() {
  const { state, signOut } = useAuth();
  if (!state?.auth_enabled || !state.user) return <div><PageHeader title="Account" /><Note>Sign-in is switched off on this server, so there are no accounts to manage.</Note></div>;
  return <div className="max-w-3xl space-y-4"><PageHeader title="Account" description={`${state.user.username}, ${ROLE[state.user.role]}`} actions={<Button onClick={signOut}>Sign out</Button>} /><Password /><Devices />{state.user.role === "admin" && <Section title="Administration"><p className="mb-3 text-[13.5px]">People, invitations, projects and the security log have their own page.</p><LinkButton href="/admin/">Open administration</LinkButton></Section>}</div>;
}

type SignIn = { id: string; created_at: string; last_seen_at: string | null; device: string | null; this_one: boolean };
/** "Chrome on Windows" from the long text that a browser sends. */
const device = (t: string | null) => {
  if (!t) return "Unknown device";
  const b = /Edg\//.test(t) ? "Edge" : /Firefox\//.test(t) ? "Firefox" : /Chrome\//.test(t) ? "Chrome" : /Safari\//.test(t) ? "Safari" : "", o = /Android/.test(t) ? "Android" : /iPhone|iPad/.test(t) ? "iOS" : /Windows/.test(t) ? "Windows" : /Mac OS/.test(t) ? "macOS" : /Linux/.test(t) ? "Linux" : "";
  return b && o ? `${b} on ${o}` : b || o || t.slice(0, 40);
};

function Devices() {
  const { data, error, reload } = useApi<SignIn[]>("/api/auth/sessions");
  const [msg, setMsg] = useState("");
  const [err, setErr] = useState<ApiError | null>(null);
  const others = data?.filter((x) => !x.this_one).length || 0;
  return (
    <Section title="Where you are signed in" description="End a sign-in that you do not know, and change your password." actions={others > 0 ? <Button size="sm" onClick={() => { setErr(null); api<{ ended: number }>("/api/auth/sign-out-elsewhere", { method: "POST" }).then((r) => { setMsg(`${r.ended} other sign-in${r.ended === 1 ? "" : "s"} ended.`); reload(); }).catch(setErr); }}>Sign out everywhere else</Button> : undefined}>
      <ErrorPanel error={error || err} compact />{!data && !error && <Loading />}
      <ul className="divide-y divide-line">{data?.map((x) => <li key={x.id} className="flex flex-wrap items-center justify-between gap-3 py-2 text-[13.5px]"><span><span className="font-medium" title={x.device || undefined}>{device(x.device)}</span>{x.this_one && <span className="ml-2 rounded-[3px] bg-accent-wash px-1.5 py-0.5 text-[11.5px] font-medium text-accent-strong">this device</span>}<span className="caption block">Signed in {fmtDateTime(x.created_at)}{x.last_seen_at && `, last used ${fmtDateTime(x.last_seen_at)}`}</span></span>
        {!x.this_one && <Button size="sm" variant="ghost" onClick={() => { setErr(null); setMsg(""); api(`/api/auth/sessions/${x.id}`, { method: "DELETE" }).then(reload).catch(setErr); }}>End</Button>}</li>)}</ul>
      {msg && <p role="status" className="mt-2 text-[13px] text-ok">{msg}</p>}
    </Section>
  );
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
