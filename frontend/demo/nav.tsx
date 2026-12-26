// Stands in for the Next.js router. A page address lives in the hash as a plain name, such as #event--TM-1234.
import { AnchorHTMLAttributes, ComponentType, lazy, ReactNode, Suspense, useMemo, useSyncExternalStore } from "react";

const memory = new Map<string, string>();      // hash name -> full address, for addresses with more than an id
const nameOf = (url: string) => {
  const u = new URL(url, "https://x/"), id = u.searchParams.get("id"), rest = [...u.searchParams].filter(([k]) => k !== "id");
  const name = (u.pathname.replace(/^\/|\/$/g, "").replace(/\//g, "_") || "map") + (id ? `--${id}` : "") + (rest.length ? `---${rest.map(([k, v]) => `${k}-${v.replace(/[^A-Za-z0-9-]/g, "")}`).join("-")}` : "");
  memory.set(name, u.pathname.replace(/\/?$/, "/") + u.search);
  return name;
};
const current = () => {
  const n = decodeURIComponent(window.location.hash.slice(1));
  if (!n || n === "map" || n === "main") return "/";
  if (memory.has(n)) return memory.get(n)!;
  const [page, id] = n.split("---")[0].split("--");
  return `/${page.replace(/_/g, "/")}/${id ? `?id=${id}` : ""}`;
};
const listeners = new Set<() => void>();
window.addEventListener("hashchange", () => { window.scrollTo(0, 0); listeners.forEach((l) => l()); });
export const go = (url: string) => { const n = nameOf(url); if (window.location.hash.slice(1) === n) listeners.forEach((l) => l()); else window.location.hash = n; };
const useAddress = () => useSyncExternalStore((l) => { listeners.add(l); return () => { listeners.delete(l); }; }, current);

export const usePathname = () => useAddress().split("?")[0];
export const useSearchParams = () => { const a = useAddress(); return useMemo(() => new URLSearchParams(a.split("?")[1] || ""), [a]); };
const router = { push: go, replace: go, back: () => window.history.back(), refresh: () => undefined, prefetch: () => undefined };
export const useRouter = () => router;
export function Link({ href, children, ...rest }: AnchorHTMLAttributes<HTMLAnchorElement> & { href: string; children?: ReactNode }) { return <a href={href} {...rest}>{children}</a>; }
export function dynamic<P extends object>(load: () => Promise<{ default: ComponentType<P> }>, o?: { loading?: () => ReactNode }) {
  const C = lazy(load);
  return function Loaded(p: P) { return <Suspense fallback={o?.loading?.() ?? null}><C {...p} /></Suspense>; };
}
