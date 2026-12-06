"use client";

import { AlertTriangle, CheckCircle2, FlaskConical, Play, XCircle } from "lucide-react";
import { useEffect, useMemo, useState } from "react";

import { C, TimeLines } from "@/components/charts";
import { useFilters } from "@/components/filters";
import {
  Badge,
  Button,
  Card,
  CardBody,
  CardHeader,
  CardSkeleton,
  DirectionBadge,
  EmptyState,
  ErrorState,
  NativeSelect,
  PageHeader,
  Pager,
  Segmented,
  Skeleton,
  Td,
  Th,
} from "@/components/ui";
import { apiFetch, qs, useApi } from "@/lib/api";
import { cn, fmtDate, fmtNum, fmtPct, MODEL_LABEL } from "@/lib/format";
import type { Envelope, Paged, TestMetrics } from "@/lib/types";

interface Run {
  run_id: number;
  ticker: string;
  name: string;
  exchange: string;
  model: string;
  selected: boolean;
  params: Record<string, number>;
  metrics: { validation: TestMetrics; test: TestMetrics; sentiment_rows: number };
  train: [string, string];
  validation: [string, string];
  test: [string, string];
  n_train: number;
  n_val: number;
  n_test: number;
  feature_importance: Record<string, number>;
  notes: string | null;
  trained_at: string | null;
}
interface Perf {
  comparison: {
    model: string;
    avg_mape: number | null;
    avg_directional_accuracy: number | null;
    avg_mae_skill_vs_baseline: number | null;
    assets_beating_baseline: number;
    times_selected: number;
    assets: number;
  }[];
  runs: Run[];
  methodology: Record<string, string>;
}
interface HistRow {
  id: number;
  ticker: string;
  model: string;
  kind: string;
  as_of_date: string;
  target_date: string;
  base_close: number;
  predicted_close: number;
  predicted_return: number;
  direction: string;
  confidence: number | null;
  actual_close: number | null;
  error: number | null;
  pct_error: number | null;
  direction_correct: boolean | null;
}

const MODEL_COLOR: Record<string, string> = { baseline: C.neutral, random_forest: C.s1, xgboost: C.s2 };
const MODELS = ["baseline", "random_forest", "xgboost"];

