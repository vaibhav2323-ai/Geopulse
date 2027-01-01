"use client";
import { useState } from "react";
import { Button, ErrorPanel, Field, Loading, PageHeader, Section } from "@/components/ui";
import { api, apiDownload, ApiError } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { fmtBytes, fmtDate, fmtInt, humanize } from "@/lib/format";
import { useApi } from "@/lib/hooks";
import { openProject, Project, ProjectList, ProjectRole } from "@/lib/projects";

type Closed = { keep_days: number; items: { project_id: string; name: string; archived_at: string; deleted_at: string | null; gone_on: string | null }[] };
type AreaRow = { roi_id: string; name: string; analyses: number; events: number };
type Usage = { database_bytes: number; files_bytes: number; by_kind: Record<string, number>; by_person: Record<string, number>; counts: Record<string, number> };

const ROLE: Record<ProjectRole, string> = { owner: "Owner: also manages members", editor: "Editor: runs analyses and reviews", viewer: "Viewer: can only look" };

export default function Projects() {
  const { state } = useAuth();
  const { data, error, reload } = useApi<ProjectList>("/api/projects");
  const closed = useApi<Closed>("/api/projects-closed");
  const both = () => { reload(); closed.reload(); window.dispatchEvent(new Event("geopulse:projects")); };
  const [form, setForm] = useState<{ name: string; description: string } | null>(null);
  const [err, setErr] = useState<ApiError | null>(null);
  const [busy, setBusy] = useState(false);
  const [open, setOpen] = useState<string | null>(null);
  const create = async (e: React.FormEvent) => {
    e.preventDefault(); setErr(null); setBusy(true);
    try { const p = await api<Project>("/api/projects", { method: "POST", json: form }); await openProject(p.project_id); } catch (x) { setErr(x as ApiError); setBusy(false); }
  };
  return (
    <div className="max-w-5xl">
      <PageHeader title="Projects" description="A project keeps its own areas, changes, monitoring and reports. Only its members can see a private project." actions={!form && <Button variant="primary" onClick={() => setForm({ name: "", description: "" })}>New project</Button>} />
      <ErrorPanel error={error} onRetry={reload} />
      {form && <div className="mb-4"><Section title="New private project"><form onSubmit={create} className="space-y-3">
        <Field label="Name"><input className="input" value={form.name} maxLength={80} required autoFocus onChange={(e) => setForm({ ...form, name: e.target.value })} /></Field>
        <Field label="What it is for (optional)"><input className="input" value={form.description} maxLength={500} onChange={(e) => setForm({ ...form, description: e.target.value })} /></Field>
        <div className="flex gap-2"><Button type="submit" variant="primary" disabled={busy || !form.name.trim()}>{busy ? "Creating…" : "Create and open"}</Button><Button type="button" onClick={() => setForm(null)}>Cancel</Button></div><ErrorPanel error={err} compact /></form></Section></div>}
      {!data && !error && <Loading />}
      <ul className="panel divide-y divide-line">{data?.items.map((p) => { const on = p.project_id === data.active; return (
        <li key={p.project_id} className="p-4">
          <div className="flex flex-wrap items-start justify-between gap-3">
            <div className="min-w-0"><h2 className="text-[15px] font-semibold">{p.name}{on && <span className="ml-2 rounded-[3px] bg-accent-wash px-1.5 py-0.5 text-[11.5px] font-medium text-accent-strong">open now</span>}</h2><p className="text-[13px] text-ink-2">{p.description}</p><Size id={p.project_id} /><p className="caption">{p.private ? `Private, you are ${p.role === "viewer" ? "a viewer" : p.role === "editor" ? "an editor" : "an owner"}` : `Shared, you can ${p.can_edit ? "look and change" : "look"}`}</p></div>
            <div className="flex gap-2">{(p.private || p.can_edit) && <Button size="sm" aria-expanded={open === p.project_id} onClick={() => setOpen(open === p.project_id ? null : p.project_id)}>{!p.private ? "Areas and storage" : p.role === "owner" ? "Members and settings" : "Members"}</Button>}{!on && <Button size="sm" variant="primary" onClick={() => openProject(p.project_id).catch(setErr)}>Open</Button>}</div>
          </div>
          {open === p.project_id && <div className="mt-4 space-y-5 border-t border-line pt-4">
            {p.private && <Manage id={p.project_id} me={state?.user?.username || ""} onChanged={both} />}
            {p.can_edit && <Areas from={p} others={data.items.filter((x) => x.can_edit && x.project_id !== p.project_id)} />}
            <Storage p={p} />
          </div>}
        </li>); })}</ul>
      {!form && <ErrorPanel error={err} compact />}
      {!!closed.data?.items.length && <ClosedProjects list={closed.data} onChanged={both} />}
      {data?.items.length === 0 && <p className="text-[14px] text-ink-2">You are not a member of any project yet. Create one, or ask the owner of a project to add you.</p>}
    </div>
  );
}

