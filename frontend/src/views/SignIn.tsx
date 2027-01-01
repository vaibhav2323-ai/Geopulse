"use client";
import { useEffect, useState } from "react";
import { Button, ErrorPanel, Field } from "@/components/ui";
import { api, ApiError } from "@/lib/api";

/** An invitation stands behind the # of the link, so that it never reaches a server log. */
const invitation = () => new URLSearchParams(window.location.hash.slice(1)).get("invite");

export default function SignIn({ setup, open, onDone }: { setup: boolean; open: boolean; onDone: () => void }) {
  const [invite, setInvite] = useState<string | null>(invitation);
  const [register, setRegister] = useState(!!invite);
  const [again, setAgain] = useState("");
  useEffect(() => {
    const look = () => { const i = invitation(); if (i) { setInvite(i); setRegister(true); } };
    window.addEventListener("hashchange", look);
    return () => window.removeEventListener("hashchange", look);
  }, []);
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [code, setCode] = useState("");
  const [error, setError] = useState<ApiError | null>(null);
  const [busy, setBusy] = useState(false);
  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (register && !setup && password !== again) { setError(new ApiError(0, { code: "invalid_input", message: "The two passwords are not the same." })); return; }
    setBusy(true);
    setError(null);
    try {
      await api(setup ? "/api/auth/setup" : register ? "/api/auth/register" : "/api/auth/login", { method: "POST", json: setup ? { username, password, code } : register ? { username, password, invite } : { username, password } });
      if (invite) window.history.replaceState(null, "", window.location.pathname + window.location.search);
      onDone();
    } catch (x) {
      setError(x as ApiError);
    } finally {
      setBusy(false);
    }
  };
  return (
    <main className="flex min-h-screen items-center justify-center p-5">
      <form onSubmit={submit} className="panel w-full max-w-sm space-y-4 p-6">
        <div>
          <svg className="mb-3" width="34" height="34" viewBox="0 0 24 24" aria-hidden fill="none" stroke="var(--color-accent)" strokeWidth="1.6"><rect x="2" y="2" width="20" height="20" rx="4" /><path d="M2 15 8 10l5 3 9-7" /><circle cx="13" cy="13" r="1.8" fill="var(--color-accent)" stroke="none" /></svg>
          <h1 className="text-[20px] font-semibold">{setup ? "Create the first administrator" : register ? "Create your account" : "Sign in to GeoPulse"}</h1>
          <p className="mt-1 text-[13.5px] text-ink-2">{setup ? "The setup code is in the server log and in the file setup_code.txt in the data folder." : register ? (invite ? "You were invited to GeoPulse. Choose a name and a password." : "You get a private project of your own.") : open ? "Changes on the ground, found in satellite images." : "No account yet? Ask an administrator for an invitation link."}</p>
        </div>
        {setup && <Field label="Setup code"><input className="input font-mono" value={code} onChange={(e) => setCode(e.target.value)} autoComplete="off" required /></Field>}
        <Field label="User name"><input className="input" value={username} onChange={(e) => setUsername(e.target.value)} autoComplete="username" autoCapitalize="none" required /></Field>
        <Field label="Password" help={setup || register ? "At least 10 characters." : undefined}><input className="input" type="password" value={password} onChange={(e) => setPassword(e.target.value)} autoComplete={setup || register ? "new-password" : "current-password"} required /></Field>
        {register && !setup && <Field label="Password again"><input className="input" type="password" value={again} onChange={(e) => setAgain(e.target.value)} autoComplete="new-password" required /></Field>}
        <Button variant="primary" type="submit" disabled={busy} className="w-full">{busy ? "Please wait…" : setup || register ? "Create account" : "Sign in"}</Button>
        <ErrorPanel error={error} compact />
        {!setup && (open || invite) && <button type="button" className="text-[13.5px] text-accent" onClick={() => { setRegister(!register); setError(null); }}>{register ? "I already have an account" : "Create an account"}</button>}
      </form>
    </main>
  );
}