export default function PredictionsPage() {
  const { exParam } = useFilters();
  const perf = useApi<Envelope<Perf>>(`/api/models/performance${qs({ exchange: exParam })}`);
  const runs = useMemo(() => perf.data?.data.runs ?? [], [perf.data]);
  const tickers = useMemo(() => Array.from(new Set(runs.map((r) => r.ticker))).sort(), [runs]);
  const [ticker, setTicker] = useState("");
  useEffect(() => {
    if (tickers.length && !tickers.includes(ticker)) setTicker(tickers[0]);
  }, [tickers, ticker]);

  const bt = useApi<Paged<HistRow>>(
    ticker ? `/api/predictions/history${qs({ ticker, kind: "backtest", selected_only: false, page_size: 1000 })}` : null,
  );
  const [kind, setKind] = useState<"backtest" | "forecast">("forecast");
  const [page, setPage] = useState(1);
  useEffect(() => setPage(1), [kind, exParam]);
  const hist = useApi<Paged<HistRow>>(`/api/predictions/history${qs({ exchange: exParam, kind, page, page_size: 15 })}`);
  const [training, setTraining] = useState<string | null>(null);

  const series = useMemo(() => {
    const by = new Map<string, Record<string, number | string>>();
    for (const r of bt.data?.data ?? []) {
      const row = by.get(r.target_date) ?? { t: r.target_date };
      row[r.model] = r.predicted_close;
      if (r.actual_close !== null) row.actual = r.actual_close;
      by.set(r.target_date, row);
    }
    return Array.from(by.values()).sort((a, b) => String(a.t).localeCompare(String(b.t)));
  }, [bt.data]);

  const assetRuns = runs.filter((r) => r.ticker === ticker).sort((a, b) => MODELS.indexOf(a.model) - MODELS.indexOf(b.model));
  const sel = assetRuns.find((r) => r.selected);
  const m = perf.data?.data.methodology;

  const train = async () => {
    try {
      await apiFetch("/api/predictions/train", { method: "POST", body: JSON.stringify({}) });
      setTraining("Training started — results refresh automatically when the run completes.");
    } catch (e) {
      setTraining(e instanceof Error ? e.message : "Failed");
    }
  };

  return (
    <>
      <PageHeader
        title="Prediction & Model Performance"
        subtitle="Next-session close · baseline vs Random Forest vs XGBoost · chronological walk-forward validation"
        right={
          <>
            {training && <span className="text-[11px] text-ink-3">{training}</span>}
            <Button size="sm" variant="primary" onClick={train}>
              <Play className="h-3 w-3" /> Retrain models
            </Button>
          </>
        }
      />

      {m && (
        <Card className="mb-3 grid gap-3 p-4 text-[11.5px] md:grid-cols-[1fr_1fr_1.2fr]">
          <div className="flex gap-2">
            <FlaskConical className="mt-0.5 h-4 w-4 shrink-0 text-accent" />
            <div>
              <div className="font-medium text-ink">Protocol</div>
              <p className="mt-0.5 text-ink-2">{m.target}. {m.splits}.</p>
            </div>
          </div>
          <div>
            <div className="font-medium text-ink">Validation</div>
            <p className="mt-0.5 text-ink-2">{m.validation}. Benchmark: {m.baseline}.</p>
          </div>
          <div className="flex gap-2 rounded border border-warn/25 bg-warn-soft p-2.5 text-warn">
            <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0" />
            <p>
              {m.caveat} Daily equity returns are close to a random walk; failing to beat the previous-close baseline is the
              expected outcome, and is reported as such.
            </p>
          </div>
        </Card>
      )}

      {perf.error ? (
        <Card><ErrorState message={perf.error.message} onRetry={() => perf.reload()} /></Card>
      ) : !perf.data ? (
        <CardSkeleton h="h-32" />
      ) : runs.length === 0 ? (
        <Card><EmptyState title="No trained models yet" hint="Run the pipeline or click Retrain models." /></Card>
      ) : (
        <Card>
          <CardHeader title="Model comparison" subtitle="Averaged over assets in scope · test block only (never used for any choice)" />
          <div className="overflow-x-auto">
            <table className="w-full">
              <thead>
                <tr>
                  <Th>Model</Th>
                  <Th className="text-right">Avg MAPE</Th>
                  <Th className="text-right">Avg directional acc.</Th>
                  <Th className="text-right">Avg MAE skill vs baseline</Th>
                  <Th className="text-right">Assets beating baseline</Th>
                  <Th className="text-right">Selected (by validation)</Th>
                </tr>
              </thead>
              <tbody>
                {[...perf.data.data.comparison]
                  .sort((a, b) => MODELS.indexOf(a.model) - MODELS.indexOf(b.model))
                  .map((c) => (
                    <tr key={c.model} className="border-t border-line">
                      <Td>
                        <span className="flex items-center gap-2">
                          <span className="h-2 w-2 rounded-sm" style={{ background: MODEL_COLOR[c.model] }} />
                          {MODEL_LABEL[c.model]}
                        </span>
                      </Td>
                      <Td className="num text-right">{fmtPct(c.avg_mape, 3, false)}</Td>
                      <Td className="num text-right">
                        {c.avg_directional_accuracy == null ? <span className="text-ink-3">n/a (no call)</span> : fmtPct(c.avg_directional_accuracy * 100, 1, false)}
                      </Td>
                      <Td className={cn("num text-right", (c.avg_mae_skill_vs_baseline ?? 0) > 0 ? "text-bull" : (c.avg_mae_skill_vs_baseline ?? 0) < 0 ? "text-bear" : "")}>
                        {c.model === "baseline" ? "—" : fmtPct((c.avg_mae_skill_vs_baseline ?? 0) * 100, 2)}
                      </Td>
                      <Td className="num text-right">{c.model === "baseline" ? "—" : `${c.assets_beating_baseline} / ${c.assets}`}</Td>
                      <Td className="num text-right">{c.times_selected}</Td>
                    </tr>
                  ))}
              </tbody>
            </table>
          </div>
        </Card>
      )}

      {ticker && (
        <div className="mt-3 grid gap-3 xl:grid-cols-3">
          <Card className="xl:col-span-2">
            <CardHeader
              title="Historical vs predicted price (out-of-sample)"
              subtitle={sel ? `Test block ${fmtDate(sel.test[0])} → ${fmtDate(sel.test[1])} · walk-forward, refit every few sessions` : undefined}
              right={<NativeSelect label="Asset" value={ticker} onChange={setTicker} options={tickers.map((t) => ({ value: t, label: t }))} />}
            />
            <CardBody>
              {bt.loading && !bt.data ? (
                <Skeleton className="h-[300px]" />
              ) : series.length ? (
                <TimeLines
                  data={series}
                  height={300}
                  valueFmt={(v) => fmtNum(v, v > 1000 ? 0 : 2)}
                  series={[
                    { key: "actual", name: "Actual close", color: "#e5e9f0" },
                    ...MODELS.filter((x) => assetRuns.some((r) => r.model === x)).map((x) => ({
                      key: x,
                      name: MODEL_LABEL[x],
                      color: MODEL_COLOR[x],
                      dashed: true,
                    })),
                  ]}
                />
              ) : (
                <EmptyState title="No backtest predictions" />
              )}
            </CardBody>
          </Card>
          <Card>
            <CardHeader title={`${ticker} · metrics`} subtitle="Test block, price space" />
            <CardBody>
              <table className="w-full text-xs">
                <thead>
                  <tr className="text-[10.5px] text-ink-3">
                    <th className="pb-1.5 text-left font-normal">Model</th>
                    <th className="pb-1.5 text-right font-normal">MAE</th>
                    <th className="pb-1.5 text-right font-normal">RMSE</th>
                    <th className="pb-1.5 text-right font-normal">MAPE</th>
                    <th className="pb-1.5 text-right font-normal">Dir.</th>
                  </tr>
                </thead>
                <tbody>
                  {assetRuns.map((r) => (
                    <tr key={r.model} className="border-t border-line">
                      <td className="py-1.5">
                        {MODEL_LABEL[r.model].split(" (")[0]} {r.selected && <Badge tone="accent">sel</Badge>}
                      </td>
                      <td className="num py-1.5 text-right">{fmtNum(r.metrics.test.mae, r.metrics.test.mae > 100 ? 0 : 3)}</td>
                      <td className="num py-1.5 text-right">{fmtNum(r.metrics.test.rmse, r.metrics.test.rmse > 100 ? 0 : 3)}</td>
                      <td className="num py-1.5 text-right">{fmtPct(r.metrics.test.mape, 2, false)}</td>
                      <td className="num py-1.5 text-right">
                        {r.metrics.test.directional_accuracy == null ? "—" : fmtPct(r.metrics.test.directional_accuracy * 100, 0, false)}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
              {sel && (
                <div className="mt-3 space-y-1 text-[10.5px] text-ink-3">
                  <div>Train {fmtDate(sel.train[0])} → {fmtDate(sel.train[1])} ({sel.n_train} sessions)</div>
                  <div>Validation {fmtDate(sel.validation[0])} → {fmtDate(sel.validation[1])} ({sel.n_val})</div>
                  <div>Test {fmtDate(sel.test[0])} → {fmtDate(sel.test[1])} ({sel.n_test})</div>
                </div>
              )}
              {(() => {
                const fi = assetRuns.find((r) => r.model !== "baseline" && Object.keys(r.feature_importance).length);
                if (!fi) return null;
                const entries = Object.entries(fi.feature_importance).slice(0, 8);
                const max = Math.max(...entries.map((e) => e[1]), 1e-9);
                return (
                  <div className="mt-4">
                    <div className="mb-1.5 text-[10.5px] font-medium tracking-wide text-ink-3 uppercase">
                      Feature importance · {MODEL_LABEL[fi.model]}
                    </div>
                    {entries.map(([f, v]) => (
                      <div key={f} className="mb-1 flex items-center gap-2 text-[10.5px]">
                        <span className="num w-28 shrink-0 truncate text-ink-2">{f}</span>
                        <div className="h-1.5 flex-1 rounded bg-raised">
                          <div className="h-1.5 rounded" style={{ width: `${(v / max) * 100}%`, background: MODEL_COLOR[fi.model] }} />
                        </div>
                        <span className="num w-10 text-right text-ink-3">{(v * 100).toFixed(1)}%</span>
                      </div>
                    ))}
                  </div>
                );
              })()}
              {sel?.notes && <p className="mt-3 text-[10.5px] text-ink-3">{sel.notes}</p>}
            </CardBody>
          </Card>
        </div>
      )}

      <Card className="mt-3">
        <CardHeader
          title="Prediction history"
          subtitle={
            kind === "forecast"
              ? "Live next-session forecasts of the selected model; evaluated once the target session closes"
              : "Walk-forward test-block predictions of the currently selected models"
          }
          right={
            <Segmented
              label="Prediction kind"
              value={kind}
              onChange={setKind}
              options={[
                { value: "forecast", label: "Forecasts" },
                { value: "backtest", label: "Backtest" },
              ]}
            />
          }
        />
        {hist.error ? (
          <ErrorState message={hist.error.message} onRetry={() => hist.reload()} />
        ) : !hist.data ? (
          <div className="space-y-2 p-4">{Array.from({ length: 5 }).map((_, i) => <Skeleton key={i} className="h-7" />)}</div>
        ) : hist.data.data.length === 0 ? (
          <EmptyState title="No predictions yet" />
        ) : (
          <div className="overflow-x-auto px-1">
            <table className="w-full">
              <thead>
                <tr>
                  <Th>As of</Th>
                  <Th>Target</Th>
                  <Th>Asset</Th>
                  <Th>Model</Th>
                  <Th className="text-right">Base close</Th>
                  <Th className="text-right">Predicted</Th>
                  <Th className="text-right">Actual</Th>
                  <Th className="text-right">Error</Th>
                  <Th>Direction</Th>
                  <Th className="text-center">Correct?</Th>
                </tr>
              </thead>
              <tbody>
                {hist.data.data.map((r) => (
                  <tr key={r.id} className="border-t border-line">
                    <Td className="num text-ink-2">{r.as_of_date}</Td>
                    <Td className="num">{r.target_date}</Td>
                    <Td className="num">{r.ticker}</Td>
                    <Td className="text-ink-2">{MODEL_LABEL[r.model]}</Td>
                    <Td className="num text-right">{fmtNum(r.base_close, r.base_close > 1000 ? 0 : 2)}</Td>
                    <Td className="num text-right">{fmtNum(r.predicted_close, r.predicted_close > 1000 ? 0 : 2)}</Td>
                    <Td className="num text-right">{r.actual_close == null ? <span className="text-ink-3">pending</span> : fmtNum(r.actual_close, r.actual_close > 1000 ? 0 : 2)}</Td>
                    <Td className="num text-right">{r.pct_error == null ? "—" : fmtPct(r.pct_error, 2)}</Td>
                    <Td><DirectionBadge direction={r.direction} /></Td>
                    <Td className="text-center">
                      {r.direction_correct == null ? (
                        <span className="text-ink-3" title="No directional call or no move">—</span>
                      ) : r.direction_correct ? (
                        <CheckCircle2 className="inline h-3.5 w-3.5 text-bull" aria-label="correct" />
                      ) : (
                        <XCircle className="inline h-3.5 w-3.5 text-bear" aria-label="incorrect" />
                      )}
                    </Td>
                  </tr>
                ))}
              </tbody>
            </table>
            <div className="px-3 pb-3">
              <Pager page={page} pageSize={hist.data.page_size} total={hist.data.total} onPage={setPage} />
            </div>
          </div>
        )}
      </Card>
    </>
  );
}
