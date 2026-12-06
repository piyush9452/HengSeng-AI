"use client";

import {
  Area,
  AreaChart,
  Bar,
  BarChart,
  CartesianGrid,
  Legend,
  Line,
  LineChart,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
  type TooltipContentProps,
} from "recharts";

import { cn, fmtScore, shortTick } from "@/lib/format";

export const C = {
  s1: "#338ced",
  s2: "#e76624",
  s3: "#00a888",
  bull: "#10b981",
  bear: "#ef4444",
  neutral: "#64748b",
  grid: "#1e293b",
  ink3: "#64748b",
  surface: "#111827",
};
// Fixed entity→slot mapping (never by rank): LIHKG=1, Telegram=2, Naver=3.
export const PLATFORM_COLOR: Record<string, string> = { lihkg: C.s1, telegram: C.s2, naver: C.s3 };

type Fmt = (v: number) => string;

export function ChartTooltip({
  active,
  payload,
  label,
  labelFmt,
  valueFmt,
}: Partial<TooltipContentProps<number, string>> & { labelFmt?: (l: string) => string; valueFmt?: Fmt }) {
  if (!active || !payload?.length) return null;
  return (
    <div className="min-w-[150px] rounded-md border border-line-strong bg-[#0b1220]/95 px-3 py-2 text-[11px] shadow-xl backdrop-blur">
      <div className="mb-1.5 text-ink-3">{labelFmt ? labelFmt(String(label)) : String(label)}</div>
      {payload.map((p) => (
        <div key={String(p.dataKey)} className="flex items-center justify-between gap-4 py-0.5">
          <span className="flex items-center gap-1.5 text-ink-2">
            <span className="h-2 w-2 rounded-sm" style={{ background: p.color }} />
            {p.name}
          </span>
          <span className="num text-ink">
            {p.value === null || p.value === undefined ? "—" : valueFmt ? valueFmt(Number(p.value)) : String(p.value)}
          </span>
        </div>
      ))}
    </div>
  );
}

const axis = { stroke: C.grid, tickLine: false, axisLine: false, tick: { fill: "#8391a7", fontSize: 11 } } as const;

export function TimeBars({
  data,
  series,
  height = 220,
  stacked = true,
}: {
  data: Record<string, unknown>[];
  series: { key: string; name: string; color: string }[];
  height?: number;
  stacked?: boolean;
}) {
  return (
    <ResponsiveContainer width="100%" height={height}>
      <BarChart data={data} margin={{ top: 8, right: 8, bottom: 0, left: -18 }} barCategoryGap={2}>
        <CartesianGrid vertical={false} />
        <XAxis dataKey="t" tickFormatter={shortTick} {...axis} minTickGap={24} />
        <YAxis {...axis} allowDecimals={false} />
        <Tooltip
          cursor={{ fill: "#ffffff08" }}
          content={(p) => <ChartTooltip {...(p as TooltipContentProps<number, string>)} labelFmt={shortTick} />}
        />
        {series.length > 1 && <Legend iconType="square" iconSize={8} wrapperStyle={{ fontSize: 11 }} />}
        {series.map((s, i) => (
          <Bar
              isAnimationActive={false}
            key={s.key}
            dataKey={s.key}
            name={s.name}
            stackId={stacked ? "a" : undefined}
            fill={s.color}
            stroke={C.surface}
            strokeWidth={stacked ? 1 : 0}
            radius={!stacked || i === series.length - 1 ? [3, 3, 0, 0] : 0}
            maxBarSize={28}
          />
        ))}
      </BarChart>
    </ResponsiveContainer>
  );
}

export function TimeLines({
  data,
  series,
  height = 220,
  domain,
  valueFmt,
  zeroLine,
  area,
}: {
  data: Record<string, unknown>[];
  series: { key: string; name: string; color: string; dashed?: boolean }[];
  height?: number;
  domain?: [number, number];
  valueFmt?: Fmt;
  zeroLine?: boolean;
  area?: boolean;
}) {
  const Chart = area ? AreaChart : LineChart;
  return (
    <ResponsiveContainer width="100%" height={height}>
      <Chart data={data} margin={{ top: 8, right: 8, bottom: 0, left: -18 }}>
        <CartesianGrid vertical={false} />
        <XAxis dataKey="t" tickFormatter={shortTick} {...axis} minTickGap={24} />
        <YAxis {...axis} domain={domain ?? ["auto", "auto"]} tickFormatter={valueFmt} />
        {zeroLine && <ReferenceLine y={0} stroke="#334155" />}
        <Tooltip
          cursor={{ stroke: "#475569", strokeDasharray: "3 3" }}
          content={(p) => (
            <ChartTooltip {...(p as TooltipContentProps<number, string>)} labelFmt={shortTick} valueFmt={valueFmt} />
          )}
        />
        {series.length > 1 && <Legend iconType="plainline" iconSize={12} wrapperStyle={{ fontSize: 11 }} />}
        {series.map((s) =>
          area ? (
            <Area
              isAnimationActive={false}
              key={s.key}
              type="monotone"
              dataKey={s.key}
              name={s.name}
              stroke={s.color}
              strokeWidth={2}
              fill={s.color}
              fillOpacity={0.08}
              dot={false}
              activeDot={{ r: 4, stroke: C.surface, strokeWidth: 2 }}
              connectNulls
            />
          ) : (
            <Line
              isAnimationActive={false}
              key={s.key}
              type="monotone"
              dataKey={s.key}
              name={s.name}
              stroke={s.color}
              strokeWidth={2}
              strokeDasharray={s.dashed ? "4 3" : undefined}
              dot={false}
              activeDot={{ r: 4, stroke: C.surface, strokeWidth: 2 }}
              connectNulls
            />
          ),
        )}
      </Chart>
    </ResponsiveContainer>
  );
}

