// Typed client for the GeoPulse FastAPI backend. The frontend never computes scientific values itself:
// it sends requests and displays the structured responses.

export type ApiErrorBody = { code: string; message: string; hint?: string | null; detail?: string | null };

export class ApiError extends Error {
  code: string;
  hint?: string | null;
  detail?: string | null;
  status: number;
  constructor(status: number, body: ApiErrorBody) {
    super(body.message);
    this.status = status;
    this.code = body.code;
    this.hint = body.hint;
    this.detail = body.detail;
  }
}

const STORAGE_KEY = "terramind.apiBase";

/** Backend base URL: saved override (Settings) → build-time env → same origin. */
export function apiBase(): string {
  if (typeof window !== "undefined") {
    const saved = window.localStorage.getItem(STORAGE_KEY);
    if (saved) return saved.replace(/\/$/, "");
  }
  return (process.env.NEXT_PUBLIC_TERRAMIND_API_URL || "").replace(/\/$/, "");
}

export function setApiBase(url: string | null) {
  if (url) window.localStorage.setItem(STORAGE_KEY, url.replace(/\/$/, ""));
  else window.localStorage.removeItem(STORAGE_KEY);
}

export function apiUrl(path: string): string {
  if (/^https?:\/\//.test(path)) return path;
  return `${apiBase()}${path}`;
}

export async function api<T>(path: string, init?: RequestInit & { json?: unknown }, again = false): Promise<T> {
  const { json, ...rest } = init || {};
  let res: Response;
  const cross = !!apiBase();
  try {
    res = await fetch(apiUrl(path), {
      ...rest,
      credentials: cross ? "omit" : "same-origin",
      headers: { ...(json !== undefined ? { "Content-Type": "application/json" } : {}), ...(rest.headers || {}) },
      body: json !== undefined ? JSON.stringify(json) : rest.body,
    });
  } catch (e) {
    throw new ApiError(0, {
      code: "backend_unreachable",
      message: "The GeoPulse server could not be reached.",
      hint: "Check your connection. If others have the same problem, tell the person who runs the server. The address of the server is under Settings.",
      detail: String(e),
    });
  }
  const text = await res.text();
  let data: unknown = null;
  try {
    data = text ? JSON.parse(text) : null;
  } catch {
    data = text;
  }
  // A server that restarts or a short cut to the database: reading again is harmless, so one more try before the person sees an error.
  if (!again && (!rest.method || rest.method === "GET") && json === undefined && [502, 503, 504].includes(res.status) && ["database_away", undefined].includes((data as { error?: ApiErrorBody })?.error?.code)) {
    await new Promise((ok) => setTimeout(ok, 1500));
    return api<T>(path, init, true);
  }
  if (!res.ok) {
    const body = (data as { error?: ApiErrorBody })?.error;
    if (res.status === 401 && body?.code === "sign_in_required") window.dispatchEvent(new Event("geopulse:signed-out"));
    throw new ApiError(res.status, body || { code: "http_" + res.status, message: `The server answered with HTTP ${res.status}.`, detail: text.slice(0, 500) });
  }
  return data as T;
}

/** Saves a file the server makes on request. */
export async function apiDownload(path: string, init: RequestInit, name: string): Promise<void> {
  const res = await fetch(apiUrl(path), { ...init, credentials: apiBase() ? "omit" : "same-origin" }).catch((e) => { throw new ApiError(0, { code: "backend_unreachable", message: "The GeoPulse server could not be reached.", detail: String(e) }); });
  if (!res.ok) {
    const body = (await res.json().catch(() => null))?.error as ApiErrorBody | undefined;
    throw new ApiError(res.status, body || { code: "http_" + res.status, message: `The server answered with HTTP ${res.status}.` });
  }
  const url = URL.createObjectURL(await res.blob());
  const a = Object.assign(document.createElement("a"), { href: url, download: name });
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 60_000);
}
