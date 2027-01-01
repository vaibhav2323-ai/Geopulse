"use client";
import { useState, useSyncExternalStore } from "react";
import { Button, ErrorPanel, Field, LinkButton, PageHeader, Section, Status } from "@/components/ui";
import { api, ApiError, apiBase, setApiBase } from "@/lib/api";
import { setSpeed, setTheme, Speed, Theme, useSpeed, useSpeedChosen, useTheme, weakComputer } from "@/lib/prefs";

const THEMES: [Theme, string, string][] = [["system", "Like this computer", "Follows the setting of the system"], ["light", "Light", "Dark text on a light page"], ["dark", "Dark", "Light text on a dark page"]];
const SPEEDS: [Speed, string, string][] = [
  ["light", "Lightweight", "For 4 GB of memory, two cores or a slow line. Smaller map pictures, no animation, satellite pictures only when you ask for them, and fewer questions to the server."],
  ["balanced", "Balanced", "For most computers."],
  ["high", "Detailed", "For a fast computer. Sharper maps, and more of the map kept in memory."],
];
const never = () => () => undefined;

/** Kept in this browser only. Nothing here changes an analysis or a number. */
export default function Settings() {
  const theme = useTheme(), speed = useSpeed(), chosen = useSpeedChosen();
  const facts = useSyncExternalStore(never, about, () => "");
  return (
    <div className="max-w-3xl">
      <PageHeader title="Settings" description="These settings belong to this browser. Other people and other computers keep their own." />
      <div className="space-y-4">
        <Section title="Appearance"><Options name="theme" value={theme} onChange={setTheme} options={THEMES} /></Section>
        <Section title="Speed mode" description="Changes how pages are drawn and loaded. Analyses, results and numbers are the same in every mode.">
          <Options name="speed" value={speed} onChange={setSpeed} options={SPEEDS} />
          <p className="caption mt-3">{facts}{chosen ? <> You chose this mode yourself. <button className="text-accent" onClick={() => setSpeed(null)}>Let GeoPulse choose</button></> : " GeoPulse chose the mode by itself."}</p>
        </Section>
        <Server />
      </div>
    </div>
  );
}

function about() {
  const n = navigator as Navigator & { deviceMemory?: number };
  return `This browser reports ${n.hardwareConcurrency || "an unknown number of"} processor cores${n.deviceMemory ? ` and ${n.deviceMemory === 8 ? "8 GB of memory or more" : `about ${n.deviceMemory} GB of memory`}` : ""}.${weakComputer() ? " Lightweight suits it best." : ""}`;
}

function Options<T extends string>({ name, value, onChange, options }: { name: string; value: T; onChange: (v: T) => void; options: [T, string, string][] }) {
  return <div className="divide-y divide-line">{options.map(([k, label, text]) => <label key={k} className="flex cursor-pointer items-start gap-3 py-2.5 first:pt-0 last:pb-0"><input type="radio" name={name} className="mt-1" checked={value === k} onChange={() => onChange(k)} /><span><span className="block text-[14px] font-medium">{label}</span><span className="block text-[13px] text-ink-2">{text}</span></span></label>)}</div>;
}

function Server() {
  const [url, setUrl] = useState(typeof window !== "undefined" ? apiBase() : "");
  const [version, setVersion] = useState<string | null>(null);
  const [err, setErr] = useState<ApiError | null>(null);
  const test = () => { setErr(null); setVersion(null); api<{ version?: string }>("/api/health").then((r) => setVersion(r.version || "")).catch(setErr); };
  return (
    <Section title="Server" description="Only needed when GeoPulse runs on another address than this page.">
      <Field label="Address" help="Leave it empty when this page came from the server itself. Example: http://localhost:8000"><input className="input font-mono" value={url} onChange={(e) => setUrl(e.target.value)} placeholder="the address of this page" /></Field>
      <div className="mt-3 flex flex-wrap items-center gap-2">
        <Button onClick={() => { setApiBase(url || null); test(); }}>Save and test</Button>
        <Button variant="ghost" onClick={() => { setApiBase(null); setUrl(apiBase()); test(); }}>Back to the normal address</Button>
        {version !== null && <Status value="ready" label={`The server answers${version ? `, version ${version}` : ""}`} />}
        <LinkButton href="/system/" variant="ghost">System health</LinkButton>
      </div>
      {err && <div className="mt-3"><ErrorPanel error={err} compact /></div>}
      <p className="caption mt-3">Keys for satellite archives are set on the server. This page never asks for them.</p>
    </Section>
  );
}
