// Projects keep the areas, changes and reports of one team apart from everybody else's.
import { api } from "./api";

export type ProjectRole = "owner" | "editor" | "viewer";
export type Project = { project_id: string; name: string; description: string; role: ProjectRole; can_edit: boolean; private: boolean; members?: Member[] };
export type Member = { user_id: string; username: string; role: ProjectRole; added_by: string | null; added_at: string };
export type ProjectList = { active: string | null; items: Project[] };

/** Opens another project. The page is loaded again so that nothing of the last project stays on screen or in memory. */
export async function openProject(id: string, to = "/overview/") {
  await api(`/api/projects/${encodeURIComponent(id)}/select`, { method: "POST" });
  for (const k of ["geopulse.view", "geopulse.chat", "terramind.currentInvestigation"]) window.localStorage.removeItem(k);
  window.sessionStorage.removeItem("geopulse.area");
  window.location.assign(to);
}
