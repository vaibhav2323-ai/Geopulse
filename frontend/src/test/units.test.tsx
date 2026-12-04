import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type { ColumnDef } from "@tanstack/react-table";
import type { IndexDef, Legends } from "@/api/types";
import { MapLegend } from "@/components/map/Legend";
import { DataTable } from "@/components/table/DataTable";
import { bboxPolygon, geometryBbox, geometryFromGeoJSON } from "@/lib/geo";
import { fmtDate, fmtNum } from "@/lib/utils";
import { compareParams, initialState, searchInputsKey } from "@/state/store";

const legends: Legends = {
  category_colours: { vegetation_loss_signal: "#b2182b" }, palettes: { P: { decrease: "#aa0000", increase: "#00aa00", moderate: "#cccc00", unchanged: "#888888", not_comparable: "#333333" } },
  default_palette: "P", intensity_stops: ["#000000", "#ffffff"], difference_stops: ["#ff0000", "#ffffff", "#00ff00"], tips: {}, signal_labels: {},
  class_names: { decrease: "Decreased", increase: "Increased", moderate: "Moderate change", unchanged: "Stable", not_comparable: "No data" },
};
const ndvi = { key: "ndvi", label: "Vegetation Health (NDVI)", decrease_label: "less vegetation", increase_label: "more vegetation", help: {}, display: { min: -0.2, max: 0.9, stops: ["#a50026", "#006837"], colormap: "RdYlGn", unit: "" } } as unknown as IndexDef;

describe("formatting", () => {
  it("formats UTC dates and missing numbers", () => {
    expect(fmtDate("2026-01-08")).toBe("08 Jan 2026");
    expect(fmtNum(null)).toBe("–");
    expect(fmtNum(1.234, 1, " ha")).toContain("1.2");
  });
});

describe("geometry helpers", () => {
  it("bbox round-trips and GeoJSON features are accepted", () => {
    const g = bboxPolygon([73.75, 18.63, 73.8, 18.68]);
    expect(geometryBbox(g)).toEqual([73.75, 18.63, 73.8, 18.68]);
    expect(geometryFromGeoJSON({ type: "FeatureCollection", features: [{ type: "Feature", geometry: g }] })).toEqual(g);
    expect(() => geometryFromGeoJSON({ type: "Point", coordinates: [0, 0] })).toThrow();
  });
});

describe("store guards", () => {
  it("search key changes with inputs and moderate is dropped when ≥ threshold", () => {
    const area = { name: "A", geometry: bboxPolygon([0, 0, 1, 1]), bbox: [0, 0, 1, 1] as [number, number, number, number], source: "bbox" as const, analysed: false };
    const k1 = searchInputsKey({ ...initialState, area });
    expect(searchInputsKey({ ...initialState, area, maxCloud: 50 })).not.toBe(k1);
    const p = compareParams({ ...initialState, cmpA: "2023-01-01", cmpB: "2024-01-01", cmpIndex: "ndvi", cmpThreshold: 0.2, moderate: 0.3 });
    expect(p?.moderate).toBeNull();
  });
});

describe("legend", () => {
  it("uses backend palette colours and labels only", () => {
    render(<MapLegend base="none" overlay="classes" index="ndvi" legends={legends} indices={[ndvi]} palette="P" threshold={0.2} moderate={0.1} showUnchanged={false} />);
    expect(screen.getByText("Decreased")).toBeInTheDocument();
    expect(screen.getByText("Moderate change")).toBeInTheDocument();
    const swatches = Array.from(document.querySelectorAll("[data-testid=map-legend] span[style]")).map((e) => (e as HTMLElement).style.background);
    expect(swatches).toContain("rgb(170, 0, 0)");
  });
  it("renders nothing without a visible layer", () => {
    const { container } = render(<MapLegend base="none" overlay="none" index="ndvi" legends={legends} indices={[ndvi]} palette="P" threshold={0.2} moderate={null} showUnchanged={false} />);
    expect(container.innerHTML).toBe("");
  });
});

describe("data table", () => {
  const rows = [{ d: "2024-01-01", v: 3 }, { d: "2023-01-01", v: 10 }, { d: "2025-01-01", v: 1 }];
  const cols: ColumnDef<(typeof rows)[number], any>[] = [{ accessorKey: "d", header: "Date" }, { accessorKey: "v", header: "Value" }];
  it("sorts and filters", () => {
    render(<DataTable data={rows} columns={cols} />);
    fireEvent.click(screen.getByText("Value"));
    const first = () => document.querySelector("tbody tr td")!.textContent;
    expect(first()).toBe("2023-01-01"); // numbers sort largest first on the first click
    fireEvent.click(screen.getByText("Value"));
    expect(first()).toBe("2025-01-01");
    fireEvent.change(screen.getByLabelText("Filter table"), { target: { value: "2023" } });
    expect(document.querySelectorAll("tbody tr").length).toBe(1);
  });
});
