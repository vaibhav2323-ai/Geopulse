"use client";
import { useState } from "react";
import { Button, ErrorPanel, Facts, Field, Note, PageHeader, Section } from "@/components/ui";
import { api, ApiError, apiBase, setApiBase } from "@/lib/api";

export default function Settings() {
  const [url, setUrl] = useState(typeof window !== "undefined" ? apiBase() : "");
  const [res, setRes] = useState<Record<string, unknown> | null>(null);
  const [err, setErr] = useState<ApiError | null>(null);
  const test = async () => {
    setErr(null);
    setRes(null);
    try {
      setRes(await api("/api/health"));
    } catch (e) {
      setErr(e as ApiError);
    }
  };
  return (
    <div className="max-w-3xl">
      <PageHeader title="Settings" description="Where this browser finds the GeoPulse backend." />
      <Section title="Backend connection">
        <Field label="Backend URL" help="Leave empty when the backend serves this page itself. Example for local development: http://localhost:8000">
          <input className="input font-mono" value={url} onChange={(e) => setUrl(e.target.value)} placeholder="(same origin)" />
        </Field>
        <div className="mt-3 flex gap-2">
          <Button variant="primary" onClick={() => { setApiBase(url || null); test(); }}>Save and test</Button>
          <Button onClick={() => { setApiBase(null); setUrl(apiBase()); test(); }}>Reset to default</Button>
        </div>
        <p className="caption mt-2">Saved only in this browser. The default comes from NEXT_PUBLIC_TERRAMIND_API_URL at build time.</p>
        {res && <div className="mt-3"><Facts cols={1} rows={Object.entries(res).map(([k, v]) => ({ label: k, value: Array.isArray(v) ? v.join(", ") || "—" : String(v) }))} /></div>}
        {err && <div className="mt-3"><ErrorPanel error={err} /></div>}
      </Section>
      <div className="mt-4"><Note>Credentials (Copernicus keys, ohsome key) are configured only in the backend&apos;s <code>.env</code> file. This web page never asks for them.</Note></div>
    </div>
  );
}
