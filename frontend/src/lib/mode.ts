"use client";
import { useSyncExternalStore } from "react";

// UI mode and "current investigation" live in localStorage so that switching between Guided mode and the
// Advanced Workspace never resets anything: all investigation data stays in the backend.
export type Mode = "guided" | "advanced";
const MODE_KEY = "terramind.mode";
const CURRENT_KEY = "terramind.currentInvestigation";
const listeners = new Set<() => void>();

function emit() {
  listeners.forEach((l) => l());
}
function subscribe(l: () => void) {
  listeners.add(l);
  const onStorage = () => l();
  window.addEventListener("storage", onStorage);
  return () => {
    listeners.delete(l);
    window.removeEventListener("storage", onStorage);
  };
}

export function getMode(): Mode {
  if (typeof window === "undefined") return "guided";
  return (window.localStorage.getItem(MODE_KEY) === "advanced" ? "advanced" : "guided");
}
export function setMode(m: Mode) {
  window.localStorage.setItem(MODE_KEY, m);
  emit();
}
export function useMode(): Mode {
  return useSyncExternalStore(subscribe, getMode, () => "guided");
}

export function getCurrentInvestigation(): string | null {
  if (typeof window === "undefined") return null;
  return window.localStorage.getItem(CURRENT_KEY);
}
export function setCurrentInvestigation(id: string) {
  window.localStorage.setItem(CURRENT_KEY, id);
  emit();
}
export function useCurrentInvestigation(): string | null {
  return useSyncExternalStore(subscribe, getCurrentInvestigation, () => null);
}
