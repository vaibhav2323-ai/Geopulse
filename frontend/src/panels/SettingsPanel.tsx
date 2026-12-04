import { useMutation } from "@tanstack/react-query";
import { useState } from "react";
import { api } from "@/api/client";
import { useStatus } from "@/api/hooks";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { ErrorNote, KV, Section } from "@/components/ui/section";

const ION = !!(import.meta.env.VITE_CESIUM_ION_TOKEN as string | undefined)?.trim();

export function SettingsPanel() {
  const st = useStatus();
  return (
    <div>
      <Section title="Data sources">
        {st.error && <ErrorNote error={st.error} />}
        {st.data?.providers.map((p) => (
          <div key={p.id} className="border-b border-line/50 py-1.5 last:border-0">
            <div className="flex items-center gap-2"><span className="flex-1">{p.name}</span>
              <Badge tone={p.status === "implemented" ? "ok" : p.status === "planned" ? "neutral" : "warn"}>{p.status.replace("_", " ")}</Badge></div>
            {p.detail && <div className="text-[10.5px] text-fg-dim">{p.detail}</div>}
          </div>
        ))}
      </Section>
      <Section title="System">
        {st.data && <>
          <KV k="TerraMind version" v={st.data.software_version} />
          <KV k="Database" v={<span className="break-all text-[10.5px]">{st.data.database.path}</span>} />
          <KV k="Separate from original database" v={st.data.database.separate_from_original ? "yes" : "no"} />
          <KV k="Runs kept in memory" v={`${st.data.run_cache.in_memory.length} of ${st.data.run_cache.size}`} />
          <p className="mt-1 text-[10.5px] text-fg-dim">{st.data.run_cache.note}</p>
        </>}
        <KV k="Globe imagery" v={ION ? "Cesium ion (token set)" : "OpenStreetMap (no Cesium ion token)"} />
        {!ION && <p className="text-[10.5px] text-fg-dim">Optional: put VITE_CESIUM_ION_TOKEN in frontend/.env.local (git-ignored) for satellite imagery and terrain.</p>}
      </Section>
      <Section title="Image pair tool (not satellite analysis)" defaultOpen={false}><ImagePair /></Section>
    </div>
  );
}

function ImagePair() {
  const [a, setA] = useState<File | null>(null);
  const [b, setB] = useState<File | null>(null);
  const [thr, setThr] = useState(0.18);
  const m = useMutation({ mutationFn: () => { const f = new FormData(); f.append("before", a!); f.append("after", b!); f.append("threshold", String(thr));
    return api.postForm<{ warning: string; changed_pct: number; note?: string; before: string; after: string; heatmap: string }>("/tools/image-pair", f); } });
  return (
    <div className="space-y-1.5">
      <p className="text-[11px] text-warn">Compares two ordinary images pixel by pixel. No georeferencing, satellite provenance, index or area.</p>
      <label className="block text-[11px]">Before <input type="file" accept="image/png,image/jpeg" onChange={(e) => setA(e.target.files?.[0] ?? null)} /></label>
      <label className="block text-[11px]">After <input type="file" accept="image/png,image/jpeg" onChange={(e) => setB(e.target.files?.[0] ?? null)} /></label>
      <label className="block text-[11px]">Sensitivity {thr}<input type="range" className="w-full" min={0.05} max={0.5} step={0.01} value={thr} onChange={(e) => setThr(Number(e.target.value))} /></label>
      <Button size="sm" disabled={!a || !b || m.isPending} onClick={() => m.mutate()}>Compare images</Button>
      {m.error && <ErrorNote error={m.error} />}
      {m.data && <div><div className="text-[11.5px]">Changed pixels: <span className="tm-num">{m.data.changed_pct.toFixed(1)} %</span></div>
        <div className="mt-1 grid grid-cols-3 gap-1">{[m.data.before, m.data.after, m.data.heatmap].map((src, i) => <img key={i} src={src} alt={["before", "after", "difference"][i]} className="rounded-sm border border-line" />)}</div>
        <p className="mt-1 text-[10.5px] text-fg-dim">{m.data.warning}</p></div>}
    </div>
  );
}