/** Horizontal grouped bars on a shared -1..+1 axis (e.g. news vs social per asset). */
export function DivergingBars({
  data,
  series,
  labelKey,
  height,
}: {
  data: Record<string, unknown>[];
  series: { key: string; name: string; color: string }[];
  labelKey: string;
  height?: number;
}) {
  return (
    <ResponsiveContainer width="100%" height={height ?? Math.max(160, data.length * 34 + 40)}>
      <BarChart data={data} layout="vertical" margin={{ top: 4, right: 12, bottom: 0, left: 0 }} barGap={2}>
        <CartesianGrid horizontal={false} />
        <XAxis type="number" domain={[-1, 1]} {...axis} tickFormatter={(v: number) => fmtScore(v)} />
        <YAxis type="category" dataKey={labelKey} {...axis} width={78} tick={{ fill: "#b4c0d0", fontSize: 11 }} />
        <ReferenceLine x={0} stroke="#475569" />
        <Tooltip
          cursor={{ fill: "#ffffff08" }}
          content={(p) => <ChartTooltip {...(p as TooltipContentProps<number, string>)} valueFmt={fmtScore} />}
        />
        <Legend iconType="square" iconSize={8} wrapperStyle={{ fontSize: 11 }} />
        {series.map((s) => (
          <Bar key={s.key} dataKey={s.key} name={s.name} fill={s.color} radius={3} maxBarSize={11} isAnimationActive={false} />
        ))}
      </BarChart>
    </ResponsiveContainer>
  );
}

/** 100% stacked polarity bar with direct labels (counts + share). */
export function PolarityStack({
  rows,
}: {
  rows: { label: string; positive: number; negative: number; neutral: number }[];
}) {
  return (
    <div className="space-y-3">
      {rows.map((r) => {
        const total = r.positive + r.negative + r.neutral || 1;
        const parts = [
          { k: "Positive", v: r.positive, c: "bg-bull", t: "text-bull" },
          { k: "Neutral", v: r.neutral, c: "bg-neutral", t: "text-ink-2" },
          { k: "Negative", v: r.negative, c: "bg-bear", t: "text-bear" },
        ];
        return (
          <div key={r.label}>
            {r.label && (
              <div className="mb-1 flex justify-between text-[11px]">
                <span className="text-ink-2">{r.label}</span>
                <span className="num text-ink-3">{r.positive + r.negative + r.neutral} docs</span>
              </div>
            )}
            <div className="flex h-2.5 gap-[2px] overflow-hidden rounded">
              {parts.map((p) =>
                p.v ? (
                  <div
                    key={p.k}
                    className={cn(p.c, "h-full")}
                    style={{ width: `${(p.v / total) * 100}%` }}
                    title={`${p.k}: ${p.v} (${((p.v / total) * 100).toFixed(0)}%)`}
                  />
                ) : null,
              )}
            </div>
            <div className="mt-1 flex gap-3 text-[10.5px]">
              {parts.map((p) => (
                <span key={p.k} className={p.t}>
                  {p.k} <span className="num">{((p.v / total) * 100).toFixed(0)}%</span>
                </span>
              ))}
            </div>
          </div>
        );
      })}
    </div>
  );
}

/** Diverging colour: red (bearish) ← slate (neutral) → green (bullish). */
export function divergingColor(v: number | null | undefined): string {
  if (v === null || v === undefined) return "transparent";
  const t = Math.max(-1, Math.min(1, v / 0.6)); // saturate at |0.6|
  const mid = [51, 65, 85];
  const end = t >= 0 ? [16, 185, 129] : [239, 68, 68];
  const a = Math.abs(t);
  const c = mid.map((m, i) => Math.round(m + (end[i] - m) * a));
  return `rgb(${c.join(",")})`;
}

export function Heatmap({
  dates,
  tickers,
  cells,
}: {
  dates: string[];
  tickers: string[];
  cells: { ticker: string; date: string; sentiment: number | null; mentions: number }[];
}) {
  const m = new Map(cells.map((c) => [`${c.ticker}|${c.date}`, c]));
  return (
    <div className="overflow-x-auto">
      <table className="w-full border-separate border-spacing-[2px] text-[10.5px]">
        <thead>
          <tr>
            <th className="w-24" />
            {dates.map((d) => (
              <th key={d} className="num px-1 pb-1 font-normal text-ink-3">
                {d.slice(5)}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {tickers.map((t) => (
            <tr key={t}>
              <td className="num pr-2 text-right text-ink-2">{t}</td>
              {dates.map((d) => {
                const c = m.get(`${t}|${d}`);
                const v = c?.sentiment ?? null;
                return (
                  <td
                    key={d}
                    className="num h-7 min-w-[42px] rounded-[3px] text-center text-[10px] text-white/90"
                    style={{ background: v === null ? "#0d1422" : divergingColor(v) }}
                    title={`${t} ${d}: ${v === null ? "no posts" : `${fmtScore(v)} · ${c?.mentions} posts`}`}
                  >
                    {v === null ? <span className="text-ink-3">·</span> : fmtScore(v)}
                  </td>
                );
              })}
            </tr>
          ))}
        </tbody>
      </table>
      <div className="mt-2 flex items-center justify-end gap-2 text-[10px] text-ink-3">
        <span>Bearish</span>
        <div
          className="h-2 w-32 rounded"
          style={{ background: `linear-gradient(90deg, ${divergingColor(-0.6)}, ${divergingColor(0)}, ${divergingColor(0.6)})` }}
        />
        <span>Bullish</span>
        <span className="ml-2">engagement-weighted, daily (UTC)</span>
      </div>
    </div>
  );
}
