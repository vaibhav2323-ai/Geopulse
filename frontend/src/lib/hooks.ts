"use client";
import { useCallback, useEffect, useState } from "react";
import { getSpeed } from "./prefs";
import { api, ApiError } from "./api";

type State<T> = { key: string; data: T | null; error: ApiError | null };

/** Fetch JSON from the backend. `loading` is true until the response for the current path arrives. */
export function useApi<T>(path: string | null) {
  const [tick, setTick] = useState(0);
  const [state, setState] = useState<State<T>>({ key: "", data: null, error: null });
  const key = path ? `${path}#${tick}` : "";
  const reload = useCallback(() => setTick((t) => t + 1), []);
  useEffect(() => {
    if (!path) return;
    let alive = true;
    api<T>(path)
      .then((d) => alive && setState({ key, data: d, error: null }))
      .catch((e: ApiError) => alive && setState((s) => ({ key, data: s.data, error: e })));
    return () => {
      alive = false;
    };
  }, [path, key]);
  const setData = useCallback((d: T) => setState((s) => ({ ...s, data: d })), []);
  return { data: state.data, error: state.error, loading: !!path && state.key !== key, reload, setData };
}

/** Poll a path every `ms` while `active(latest data)` is true. */
export function usePoll<T>(path: string | null, active: (d: T | null) => boolean, ms = 1500) {
  const state = useApi<T>(path);
  const { data, reload, loading } = state;
  const keepPolling = !!path && active(data);
  useEffect(() => {
    if (!keepPolling || loading) return;
    const t = setTimeout(reload, getSpeed() === "light" ? Math.max(ms, 3000) : ms);      // a weak computer asks less often
    return () => clearTimeout(t);
  }, [keepPolling, loading, data, reload, ms]);
  return state;
}
