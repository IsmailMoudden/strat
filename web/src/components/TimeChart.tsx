// Thin React wrapper over TradingView lightweight-charts: stacked panes sharing one time axis.
import {
  AreaSeries, CandlestickSeries, ColorType, CrosshairMode, HistogramSeries, LineSeries, LineStyle, createChart,
  type IChartApi, type Time,
} from "lightweight-charts";
import { useEffect, useRef } from "react";

export type TSeries =
  | { type: "line"; data: [string, number][] | { time: string; value: number; color?: string }[]; color: string; title?: string; width?: number; dashed?: boolean; priceLine?: boolean }
  | { type: "area"; data: [string, number][]; color: string; title?: string; negative?: boolean }
  | { type: "histogram"; data: { time: string; value: number; color?: string }[]; color: string; title?: string }
  | { type: "candles"; data: { t: string; open: number; high: number; low: number; close: number }[]; title?: string };

export interface TPane { series: TSeries[]; weight?: number; hlines?: { value: number; color?: string; title?: string }[] }

const asLine = (d: any[]) => d.map((p) => (Array.isArray(p) ? { time: p[0] as Time, value: p[1] } : { ...p, time: p.time as Time }));

export function TimeChart({ panes, digits = 2 }: { panes: TPane[]; digits?: number }) {
  const el = useRef<HTMLDivElement>(null);
  const chart = useRef<IChartApi | null>(null);

  useEffect(() => {
    if (!el.current) return;
    const c = createChart(el.current, {
      autoSize: true,
      layout: { background: { type: ColorType.Solid, color: "transparent" }, textColor: "#6f7883", fontFamily: "JetBrains Mono, monospace", fontSize: 10, panes: { separatorColor: "#222830", separatorHoverColor: "#2c333c" }, attributionLogo: false },
      grid: { vertLines: { color: "#1a1f25" }, horzLines: { color: "#1a1f25" } },
      rightPriceScale: { borderColor: "#222830" },
      timeScale: { borderColor: "#222830", timeVisible: false },
      crosshair: { mode: CrosshairMode.Normal, vertLine: { color: "#6f7883", labelBackgroundColor: "#1b2026" }, horzLine: { color: "#6f7883", labelBackgroundColor: "#1b2026" } },
      localization: { priceFormatter: (v: number) => (Math.abs(v) >= 1e6 ? (v / 1e6).toFixed(2) + "M" : Math.abs(v) >= 1e4 ? (v / 1e3).toFixed(1) + "k" : v.toFixed(digits)) },
    });
    chart.current = c;
    return () => { c.remove(); chart.current = null; };
  }, [digits]);

  useEffect(() => {
    const c = chart.current;
    if (!c) return;
    // reset: remove every series and extra pane
    for (const p of c.panes().slice().reverse()) for (const s of p.getSeries()) c.removeSeries(s);
    panes.forEach((pane, pi) => {
      pane.series.forEach((s) => {
        if (s.type === "line") {
          const ser = c.addSeries(LineSeries, { color: s.color, lineWidth: (s.width ?? 2) as any, lineStyle: s.dashed ? LineStyle.Dashed : LineStyle.Solid, title: s.title ?? "", priceLineVisible: !!s.priceLine, lastValueVisible: s.priceLine ?? true, crosshairMarkerRadius: 3 }, pi);
          ser.setData(asLine(s.data as any[]));
        } else if (s.type === "area") {
          const ser = c.addSeries(AreaSeries, { lineColor: s.color, topColor: s.color + "33", bottomColor: s.color + "00", lineWidth: 2, title: s.title ?? "", priceLineVisible: false, invertFilledArea: !!s.negative }, pi);
          ser.setData(asLine(s.data));
        } else if (s.type === "histogram") {
          const ser = c.addSeries(HistogramSeries, { color: s.color, title: s.title ?? "", priceLineVisible: false }, pi);
          ser.setData(s.data.map((d) => ({ ...d, time: d.time as Time })));
        } else {
          const ser = c.addSeries(CandlestickSeries, { upColor: "#3fb950", downColor: "#f0524f", borderVisible: false, wickUpColor: "#3fb950", wickDownColor: "#f0524f", priceLineVisible: true }, pi);
          ser.setData(s.data.map((b) => ({ time: b.t as Time, open: b.open, high: b.high, low: b.low, close: b.close })));
        }
      });
      const first = c.panes()[pi]?.getSeries()[0];
      pane.hlines?.forEach((h) => first?.createPriceLine({ price: h.value, color: h.color ?? "#2c333c", lineWidth: 1, lineStyle: LineStyle.Solid, axisLabelVisible: false, title: h.title ?? "" }));
    });
    const ps = c.panes();
    while (ps.length > panes.length) { c.removePane(ps.length - 1); ps.pop(); }
    ps.forEach((p, i) => p.setStretchFactor(panes[i]?.weight ?? 1));
    c.timeScale().fitContent();
  }, [panes]);

  return <div ref={el} className="chart" />;
}
