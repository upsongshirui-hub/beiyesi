import { BarChart, LineChart, ScatterChart } from "echarts/charts";
import {
  AriaComponent,
  GridComponent,
  MarkLineComponent,
  TooltipComponent,
} from "echarts/components";
import * as echarts from "echarts/core";
import { CanvasRenderer } from "echarts/renderers";
import { useEffect, useRef } from "react";
echarts.use([
  LineChart,
  ScatterChart,
  BarChart,
  GridComponent,
  TooltipComponent,
  MarkLineComponent,
  AriaComponent,
  CanvasRenderer,
]);
export default function ExperimentChart({
  points,
  w,
  b,
  residual = false,
}: {
  points: [number, number][];
  w: number;
  b: number;
  residual?: boolean;
}) {
  const ref = useRef<HTMLDivElement>(null);
  const instance = useRef<echarts.EChartsType | null>(null);
  useEffect(() => {
    if (!ref.current) return;
    const chart = echarts.init(ref.current, undefined, { renderer: "canvas" });
    instance.current = chart;
    const observer = new ResizeObserver(() => chart.resize());
    observer.observe(ref.current);
    return () => {
      observer.disconnect();
      chart.dispose();
      instance.current = null;
    };
  }, []);
  useEffect(() => {
    const residualData = points.flatMap(([x, y]) => [
      [x, y],
      [x, w * x + b],
      [null, null],
    ]);
    instance.current?.setOption(
      {
        animationDuration: 220,
        aria: { enabled: true },
        grid: { top: 35, right: 24, bottom: 45, left: 46 },
        tooltip: {
          trigger: "item",
          backgroundColor: "#fffdf7",
          borderColor: "#d8ddcf",
          textStyle: { color: "#253e32" },
        },
        xAxis: {
          type: "value",
          min: 0,
          max: 6,
          name: "输入 x",
          nameLocation: "middle",
          nameGap: 28,
          axisLine: { lineStyle: { color: "#a1aa9c" } },
          splitLine: { lineStyle: { color: "#e7e9e1", type: "dashed" } },
          axisLabel: { color: "#6b7468" },
        },
        yAxis: {
          type: "value",
          name: residual ? "残差 e" : "观测 / 预测 y",
          min: residual ? undefined : Math.min(0, ...points.map((p) => p[1])),
          max: residual ? undefined : Math.max(9, w * 6 + b),
          splitLine: { lineStyle: { color: "#e7e9e1", type: "dashed" } },
          axisLabel: { color: "#6b7468" },
          nameTextStyle: { color: "#6b7468" },
        },
        series: residual
          ? [
              {
                type: "bar",
                barWidth: 15,
                data: points.map(([x, y]) => ({
                  value: [x, y - (w * x + b)],
                  itemStyle: {
                    color: y - w * x - b >= 0 ? "#50745d" : "#bd8568",
                    borderRadius: [3, 3, 0, 0],
                  },
                })),
                markLine: {
                  symbol: "none",
                  data: [{ yAxis: 0 }],
                  lineStyle: { color: "#9d9f90" },
                },
              },
            ]
          : [
              {
                name: "残差",
                type: "line",
                data: residualData,
                showSymbol: false,
                lineStyle: { color: "#bd9670", width: 1.2, type: "dashed" },
                silent: true,
              },
              {
                name: "拟合直线",
                type: "line",
                data: [
                  [0, b],
                  [6, w * 6 + b],
                ],
                showSymbol: false,
                lineStyle: { color: "#315e49", width: 2.6 },
              },
              {
                name: "观测值",
                type: "scatter",
                data: points,
                symbolSize: 9,
                itemStyle: {
                  color: "#739dae",
                  borderColor: "#fffdf8",
                  borderWidth: 1.5,
                },
              },
            ],
      },
      true,
    );
  }, [points, w, b, residual]);
  return (
    <div
      ref={ref}
      className="shiyan-tubiao"
      role="img"
      aria-label={
        residual
          ? "当前观测的残差柱状图"
          : "观测散点与拟合直线。斜率 " +
            w.toFixed(2) +
            "，截距 " +
            b.toFixed(2)
      }
    />
  );
}
