"use client";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { ReactNode } from "react";
import { useApi } from "@/lib/hooks";
import { setCurrentInvestigation, useCurrentInvestigation } from "@/lib/mode";
import { fmtDate } from "@/lib/format";
import type { Job, Page, Results } from "@/lib/types";
import { Empty, ErrorPanel, LinkButton, Loading } from "./ui";

/** Investigation shown by an Advanced Workspace page: ?inv=… in the URL, else the one last opened in either mode. */
export function useInvestigationId(): string | null {
  const q = useSearchParams().get("inv");
  const current = useCurrentInvestigation();
  return q || current;
}

export function InvestigationPicker() {
  const id = useInvestigationId();
  const router = useRouter();
  const path = usePathname();
  const { data } = useApi<Page<Job>>("/api/investigations?page_size=100");
  const done = data?.items.filter((j) => j.status === "succeeded") || [];
  return (
    <label className="flex w-full min-w-0 flex-wrap items-center gap-2 text-[13px] sm:w-auto">
      <span className="label">Investigation</span>
      <select
        className="input sm:!w-[340px]"
        aria-label="Investigation"
        value={id || ""}
        onChange={(e) => {
          setCurrentInvestigation(e.target.value);
          router.replace(`${path}?inv=${e.target.value}`);
        }}
      >
        <option value="" disabled>Choose a finished investigation…</option>
        {done.map((j) => (
          <option key={j.investigation_id} value={j.investigation_id}>
            {j.roi_name} · {fmtDate(String(j.params.start))}–{fmtDate(String(j.params.end))} · {j.investigation_id}
          </option>
        ))}
      </select>
    </label>
  );
}

/** Loads the results manifest of the selected investigation and renders children with it. */
export function WithResults({ children }: { children: (r: Results) => ReactNode }) {
  const id = useInvestigationId();
  const { data, error, reload } = useApi<Results>(id ? `/api/investigations/${id}/results` : null);
  if (!id) return <Empty title="Choose an investigation" action={<LinkButton href="/advanced/new/" variant="primary">Configure a new investigation</LinkButton>}>Pick a finished investigation above. Investigations started in Guided mode appear here too.</Empty>;
  if (error) return <ErrorPanel error={error} onRetry={reload} />;
  if (!data) return <Loading label="Loading investigation results…" />;
  return <>{children(data)}</>;
}
