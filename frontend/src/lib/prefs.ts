"use client";
// How this browser shows GeoPulse. Kept on the computer, never on the server. The speed mode changes drawing, loading and waiting only. Analyses and numbers are the same in every mode.
import { useSyncExternalStore } from "react";
import { SPEED, THEME } from "./boot";

export type Theme = "system" | "light" | "dark";
export type Speed = "light" | "balanced" | "high";
const RAIL = "geopulse.rail";
const EVENT = "geopulse:prefs";
const read = (k: string) => (typeof window === "undefined" ? null : window.localStorage.getItem(k));

const listen = (f: () => void) => { window.addEventListener(EVENT, f); window.addEventListener("storage", f); return () => { window.removeEventListener(EVENT, f); window.removeEventListener("storage", f); }; };
const write = (k: string, v: string | null) => { if (v === null) window.localStorage.removeItem(k); else window.localStorage.setItem(k, v); apply(); window.dispatchEvent(new Event(EVENT)); };

/** Two cores, 4 GB of memory and less, or a slow line: the browser says so, and the light mode is chosen unless the person picked another one. */
export function weakComputer(): boolean {
  if (typeof navigator === "undefined") return false;
  const n = navigator as Navigator & { deviceMemory?: number; connection?: { saveData?: boolean; effectiveType?: string } };
  return (n.hardwareConcurrency || 8) <= 2 || (n.deviceMemory || 8) <= 4 || !!n.connection?.saveData || /2g|3g/.test(n.connection?.effectiveType || "");
}
export const getTheme = (): Theme => (read(THEME) as Theme | null) || "dark";
export const getSpeed = (): Speed => (read(SPEED) as Speed | null) || (weakComputer() ? "light" : "balanced");
export const setTheme = (t: Theme) => write(THEME, t);
export const setSpeed = (s: Speed | null) => write(SPEED, s);
export const useTheme = () => useSyncExternalStore(listen, getTheme, () => "dark" as Theme);
export const useSpeed = () => useSyncExternalStore(listen, getSpeed, () => "balanced" as Speed);
export const useSpeedChosen = () => useSyncExternalStore(listen, () => !!read(SPEED), () => false);
export const useRail = () => useSyncExternalStore(listen, () => read(RAIL), () => null);
export const setRail = (v: "open" | "small") => write(RAIL, v);

const wide = () => window.matchMedia("(min-width: 1700px)");
/** There is room for the words of the menu beside the map. */
export const useRoomy = () => useSyncExternalStore((f) => { const m = wide(); m.addEventListener("change", f); return () => m.removeEventListener("change", f); }, () => wide().matches, () => false);

export function apply() {
  const t = getTheme(), d = document.documentElement;
  d.dataset.theme = t === "dark" || (t === "system" && window.matchMedia("(prefers-color-scheme: dark)").matches) ? "dark" : "light";
  d.dataset.mode = getSpeed();
}
