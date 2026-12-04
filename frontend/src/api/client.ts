// Thin fetch wrapper. All URLs are relative (/api/...) and proxied to the FastAPI backend on port 8001 by Vite.
export class ApiError extends Error {
  constructor(public status: number, message: string) { super(message); }
}

async function parse(r: Response) {
  if (r.ok) return r.headers.get("content-type")?.includes("json") ? r.json() : r;
  let detail = `${r.status} ${r.statusText}`;
  try {
    const body = await r.json();
    detail = typeof body.detail === "string" ? body.detail : Array.isArray(body.detail)
      ? body.detail.map((d: { loc?: string[]; msg: string }) => `${(d.loc ?? []).slice(1).join(".")}: ${d.msg}`).join("; ")
      : JSON.stringify(body);
  } catch { /* non-JSON error */ }
  throw new ApiError(r.status, detail);
}

export function qs(params: Record<string, string | number | boolean | null | undefined>): string {
  const u = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) if (v !== null && v !== undefined && v !== "") u.set(k, String(v));
  const s = u.toString();
  return s ? `?${s}` : "";
}

export const api = {
  get: <T>(path: string, signal?: AbortSignal): Promise<T> => fetch(`/api${path}`, { signal }).then(parse),
  post: <T>(path: string, body: unknown): Promise<T> =>
    fetch(`/api${path}`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) }).then(parse),
  postForm: <T>(path: string, form: FormData): Promise<T> => fetch(`/api${path}`, { method: "POST", body: form }).then(parse),
  url: (path: string) => `/api${path}`,
};