function Manage({ id, me, onChanged }: { id: string; me: string; onChanged: () => void }) {
  const { data: p, error, reload } = useApi<Project>(`/api/projects/${id}`);
  const [who, setWho] = useState("");
  const [role, setRole] = useState<ProjectRole>("viewer");
  const [err, setErr] = useState<ApiError | null>(null);
  const [edit, setEdit] = useState<{ name: string; description: string } | null>(null);
  const [sure, setSure] = useState<"archive" | "delete" | null>(null);
  if (!p) return error ? <ErrorPanel error={error} compact /> : <Loading />;
  const owner = p.role === "owner";
  const act = (path: string, init: Parameters<typeof api>[1], done?: () => void, again = true) => { setErr(null); api(path, init).then(() => { if (again) reload(); onChanged(); done?.(); }).catch(setErr); };
  return (
    <div className="space-y-4">
      <table className="data"><thead><tr><th>Member</th><th>May do</th><th>Since</th><th /></tr></thead><tbody>{p.members?.map((m) => <tr key={m.user_id}><td>{m.username}{m.username === me && <span className="caption"> (you)</span>}</td>
        <td>{owner && m.username !== me ? <select aria-label={`Rights of ${m.username}`} className="input !w-auto !py-0.5" value={m.role} onChange={(e) => act(`/api/projects/${id}/members`, { method: "PUT", json: { username: m.username, role: e.target.value } })}>{Object.entries(ROLE).map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select> : ROLE[m.role]}</td>
        <td className="whitespace-nowrap">{fmtDate(m.added_at)}</td><td className="text-right">{(owner || m.username === me) && !(m.role === "owner" && p.members!.filter((x) => x.role === "owner").length === 1) && <Button size="sm" variant="ghost" onClick={() => act(`/api/projects/${id}/members/${encodeURIComponent(m.username)}`, { method: "DELETE" }, () => m.username === me && window.location.reload())}>{m.username === me ? "Leave" : "Remove"}</Button>}</td></tr>)}</tbody></table>
      {owner && <form className="grid items-end gap-3 sm:grid-cols-[1fr_1.4fr_auto]" onSubmit={(e) => { e.preventDefault(); act(`/api/projects/${id}/members`, { method: "PUT", json: { username: who.trim(), role } }, () => setWho("")); }}>
        <Field label="Add a person by user name"><input className="input" value={who} onChange={(e) => setWho(e.target.value)} required autoComplete="off" autoCapitalize="none" /></Field>
        <Field label="May do"><select className="input" value={role} onChange={(e) => setRole(e.target.value as ProjectRole)}>{Object.entries(ROLE).map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select></Field>
        <Button type="submit">Add</Button></form>}
      {owner && (edit ? <form className="grid items-end gap-3 sm:grid-cols-[1fr_1.4fr_auto]" onSubmit={(e) => { e.preventDefault(); act(`/api/projects/${id}`, { method: "PATCH", json: edit }, () => setEdit(null)); }}>
        <Field label="Name"><input className="input" value={edit.name} maxLength={80} required onChange={(e) => setEdit({ ...edit, name: e.target.value })} /></Field><Field label="What it is for"><input className="input" value={edit.description} maxLength={500} onChange={(e) => setEdit({ ...edit, description: e.target.value })} /></Field><Button type="submit">Save</Button></form>
        : <div className="flex flex-wrap items-center gap-2"><Button size="sm" onClick={() => setEdit({ name: p.name, description: p.description })}>Rename</Button>
          {sure === null ? <><Button size="sm" onClick={() => setSure("archive")}>Archive</Button><Button size="sm" variant="danger" onClick={() => setSure("delete")}>Delete</Button></>
            : <span className="flex flex-wrap items-center gap-2 text-[13px]">{sure === "archive" ? "Nobody can open the project until you restore it, and its monitoring stops. Nothing is removed." : "The project goes to the trash. You can restore it for 30 days; then its data is removed."}
              <Button size="sm" variant={sure === "delete" ? "danger" : "primary"} onClick={() => act(sure === "archive" ? `/api/projects/${id}/archive` : `/api/projects/${id}`, { method: sure === "archive" ? "POST" : "DELETE" }, () => setSure(null), false)}>{sure === "archive" ? "Yes, archive it" : "Yes, move it to the trash"}</Button><Button size="sm" onClick={() => setSure(null)}>Keep it</Button></span>}</div>)}
      <ErrorPanel error={err} compact />
    </div>
  );
}

/** Archived projects and the trash. Removing for good asks for the name, because it cannot be undone. */
function ClosedProjects({ list, onChanged }: { list: Closed; onChanged: () => void }) {
  const [err, setErr] = useState<ApiError | null>(null);
  const [gone, setGone] = useState<{ id: string; typed: string } | null>(null);
  const act = (path: string, init: Parameters<typeof api>[1]) => { setErr(null); api(path, init).then(() => { setGone(null); onChanged(); }).catch(setErr); };
  return (
    <div className="mt-6"><Section title="Archived and deleted projects" description="Nobody can open these. Restoring brings everything back.">
      <ul className="divide-y divide-line">{list.items.map((p) => (
        <li key={p.project_id} className="py-2.5">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div><span className="font-semibold">{p.name}</span><p className="caption">{p.deleted_at ? `In the trash since ${fmtDate(p.deleted_at)}. Its data is removed on ${fmtDate(p.gone_on)}.` : `Archived on ${fmtDate(p.archived_at)}. It is kept until you decide.`}</p></div>
            <div className="flex gap-2"><Button size="sm" onClick={() => act(`/api/projects/${p.project_id}/restore`, { method: "POST" })}>Restore</Button>
              {p.deleted_at ? <Button size="sm" variant="danger" onClick={() => setGone({ id: p.project_id, typed: "" })}>Remove now</Button> : <Button size="sm" variant="ghost" onClick={() => act(`/api/projects/${p.project_id}`, { method: "DELETE" })}>Move to trash</Button>}</div>
          </div>
          {gone?.id === p.project_id && <form className="mt-2 flex flex-wrap items-end gap-2" onSubmit={(e) => { e.preventDefault(); act(`/api/projects/${p.project_id}/remove`, { method: "POST", json: { name: gone.typed } }); }}>
            <Field label={`Type "${p.name}" to remove it. This cannot be undone.`}><input className="input" value={gone.typed} autoFocus autoComplete="off" onChange={(e) => setGone({ ...gone, typed: e.target.value })} /></Field>
            <Button size="sm" type="submit" variant="danger" disabled={gone.typed.trim() !== p.name}>Remove for good</Button><Button size="sm" type="button" onClick={() => setGone(null)}>Cancel</Button></form>}
        </li>))}</ul>
      <ErrorPanel error={err} compact />
    </Section></div>
  );
}

/** Copies or moves one area with its analyses, changes, history and reports to another project. */
function Areas({ from, others }: { from: Project; others: Project[] }) {
  const { data, error, reload } = useApi<AreaRow[]>(`/api/projects/${from.project_id}/areas`);
  const [pick, setPick] = useState<{ area: AreaRow; to: string; move: boolean } | null>(null);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState("");
  const [err, setErr] = useState<ApiError | null>(null);
  const send = async () => {
    if (!pick) return;
    setBusy(true); setErr(null); setMsg("");
    try {
      const r = await api<{ events: number; analyses: number }>(`/api/projects/${from.project_id}/areas/${pick.area.roi_id}/transfer`, { method: "POST", json: { to: pick.to, move: pick.move } });
      setMsg(`${pick.area.name}: ${fmtInt(r.analyses)} analyses and ${fmtInt(r.events)} changes ${pick.move ? "moved to" : "copied to"} ${others.find((o) => o.project_id === pick.to)?.name}.`);
      setPick(null); reload();
    } catch (e) { setErr(e as ApiError); } finally { setBusy(false); }
  };
  return (
    <div><h3 className="mb-1 text-[13.5px] font-semibold">Areas</h3>
      <ErrorPanel error={error} compact />{!data && !error && <Loading />}
      {data?.length === 0 && <p className="caption">This project has no area yet.</p>}
      {!!data?.length && <div className="max-h-72 overflow-auto"><table className="data"><thead><tr><th>Area</th><th className="!text-right">Analyses</th><th className="!text-right">Changes</th><th /></tr></thead><tbody>
        {data.map((a) => <tr key={a.roi_id}><td>{a.name}</td><td className="num text-right">{fmtInt(a.analyses)}</td><td className="num text-right">{fmtInt(a.events)}</td><td className="text-right">{others.length > 0 && <Button size="sm" variant="ghost" aria-label={`Copy or move ${a.name}`} onClick={() => { setErr(null); setMsg(""); setPick({ area: a, to: others[0].project_id, move: false }); }}>Copy or move</Button>}</td></tr>)}</tbody></table></div>}
      {!!data?.length && others.length === 0 && <p className="caption">To copy an area, you need a second project that you can edit.</p>}
      {pick && <div className="mt-3 rounded-[4px] border border-line p-3">
        <p className="mb-2 text-[13.5px] font-semibold">{pick.area.name}</p>
        <div className="flex flex-wrap items-end gap-3">
          <Field label="To"><select className="input" value={pick.to} onChange={(e) => setPick({ ...pick, to: e.target.value })}>{others.map((o) => <option key={o.project_id} value={o.project_id}>{o.name}</option>)}</select></Field>
          <Field label="What happens here"><select className="input" value={pick.move ? "move" : "copy"} onChange={(e) => setPick({ ...pick, move: e.target.value === "move" })}><option value="copy">Keep it here too (copy)</option>{from.role === "owner" && <option value="move">Take it out of this project (move)</option>}</select></Field>
          <Button size="sm" variant="primary" disabled={busy} onClick={send}>{busy ? "Working…" : pick.move ? "Move area" : "Copy area"}</Button><Button size="sm" disabled={busy} onClick={() => setPick(null)}>Cancel</Button></div>
        <p className="caption mt-2">Analyses, changes, their history, connections and reports go along. Monitoring does not: switch it on again in the other project.</p></div>}
      {msg && <p role="status" className="mt-2 text-[13px] text-ok">{msg}</p>}<ErrorPanel error={err} compact />
    </div>
  );
}

/** What is in a project, counted in its own database. */
function Size({ id }: { id: string }) {
  const { data: u } = useApi<Usage>(`/api/projects/${id}/usage`);
  if (!u) return null;
  const n = u.counts, part = (k: string, one: string, many: string) => (n[k] ? `${fmtInt(n[k])} ${n[k] === 1 ? one : many}` : "");
  const list = [part("areas", "area", "areas"), part("events", "change", "changes"), part("analyses", "analysis", "analyses"), part("monitors", "monitored area", "monitored areas"), part("reports", "report", "reports")].filter(Boolean);
  return <p className="num mt-1 text-[13px]">{list.length ? list.join(", ") : "Nothing stored yet"}<span className="caption">, {fmtBytes(u.files_bytes + u.database_bytes)}</span></p>;
}

const KIND: Record<string, string> = { investigation: "Analyses", report: "Reports", landcover: "Land cover maps", "no record": "Without a record" };

function Storage({ p }: { p: Project }) {
  const { data: u, error } = useApi<Usage>(`/api/projects/${p.project_id}/usage`);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<ApiError | null>(null);
  const save = (files: boolean) => { setBusy(true); setErr(null); apiDownload(`/api/projects/${p.project_id}/export?files=${files}`, { method: "POST" }, `GeoPulse-${p.name}.zip`).catch(setErr).finally(() => setBusy(false)); };
  return (
    <div><h3 className="mb-1 text-[13.5px] font-semibold">Storage</h3><ErrorPanel error={error} compact />
      {u && <p className="text-[13.5px]">{fmtBytes(u.files_bytes + u.database_bytes)} in total: {fmtBytes(u.database_bytes)} records{Object.entries(u.by_kind).map(([k, n]) => `, ${fmtBytes(n)} ${(KIND[k] || humanize(k)).toLowerCase()}`).join("")}.{Object.keys(u.by_person).length > 1 && ` By person: ${Object.entries(u.by_person).map(([k, n]) => `${k} ${fmtBytes(n)}`).join(", ")}.`}</p>}
      {p.can_edit && <div className="mt-2 flex flex-wrap items-center gap-2"><Button size="sm" disabled={busy} onClick={() => save(true)}>{busy ? "Preparing the file…" : "Export everything"}</Button><Button size="sm" variant="ghost" disabled={busy} onClick={() => save(false)}>Export records without pictures</Button></div>}
      <ErrorPanel error={err} compact />
    </div>
  );
}
