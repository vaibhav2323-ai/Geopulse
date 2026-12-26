"use client";
import { useState } from "react";
import { Button, ErrorPanel, Field } from "@/components/ui";
import { api, ApiError } from "@/lib/api";

export default function SignIn({ setup, onDone }: { setup: boolean; onDone: () => void }) {
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [code, setCode] = useState("");
  const [error, setError] = useState<ApiError | null>(null);
  const [busy, setBusy] = useState(false);
  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await api(setup ? "/api/auth/setup" : "/api/auth/login", { method: "POST", json: setup ? { username, password, code } : { username, password } });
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
          <h1 className="text-[20px] font-semibold">{setup ? "Create the first admin" : "Sign in to GeoPulse"}</h1>
          <p className="mt-1 text-[13.5px] text-ink-2">{setup ? "The setup code is in the server log and in the file setup_code.txt in the data folder." : "Ask an admin if you do not have an account."}</p>
        </div>
        {setup && <Field label="Setup code"><input className="input font-mono" value={code} onChange={(e) => setCode(e.target.value)} autoComplete="off" required /></Field>}
        <Field label="User name"><input className="input" value={username} onChange={(e) => setUsername(e.target.value)} autoComplete="username" autoCapitalize="none" required /></Field>
        <Field label="Password" help={setup ? "At least 10 characters." : undefined}><input className="input" type="password" value={password} onChange={(e) => setPassword(e.target.value)} autoComplete={setup ? "new-password" : "current-password"} required /></Field>
        <Button variant="primary" type="submit" disabled={busy} className="w-full">{busy ? "Please wait…" : setup ? "Create account" : "Sign in"}</Button>
        <ErrorPanel error={error} compact />
      </form>
    </main>
  );
}
