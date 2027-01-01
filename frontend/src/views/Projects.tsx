"use client";
import { useState } from "react";
import { Button, ErrorPanel, Field, Loading, PageHeader, Section } from "@/components/ui";
import { api, ApiError } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { fmtDate } from "@/lib/format";
import { useApi } from "@/lib/hooks";
import { openProject, Project, ProjectList, ProjectRole } from "@/lib/projects";

const ROLE: Record<ProjectRole, string> = { owner: "Owner: also manages members", editor: "Editor: runs analyses and reviews", viewer: "Viewer: can only look" };

export default function Projects() {
  const { state } = useAuth();
  const { data, error, reload } = useApi<ProjectList>("/api/projects");
  const [form, setForm] = useState<{ name: string; description: string } | null>(null);
  const [err, setErr] = useState<ApiError | null>(null);
  const [busy, setBusy] = useState(false);
  const [open, setOpen] = useState<string | null>(null);
  const create = async (e: React.FormEvent) => {
    e.preventDefault(); setErr(null); setBusy(true);
    try { const p = await api<Project>("/api/projects", { method: "POST", json: form }); await openProject(p.project_id); } catch (x) { setErr(x as ApiError); setBusy(false); }
  };
  return (
    <div className="max-w-4xl">
      <PageHeader title="Projects" description="A private project has its own areas, changes, monitoring and reports. Only its members can see them." actions={!form && <Button variant="primary" onClick={() => setForm({ name: "", description: "" })}>New project</Button>} />
      <ErrorPanel error={error} onRetry={reload} />
      {form && <div className="mb-4"><Section title="New private project"><form onSubmit={create} className="space-y-3">
        <Field label="Name"><input className="input" value={form.name} maxLength={80} required autoFocus onChange={(e) => setForm({ ...form, name: e.target.value })} /></Field>
        <Field label="What it is for (optional)"><input className="input" value={form.description} maxLength={500} onChange={(e) => setForm({ ...form, description: e.target.value })} /></Field>
        <div className="flex gap-2"><Button type="submit" variant="primary" disabled={busy || !form.name.trim()}>{busy ? "Creating…" : "Create and open"}</Button><Button type="button" onClick={() => setForm(null)}>Cancel</Button></div><ErrorPanel error={err} compact /></form></Section></div>}
      {!data && !error && <Loading />}
      <ul className="panel divide-y divide-line">{data?.items.map((p) => { const on = p.project_id === data.active; return (
        <li key={p.project_id} className="p-4">
          <div className="flex flex-wrap items-start justify-between gap-3">
            <div className="min-w-0"><h2 className="text-[15px] font-semibold">{p.name}{on && <span className="ml-2 rounded-[3px] bg-accent-wash px-1.5 py-0.5 text-[11.5px] font-medium text-accent-strong">open now</span>}</h2><p className="text-[13px] text-ink-2">{p.description}</p><p className="caption">{p.private ? `Private, you are ${p.role === "viewer" ? "a viewer" : p.role === "editor" ? "an editor" : "an owner"}` : `Shared, you can ${p.can_edit ? "look and change" : "look"}`}</p></div>
            <div className="flex gap-2">{p.private && <Button size="sm" aria-expanded={open === p.project_id} onClick={() => setOpen(open === p.project_id ? null : p.project_id)}>{p.role === "owner" ? "Members and settings" : "Members"}</Button>}{!on && <Button size="sm" variant="primary" onClick={() => openProject(p.project_id).catch(setErr)}>Open</Button>}</div>
          </div>
          {open === p.project_id && <Manage id={p.project_id} me={state?.user?.username || ""} onChanged={reload} />}
        </li>); })}</ul>
      {!form && <ErrorPanel error={err} compact />}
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
  const [sure, setSure] = useState(false);
  if (!p) return error ? <ErrorPanel error={error} compact /> : <Loading />;
  const owner = p.role === "owner";
  const act = (path: string, init: Parameters<typeof api>[1], done?: () => void) => { setErr(null); api(path, init).then(() => { reload(); onChanged(); done?.(); }).catch(setErr); };
  return (
    <div className="mt-4 space-y-4 border-t border-line pt-4">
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
          {!sure ? <Button size="sm" variant="danger" onClick={() => setSure(true)}>Archive project</Button> : <span className="flex flex-wrap items-center gap-2 text-[13px]">Nobody can open the project afterwards, and its monitoring stops.<Button size="sm" variant="danger" onClick={() => act(`/api/projects/${id}`, { method: "DELETE" }, () => window.location.reload())}>Yes, archive it</Button><Button size="sm" onClick={() => setSure(false)}>Keep it</Button></span>}</div>)}
      <ErrorPanel error={err} compact />
    </div>
  );
}
