"use client";

import {
  ColorType,
  createChart,
  createSeriesMarkers,
  CrosshairMode,
  HistogramSeries,
  LineSeries,
  LineStyle,
  type IChartApi,
  type Time,
} from "lightweight-charts";
import { useEffect, useRef } from "react";

import type { PredictionPoint, PriceBar } from "@/lib/types";

export interface Level {
  price: number;
  kind: "support" | "resistance";
  mentions: number;
}

/**
 * TradingView Lightweight Charts:
 *  pane 0 — actual close, walk-forward predicted close (test block), next-session forecast, S/R price lines
 *  pane 1 — daily engagement-weighted social sentiment (own scale, so no dual axis)
 */
export function PriceChart({
  prices,
  backtest,
  forecast,
  levels,
  sentiment,
  height = 420,
}: {
  prices: PriceBar[];
  backtest: PredictionPoint[];
  forecast: PredictionPoint | null;
  levels: Level[];
  sentiment: { date: string; value: number }[];
  height?: number;
}) {
  const ref = useRef<HTMLDivElement>(null);
  const chartRef = useRef<IChartApi | null>(null);

  useEffect(() => {
    if (!ref.current || prices.length === 0) return;
    const chart = createChart(ref.current, {
      height,
      layout: {
        background: { type: ColorType.Solid, color: "transparent" },
        textColor: "#94a3b8",
        fontSize: 11,
        fontFamily: "var(--font-geist-mono), ui-monospace, monospace",
        panes: { separatorColor: "#1e293b", enableResize: false },
      },
      grid: { vertLines: { color: "#1e293b55" }, horzLines: { color: "#1e293b" } },
      rightPriceScale: { borderColor: "#1e293b" },
      timeScale: { borderColor: "#1e293b", rightOffset: 4 },
      crosshair: { mode: CrosshairMode.Normal },
    });
    chartRef.current = chart;

    // KRW prices run to six figures: show whole units there, cents elsewhere.
    const lastClose = prices[prices.length - 1].close;
    const priceFormat =
      lastClose >= 1000
        ? { type: "price" as const, precision: 0, minMove: 1 }
        : { type: "price" as const, precision: 2, minMove: 0.01 };
    const actual = chart.addSeries(LineSeries, {
      priceFormat,
      color: "#e5e9f0",
      lineWidth: 2,
      title: "Actual",
      priceLineVisible: false,
    });
    actual.setData(prices.map((p) => ({ time: p.date as Time, value: p.close })));

    const firstDate = prices[0].date;
    const predicted = chart.addSeries(LineSeries, {
      priceFormat,
      color: "#338ced",
      lineWidth: 2,
      lineStyle: LineStyle.Dashed,
      title: "Predicted (walk-forward)",
      priceLineVisible: false,
      lastValueVisible: false,
    });
    const bt = backtest
      .filter((b) => b.target_date >= firstDate)
      .map((b) => ({ time: b.target_date as Time, value: b.predicted_close }));
    const dedup = Array.from(new Map(bt.map((x) => [x.time, x])).values()).sort((a, b) =>
      String(a.time).localeCompare(String(b.time)),
    );
    predicted.setData(dedup);

    if (forecast) {
      const fc = chart.addSeries(LineSeries, {
        priceFormat,
        color: "#f59e0b",
        lineWidth: 2,
        lineStyle: LineStyle.Dotted,
        title: "Forecast",
        priceLineVisible: false,
      });
      const last = prices[prices.length - 1];
      fc.setData([
        { time: last.date as Time, value: last.close },
        { time: forecast.target_date as Time, value: forecast.predicted_close },
      ]);
      createSeriesMarkers(fc, [
        { time: forecast.target_date as Time, position: "inBar", color: "#f59e0b", shape: "circle", size: 1 },
      ]);
    }

    for (const lv of levels) {
      actual.createPriceLine({
        price: lv.price,
        color: lv.kind === "support" ? "#10b981aa" : "#ef4444aa",
        lineWidth: 1,
        lineStyle: LineStyle.Dashed,
        axisLabelVisible: true,
        title: `${lv.kind === "support" ? "S" : "R"} ×${lv.mentions}`,
      });
    }

    if (sentiment.length) {
      const hist = chart.addSeries(
        HistogramSeries,
        { priceFormat: { type: "price", precision: 2, minMove: 0.01 }, title: "Sentiment", priceLineVisible: false },
        1,
      );
      hist.setData(
        sentiment.map((s) => ({
          time: s.date as Time,
          value: s.value,
          color: s.value > 0.1 ? "#10b981" : s.value < -0.1 ? "#ef4444" : "#64748b",
        })),
      );
      chart.panes()[1]?.setHeight(90);
    }

    // The time scale is the union of every series' dates (sentiment includes non-trading days, the forecast
    // a future session), so window on that count, not on the number of price bars.
    const bars = new Set<string>([
      ...prices.map((p) => p.date),
      ...dedup.map((d) => String(d.time)),
      ...sentiment.map((s) => s.date),
      ...(forecast ? [forecast.target_date] : []),
    ]).size;
    chart.timeScale().setVisibleLogicalRange({ from: Math.max(0, bars - 130), to: bars + 2 });

    const ro = new ResizeObserver(() => chart.applyOptions({ width: ref.current?.clientWidth ?? 600 }));
    ro.observe(ref.current);
    return () => {
      ro.disconnect();
      chart.remove();
      chartRef.current = null;
    };
  }, [prices, backtest, forecast, levels, sentiment, height]);

  return <div ref={ref} className="w-full" style={{ height }} />;
}
