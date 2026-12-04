import { useMutation } from "@tanstack/react-query";
import { useState } from "react";
import { api } from "@/api/client";
import { GenericBar, GenericLine } from "@/components/charts/charts";
import { Button } from "@/components/ui/button";
import { Field, Select } from "@/components/ui/field";
import { Empty, ErrorNote, Section } from "@/components/ui/section";
import { useStore } from "@/state/store";

interface LcRow { class_value: number; class_name: string; pct: number; area_ha: number }
const YEARS = [2017, 2018, 2019, 2020, 2021, 2022, 2023].map((y) => ({ value: String(y), label: String(y) }));

export function ContextPanel() {
  const { s } = useStore();
  const [ya, setYa] = useState("2018");
  const [yb, setYb] = useState("2023");
  const area = s.area ? { name: s.area.name, geometry: s.area.geometry } : null;
  const lc = useMutation({ mutationFn: () => api.post<{ compositions: Record<string, LcRow[]>; missing_years: number[]; source: string; caveat: string }>("/context/landcover", { area, year_a: Number(ya), year_b: Number(yb) }) });
  const roads = useMutation({ mutationFn: () => api.post<{ series: { timestamp: string; value: number }[]; attribution: { text: string }; caveat: string }>("/context/roads", { area, start: s.start, end: s.end }) });

  const years = lc.data ? Object.keys(lc.data.compositions) : [];
  const classes = lc.data ? Array.from(new Set(years.flatMap((y) => lc.data!.compositions[y].map((r) => r.class_name)))) : [];
  return (
    <div>
      {!s.area && <div className="p-3"><Empty>Select an area first.</Empty></div>}
      <Section title="Land cover (2017–2023)">
        <div className="grid grid-cols-2 gap-2">
          <Field label="Year A"><Select value={ya} onChange={setYa} options={YEARS} /></Field>
          <Field label="Year B"><Select value={yb} onChange={setYb} options={YEARS} /></Field>
        </div>
        <Button size="sm" className="mt-2" disabled={!area || lc.isPending} onClick={() => lc.mutate()}>{lc.isPending ? "Reading land cover…" : "Show land cover"}</Button>
        {lc.error && <div className="mt-1.5"><ErrorNote error={lc.error} /></div>}
        {lc.data && (
          <div className="mt-2">
            <GenericBar title="Land cover share" sub="% of the selected area" horizontal unit="%" categories={classes} height={Math.max(170, 24 * classes.length + 60)}
              series={years.map((y, i) => ({ name: y, data: classes.map((c) => lc.data!.compositions[y].find((r) => r.class_name === c)?.pct ?? null), color: i ? "#c9a96e" : "#6f8fa6" }))} />
            {!!lc.data.missing_years.length && <p className="text-[11px] text-warn">No land-cover image for: {lc.data.missing_years.join(", ")}</p>}
            <p className="mt-1 text-[10.5px] text-fg-dim">{lc.data.source}. {lc.data.caveat}</p>
          </div>
        )}
      </Section>
      <Section title="Mapped roads (OpenStreetMap history)">
        <p className="text-[11px] text-fg-muted">Road length mapped in OpenStreetMap each year, {s.start.slice(0, 4)}–{s.end.slice(0, 4)}.</p>
        <Button size="sm" className="mt-2" disabled={!area || roads.isPending} onClick={() => roads.mutate()}>{roads.isPending ? "Querying ohsome…" : "Show road length"}</Button>
        {roads.error && <div className="mt-1.5"><ErrorNote error={roads.error} /></div>}
        {roads.data && (
          <div className="mt-2">
            <GenericLine title="Mapped road length" sub="OSM highway features inside the area" unit="km" points={roads.data.series.map((p) => [p.timestamp.slice(0, 10), p.value / 1000])} />
            <p className="text-[10.5px] text-fg-dim">{roads.data.caveat}</p>
          </div>
        )}
      </Section>
    </div>
  );
}
