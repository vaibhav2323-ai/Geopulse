"use client";
// What GeoPulse noticed by itself. A suggestion never starts anything: the button opens the place where the person decides.
import { useRouter } from "next/navigation";
import { useState } from "react";
import { Button, ErrorPanel } from "@/components/ui";
import { api, ApiError } from "@/lib/api";
import { useCanEdit } from "@/lib/auth";
import { Family, handOver } from "@/lib/explore";
import { fmtDateTime } from "@/lib/format";
import { useApi } from "@/lib/hooks";
import type { Geometry } from "@/lib/types";

export type Suggestion = { id: string; kind: string; score: number; title: string; why: string; action: { do: "look" | "monitor" | "analyse" | "predict" | "investigate"; area?: { name: string; geometry: Geometry }; families?: Family[]; from?: number; to?: number; event_id?: string } };
const LABEL = { look: "Show on the map", monitor: "Set up a check", analyse: "Look for new changes", predict: "Make a prediction", investigate: "Open the change" };

export default function Suggestions({ limit, onLook }: { limit: number; onLook?: (s: Suggestion) => void }) {
  const { data, error, reload } = useApi<{ items: Suggestion[]; updated_at: string | null }>(`/api/suggestions?limit=${limit}`);
  const [err, setErr] = useState<ApiError | null>(null);
  const router = useRouter();
  const canEdit = useCanEdit();
  if (error) return onLook ? null : <ErrorPanel error={error} onRetry={reload} />;
  if (!data) return null;
  if (!data.items.length) return onLook ? null : <p className="caption">Nothing stands out at the moment.</p>;
  const act = (s: Suggestion) => {
    if (onLook && ["look", "analyse", "investigate"].includes(s.action.do)) return onLook(s);
    if (s.action.do === "investigate") return router.push(`/?event=${s.action.event_id}`);
    handOver(s.action.area!);
    router.push(s.action.do === "monitor" ? "/monitoring/" : s.action.do === "predict" ? "/predictions/" : "/");
  };
  return (
    <div>
      <ul>{data.items.map((s) => (
        <li key={s.id} className="border-b border-line py-2.5 last:border-0">
          <p className="text-[14.5px] font-medium">{s.title}</p>
          <p className="mt-0.5 text-[13.5px] text-ink-2">{s.why}</p>
          <div className="mt-1.5 flex items-center gap-4 text-[13.5px]">
            {(canEdit || s.action.do === "look" || s.action.do === "investigate") && <Button size="sm" onClick={() => act(s)}>{LABEL[s.action.do]}</Button>}
            {canEdit && <button className="text-muted hover:text-ink" onClick={() => api(`/api/suggestions/${s.id}/dismiss`, { method: "POST" }).then(reload).catch(setErr)}>Dismiss</button>}
          </div>
        </li>))}</ul>
      <ErrorPanel error={err} compact />
      {!onLook && data.updated_at && <p className="caption mt-2">Calculated from the stored changes on {fmtDateTime(data.updated_at)}. It is repeated after every analysis and every six hours.</p>}
    </div>
  );
}
