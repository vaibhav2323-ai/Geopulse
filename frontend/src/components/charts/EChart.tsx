import { useEffect, useRef } from "react";
import * as echarts from "echarts/core";
import { BarChart, LineChart, PieChart, ScatterChart, CustomChart } from "echarts/charts";
import { DataZoomComponent, GridComponent, LegendComponent, MarkLineComponent, TitleComponent, TooltipComponent } from "echarts/components";
import { CanvasRenderer } from "echarts/renderers";
import type { EChartsCoreOption } from "echarts/core";

echarts.use([BarChart, LineChart, PieChart, ScatterChart, CustomChart, GridComponent, LegendComponent, TitleComponent, TooltipComponent,
  DataZoomComponent, MarkLineComponent, CanvasRenderer]);

export const AXIS = {
  axisLine: { lineStyle: { color: "#3a4047" } }, axisTick: { lineStyle: { color: "#3a4047" } },
  axisLabel: { color: "#9aa1a9", fontSize: 10.5, hideOverlap: true }, splitLine: { lineStyle: { color: "#23272c" } },
  nameTextStyle: { color: "#9aa1a9", fontSize: 10.5 },
};
export const TOOLTIP = { backgroundColor: "#23272c", borderColor: "#3a4047", textStyle: { color: "#d9dce0", fontSize: 11.5 }, confine: true };
export const TITLE = (text: string, sub?: string) => ({ text, subtext: sub, left: 0, top: 0, textStyle: { color: "#d9dce0", fontSize: 12, fontWeight: 600 },
  subtextStyle: { color: "#6c737b", fontSize: 10.5 } });

/** Minimal ECharts wrapper: canvas renderer, resizes with its container, disposes on unmount. */
export function EChart({ option, height = 200, onClick, testId }: { option: EChartsCoreOption; height?: number; onClick?: (p: any) => void; testId?: string }) {
  const el = useRef<HTMLDivElement>(null);
  const chart = useRef<echarts.ECharts | null>(null);
  useEffect(() => {
    if (!el.current) return;
    chart.current = echarts.init(el.current, undefined, { renderer: "canvas" });
    const ro = new ResizeObserver(() => chart.current?.resize());
    ro.observe(el.current);
    return () => { ro.disconnect(); chart.current?.dispose(); chart.current = null; };
  }, []);
  useEffect(() => { chart.current?.setOption({ animation: false, textStyle: { fontFamily: "inherit" }, ...option }, true); }, [option]);
  useEffect(() => {
    if (!chart.current || !onClick) return;
    chart.current.on("click", onClick);
    return () => { chart.current?.off("click", onClick); };
  }, [onClick]);
  return <div ref={el} style={{ height }} className="w-full" data-testid={testId} />;
}
