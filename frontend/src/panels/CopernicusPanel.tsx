import { useMutation, useQuery } from "@tanstack/react-query";
import type { ColumnDef } from "@tanstack/react-table";
import { useState } from "react";
import { api, qs } from "@/api/client";
import type { Job } from "@/api/types";
import { DataTable, MetaGrid } from "@/components/table/DataTable";
import { Button } from "@/components/ui/button";
import { Field, Select } from "@/components/ui/field";
import { Empty, ErrorNote, KV, Section } from "@/components/ui/section";
import { fmtDate } from "@/lib/utils";
import { useStore } from "@/state/store";

interface S1 { item_id: string; acquired_at: string; platform: string; mode: string; polarizations: string; orbit: string; relative_orbit: number; product_type: string }
const s1cols: ColumnDef<S1, any>[] = [
  { accessorKey: "acquired_at", header: "Date", cell: (c) => fmtDate(c.getValue()) }, { accessorKey: "platform", header: "Satellite" },
  { accessorKey: "mode", header: "Mode" }, { accessorKey: "polarizations", header: "Pol." }, { accessorKey: "orbit", header: "Orbit" },
];

export function CopernicusPanel() {
  const { s } = useStore();
  const status = useQuery({ queryKey: ["cdse-status"], queryFn: () => api.get<{ catalogue_search: string; s3_keys: boolean; account: boolean; register_url: string; s3_keys_manager: string; setup: string }>("/copernicus/status") });
  const s1 = useMutation({ mutationFn: () => api.post<{ count: number; scenes: S1[]; note: string }>("/copernicus/s1-search", { area: { name: s.area!.name, geometry: s.area!.geometry }, start: s.start, end: s.end }) });
  const cdseObs = (s.search?.provider === "copernicus-dataspace" ? s.search.observations : []);
  const [item, setItem] = useState("");
  const [totp, setTotp] = useState("");
  const product = useQuery({ queryKey: ["cdse-product", s.search?.search_id, item], enabled: !!item && !!s.search, retry: false,
    queryFn: () => api.get<Record<string, unknown>>(`/copernicus/product${qs({ search_id: s.search!.search_id, item_id: item })}`) });
  const dl = useMutation({ mutationFn: () => api.post<Job>("/copernicus/download", { search_id: s.search!.search_id, item_id: item, totp: totp || null }) });
  const dlJob = useQuery({ queryKey: ["cdse-dl", dl.data?.job_id], enabled: !!dl.data, queryFn: () => api.get<Job>(`/copernicus/download/${dl.data!.job_id}`),
    refetchInterval: (q) => (q.state.data && ["queued", "running"].includes(q.state.data.status) ? 1000 : false) });

  return (
    <div>
      <Section title="Connection">
        {status.error && <ErrorNote error={status.error} />}
        {status.data && (
          <>
            <KV k="Catalogue search" v="public, no login" />
            <KV k="S3 keys (pixel reads)" v={status.data.s3_keys ? "set" : "not set"} />
            <KV k="Account (downloads)" v={status.data.account ? "set" : "not set"} />
            <p className="mt-1 text-[10.5px] text-fg-dim">{status.data.setup} Register at <a className="text-accent underline" href={status.data.register_url} target="_blank" rel="noreferrer">dataspace.copernicus.eu</a>; S3 keys from the <a className="text-accent underline" href={status.data.s3_keys_manager} target="_blank" rel="noreferrer">S3 keys manager</a>. Keys stay in api/.env and are never shown here.</p>
          </>
        )}
      </Section>
      <Section title="Sentinel-1 radar scenes">
        {!s.area && <Empty>Select an area first.</Empty>}
        <p className="text-[11px] text-fg-muted">Lists Sentinel-1 GRD scenes for the selected area and period ({fmtDate(s.start)} – {fmtDate(s.end)}).</p>
        <Button size="sm" className="mt-2" disabled={!s.area || s1.isPending} onClick={() => s1.mutate()}>{s1.isPending ? "Searching…" : "Search Sentinel-1"}</Button>
        {s1.error && <div className="mt-1.5"><ErrorNote error={s1.error} /></div>}
        {s1.data && <div className="mt-2"><DataTable data={s1.data.scenes} columns={s1cols} rowId={(r) => r.item_id} renderExpanded={(r) => <MetaGrid obj={r as unknown as Record<string, unknown>} />} />
          <p className="mt-1 text-[10.5px] text-fg-dim">{s1.data.note}</p></div>}
      </Section>
      <Section title="Download a Sentinel-2 product">
        {!cdseObs.length ? <Empty>Search satellite images with "Sentinel-2 L2A via Copernicus Data Space" to pick a product.</Empty> : (
          <>
            <Field label="Product"><Select value={item} onChange={setItem} options={[{ value: "", label: "Choose an image" }, ...cdseObs.map((o) => ({ value: o.item_id, label: `${fmtDate(o.date)} · ${o.tile_id ?? o.item_id}` }))]} /></Field>
            {product.error && <ErrorNote error={product.error} />}
            {product.data && <div className="mt-1.5"><MetaGrid obj={product.data} /></div>}
            <Field label="Two-factor code (only if enabled)" className="mt-2"><input className="tm-field" value={totp} onChange={(e) => setTotp(e.target.value)} autoComplete="one-time-code" /></Field>
            <Button size="sm" className="mt-2" disabled={!item || dl.isPending || !status.data?.account} onClick={() => dl.mutate()}>Download product</Button>
            {!status.data?.account && <p className="mt-1 text-[11px] text-fg-muted">Downloads need CDSE_USERNAME / CDSE_PASSWORD in api/.env.</p>}
            {dl.error && <ErrorNote error={dl.error} />}
            {dlJob.data && <div className="mt-1.5 text-[11px]"><span>{dlJob.data.status}</span> · <span className="text-fg-muted">{dlJob.data.error ?? dlJob.data.message}</span>
              {dlJob.data.progress !== null && dlJob.data.status === "running" && <span className="tm-num"> · {Math.round(dlJob.data.progress * 100)}%</span>}
              {dlJob.data.summary && <MetaGrid obj={dlJob.data.summary as unknown as Record<string, unknown>} />}</div>}
          </>
        )}
      </Section>
    </div>
  );
}
