import React, { useEffect, useRef } from "react";
import * as echarts from "echarts";

interface EChartBoxProps {
  option: echarts.EChartsOption;
  height?: number;
  title: string;
  caption?: string;
}

export const EChartBox: React.FC<EChartBoxProps> = ({ option, height = 310, title, caption }) => {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const instanceRef = useRef<echarts.ECharts | null>(null);

  useEffect(() => {
    const el = containerRef.current;
    if (!el) return;

    const chart = echarts.init(el, undefined, { renderer: "canvas" });
    instanceRef.current = chart;
    chart.setOption(option, true);

    const ro = new ResizeObserver(() => {
      chart.resize();
    });
    ro.observe(el);

    return () => {
      ro.disconnect();
      chart.dispose();
      instanceRef.current = null;
    };
  }, []);

  useEffect(() => {
    if (instanceRef.current) {
      instanceRef.current.setOption(option, true);
    }
  }, [option]);

  return (
    <figure className="chart-figure">
      <div
        ref={containerRef}
        role="img"
        aria-label={title}
        style={{ width: "100%", height }}
      />
      {caption && <figcaption className="chart-caption">{caption}</figcaption>}
    </figure>
  );
};
