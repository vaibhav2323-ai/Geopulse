"use client";
// The name of the thing a page shows (an area, a change), for the path in the top bar and the title of the browser tab.
import { useEffect, useSyncExternalStore } from "react";

let now = "";
const listeners = new Set<() => void>();
const set = (v: string) => { now = v; listeners.forEach((f) => f()); };
export const useCrumbText = () => useSyncExternalStore((f) => { listeners.add(f); return () => { listeners.delete(f); }; }, () => now, () => "");
export function useCrumb(name: string | null | undefined) {
  useEffect(() => { set(name || ""); return () => set(""); }, [name]);
}
