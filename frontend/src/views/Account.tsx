"use client";
import { useState } from "react";
import { Button, ErrorPanel, Field, LinkButton, Note, PageHeader, Section } from "@/components/ui";
import { api, ApiError } from "@/lib/api";
import { useAuth } from "@/lib/auth";

const ROLE = { viewer: "Standard user", analyst: "Analyst", admin: "Administrator" };

export default function Account() {
  const { state, signOut } = useAuth();
  if (!state?.auth_enabled || !state.user) return <div><PageHeader title="Account" /><Note>Sign-in is switched off on this server, so there are no accounts to manage.</Note></div>;
  return <div className="max-w-3xl space-y-4"><PageHeader title="Account" description={`${state.user.username}, ${ROLE[state.user.role]}`} actions={<Button onClick={signOut}>Sign out</Button>} /><Password /><Devices />{state.user.role === "admin" && <Section title="Administration"><p className="mb-3 text-[14.5px]">People, invitations, projects and the security log have their own page.</p><LinkButton href="/admin/">Open administration</LinkButton></Section>}</div>;
}

function Devices() {
  const [msg, setMsg] = useState("");
  const [err, setErr] = useState<ApiError | null>(null);
  return <Section title="Other devices" description="Ends every sign-in of your account except this one."><Button onClick={() => { setErr(null); api<{ ended: number }>("/api/auth/sign-out-elsewhere", { method: "POST" }).then((r) => setMsg(r.ended ? `${r.ended} other sign-in${r.ended === 1 ? "" : "s"} ended.` : "There was no other sign-in.")).catch(setErr); }}>Sign out everywhere else</Button>{msg && <p role="status" className="mt-2 text-[14px] text-ok">{msg}</p>}<ErrorPanel error={err} compact /></Section>;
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
      <Button type="submit">Change</Button></form>{msg && <p className="mt-2 text-[14px] text-ok" role="status">{msg}</p>}<ErrorPanel error={err} compact /></Section>
  );
}
