import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, qs } from "./client";
import type { ChangeEvent, Compare, IndexDef, Job, LayerMeta, Legends, RunResult, SearchResult, Sensor, StatusInfo, StudyArea, Timeline } from "./types";

const STATIC = { staleTime: Infinity, gcTime: Infinity } as const;

export const useStudyAreas = () => useQuery({ queryKey: ["study-areas"], queryFn: () => api.get<{ study_areas: StudyArea[]; note: string }>("/study-areas"), ...STATIC });
export const useSensors = () => useQuery({ queryKey: ["sensors"], queryFn: () => api.get<Sensor[]>("/sensors"), ...STATIC });
export const useIndices = () => useQuery({ queryKey: ["indices"], queryFn: () => api.get<IndexDef[]>("/indices"), ...STATIC });
export const useLegends = () => useQuery({ queryKey: ["legends"], queryFn: () => api.get<Legends>("/legends"), ...STATIC });
export const useStatus = () => useQuery({ queryKey: ["status"], queryFn: () => api.get<StatusInfo>("/status"), refetchInterval: 30000 });
export const useHealth = () => useQuery({ queryKey: ["health"], queryFn: () => api.get<{ status: string; version: string }>("/health"), refetchInterval: 15000, retry: false });

export const useSearch = () => useMutation({ mutationFn: (body: unknown) => api.post<SearchResult>("/search", body) });

/** Poll a run until it finishes. Progress values come only from the backend workflow. */
export const useRunJob = (runId: string | null) => useQuery({
  queryKey: ["run", runId], enabled: !!runId, queryFn: () => api.get<Job>(`/runs/${runId}`),
  refetchInterval: (q) => (q.state.data && ["queued", "running"].includes(q.state.data.status) ? 800 : false),
});
export const useRunResult = (runId: string | null, ready: boolean) => useQuery({
  queryKey: ["run-result", runId], enabled: !!runId && ready, queryFn: () => api.get<RunResult>(`/runs/${runId}/result`), staleTime: Infinity,
});

export interface CompareParams { a: string; b: string; index: string; threshold: number; moderate: number | null; grid: string; palette: string; show_unchanged: boolean; min_patch: number }
export const useCompare = (runId: string | null, p: CompareParams | null) => useQuery({
  queryKey: ["compare", runId, p], enabled: !!runId && !!p && !!p.a && !!p.b && p.a < p.b, placeholderData: keepPreviousData, staleTime: Infinity,
  queryFn: () => api.get<Compare>(`/runs/${runId}/compare${qs({ ...p! })}`),
});
export const useTimeline = (runId: string | null, index: string, threshold: number, grid: string) => useQuery({
  queryKey: ["timeline", runId, index, threshold, grid], enabled: !!runId, staleTime: Infinity, placeholderData: keepPreviousData,
  queryFn: () => api.get<Timeline>(`/runs/${runId}/timeline${qs({ index, threshold, grid })}`),
});

export interface LayerReq { kind: string; params: Record<string, string | number | boolean | null | undefined> }
export function layerUrl(runId: string, l: LayerReq) { return api.url(`/runs/${runId}/layers/${l.kind}.png${qs(l.params)}`); }
export const useLayerMeta = (runId: string | null, l: LayerReq | null) => useQuery({
  queryKey: ["layer", runId, l], enabled: !!runId && !!l, staleTime: Infinity, retry: false,
  queryFn: () => api.get<LayerMeta>(`/runs/${runId}/layers/${l!.kind}${qs(l!.params)}`),
});

export const useEvents = (filters: { roi_id?: string; state?: string; category?: string; bbox?: string }) => useQuery({
  queryKey: ["events", filters], queryFn: () => api.get<{ count: number; events: ChangeEvent[] }>(`/events${qs(filters)}`),
});
export const useEvent = (id: string | null) => useQuery({ queryKey: ["event", id], enabled: !!id, queryFn: () => api.get<ChangeEvent>(`/events/${id}`) });
export const useEventMeta = () => useQuery({ queryKey: ["event-meta"], queryFn: () => api.get<{ lifecycle_states: string[]; review_statuses: string[]; allowed_transitions: Record<string, string[]>; categories: Record<string, string> }>("/events/meta"), ...STATIC });

export function useEventAction(eventId: string | null) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ action, body }: { action: string; body: unknown }) => api.post<unknown>(`/events/${eventId}/${action}`, body),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ["events"] }); qc.invalidateQueries({ queryKey: ["event"] }); },
  });
}
export const useRois = () => useQuery({ queryKey: ["rois"], queryFn: () => api.get<Record<string, any>[]>("/rois") });
