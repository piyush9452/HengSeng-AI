"use client";

import { ArrowDown, ArrowUp, ChevronsUpDown, Search } from "lucide-react";
import { useRouter } from "next/navigation";
import { useMemo, useState } from "react";

import { useFilters } from "@/components/filters";
import {
  Card,
  DirectionBadge,
  EmptyState,
  ErrorState,
  NativeSelect,
  PageHeader,
  Score,
  SentimentBar,
  Skeleton,
  Td,
  Th,
} from "@/components/ui";
import { qs, useApi } from "@/lib/api";
import { cn, fmtPct, fmtPrice, MODEL_LABEL } from "@/lib/format";
import type { AssetSnapshot, Meta } from "@/lib/types";

type SortKey =
  | "ticker"
  | "price"
  | "change_pct"
  | "mentions"
  | "overall_sentiment"
  | "news_sentiment"
  | "predicted_return"
  | "confidence";

const COLS: { key: SortKey | null; label: string; align?: "right" }[] = [
  { key: "ticker", label: "Ticker" },
  { key: null, label: "Asset" },
  { key: null, label: "Exch." },
  { key: "price", label: "Price", align: "right" },
  { key: "change_pct", label: "24h chg", align: "right" },
  { key: "mentions", label: "Mentions", align: "right" },
  { key: "overall_sentiment", label: "Sentiment" },
  { key: null, label: "Direction" },
  { key: "news_sentiment", label: "News sent.", align: "right" },
  { key: "predicted_return", label: "AI prediction" },
  { key: "confidence", label: "Confidence", align: "right" },
];

function sortVal(a: AssetSnapshot, k: SortKey): number | string | null {
  if (k === "predicted_return") return a.prediction?.predicted_return ?? null;
  if (k === "confidence") return a.prediction?.confidence ?? null;
  return a[k] as number | string | null;
}

export default function AssetExplorer() {
  const router = useRouter();
  const { exParam, range } = useFilters();
  const [q, setQ] = useState("");
  const [direction, setDirection] = useState("");
  const [prediction, setPrediction] = useState("");
  const [minMentions, setMinMentions] = useState("0");
  const [sort, setSort] = useState<{ key: SortKey; desc: boolean }>({ key: "mentions", desc: true });

  const { data, error, loading, reload } = useApi<{ meta: Meta; data: AssetSnapshot[]; total: number }>(
    `/api/assets${qs({ exchange: exParam, range, direction, prediction, min_mentions: minMentions })}`,
  );

  const rows = useMemo(() => {
    const ql = q.trim().toLowerCase();
    const r = (data?.data ?? []).filter(
      (a) => !ql || a.ticker.toLowerCase().includes(ql) || a.name.toLowerCase().includes(ql) || a.name_local.includes(q.trim()),
    );
    return [...r].sort((a, b) => {
      const va = sortVal(a, sort.key);
      const vb = sortVal(b, sort.key);
      if (va === null) return 1;
      if (vb === null) return -1;
      const c = typeof va === "string" ? va.localeCompare(String(vb)) : va - (vb as number);
      return sort.desc ? -c : c;
    });
  }, [data, q, sort]);

  return (
    <>
      <PageHeader
        title="Asset Intelligence Explorer"
        subtitle="Click any row for the full intelligence dossier. Sentiment −1…+1; predictions are next-session research estimates."
      />
      <Card>
        <div className="flex flex-wrap items-center gap-2 border-b border-line p-3">
          <label className="relative">
            <span className="sr-only">Search assets</span>
            <Search className="pointer-events-none absolute top-1/2 left-2 h-3.5 w-3.5 -translate-y-1/2 text-ink-3" />
            <input
              value={q}
              onChange={(e) => setQ(e.target.value)}
              placeholder="Search ticker or name (騰訊, 삼성…)"
              className="h-7 w-64 rounded-md border border-line bg-panel-2 pr-2 pl-7 text-xs placeholder:text-ink-3 focus:ring-2 focus:ring-accent/50 focus:outline-none"
            />
          </label>
          <NativeSelect
            label="Sentiment direction"
            value={direction}
            onChange={setDirection}
            options={[
              { value: "", label: "All sentiment" },
              { value: "bullish", label: "Bullish" },
              { value: "bearish", label: "Bearish" },
              { value: "neutral", label: "Neutral" },
            ]}
          />
          <NativeSelect
            label="Prediction direction"
            value={prediction}
            onChange={setPrediction}
            options={[
              { value: "", label: "All predictions" },
              { value: "bullish", label: "Predicted up" },
              { value: "bearish", label: "Predicted down" },
              { value: "neutral", label: "Predicted flat" },
            ]}
          />
          <NativeSelect
            label="Minimum mentions"
            value={minMentions}
            onChange={setMinMentions}
            options={[
              { value: "0", label: "Any volume" },
              { value: "10", label: "≥ 10 mentions" },
              { value: "50", label: "≥ 50 mentions" },
              { value: "100", label: "≥ 100 mentions" },
            ]}
          />
          <span className="ml-auto text-[11px] text-ink-3">{rows.length} assets</span>
        </div>
        {error ? (
          <ErrorState message={error.message} onRetry={() => reload()} />
        ) : loading && !data ? (
          <div className="space-y-2 p-3">
            {Array.from({ length: 8 }).map((_, i) => <Skeleton key={i} className="h-8" />)}
          </div>
        ) : rows.length === 0 ? (
          <EmptyState title="No assets match these filters" />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full">
              <thead>
                <tr>
                  {COLS.map((c) => (
                    <Th key={c.label} className={cn(c.align === "right" && "text-right")}>
                      {c.key ? (
                        <button
                          className={cn("inline-flex items-center gap-1 uppercase hover:text-ink", sort.key === c.key && "text-ink")}
                          onClick={() => setSort((s) => ({ key: c.key!, desc: s.key === c.key ? !s.desc : true }))}
                          aria-label={`Sort by ${c.label}`}
                        >
                          {c.label}
                          {sort.key === c.key ? (
                            sort.desc ? <ArrowDown className="h-3 w-3" /> : <ArrowUp className="h-3 w-3" />
                          ) : (
                            <ChevronsUpDown className="h-3 w-3 opacity-40" />
                          )}
                        </button>
                      ) : (
                        c.label
                      )}
                    </Th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {rows.map((a) => (
                  <tr
                    key={a.ticker}
                    onClick={() => router.push(`/assets/${a.ticker}`)}
                    className="cursor-pointer border-t border-line transition-colors hover:bg-raised/50"
                  >
                    <Td className="num font-medium text-ink">{a.ticker}</Td>
                    <Td>
                      <div className="text-ink">{a.name}</div>
                      <div className="text-[10.5px] text-ink-3">{a.name_local} · {a.sector}</div>
                    </Td>
                    <Td className="text-ink-2">{a.exchange}</Td>
                    <Td className="num text-right">
                      {fmtPrice(a.price, a.currency)} <span className="text-[10px] text-ink-3">{a.currency}</span>
                    </Td>
                    <Td className={cn("num text-right", (a.change_pct ?? 0) >= 0 ? "text-bull" : "text-bear")}>
                      {fmtPct(a.change_pct)}
                    </Td>
                    <Td className="num text-right">
                      {a.mentions}
                      {a.mention_change_pct !== null && (
                        <div className="text-[10px] text-ink-3">{fmtPct(a.mention_change_pct, 0)} vs prior</div>
                      )}
                    </Td>
                    <Td>
                      <div className="flex w-28 flex-col gap-1">
                        <Score value={a.overall_sentiment} />
                        <SentimentBar value={a.overall_sentiment} />
                      </div>
                    </Td>
                    <Td>
                      <DirectionBadge direction={a.direction} />
                    </Td>
                    <Td className="text-right">
                      <Score value={a.news_sentiment} />
                      <div className="text-[10px] text-ink-3">{a.news_count} articles</div>
                    </Td>
                    <Td>
                      {a.prediction ? (
                        <div>
                          <div className="flex items-center gap-1.5">
                            <DirectionBadge direction={a.prediction.direction} />
                            <span className="num">{fmtPrice(a.prediction.predicted_close, a.currency)}</span>
                            <span className="num text-ink-3">({fmtPct(a.prediction.predicted_return * 100)})</span>
                          </div>
                          <div className="mt-0.5 text-[10px] text-ink-3">{MODEL_LABEL[a.prediction.model]}</div>
                        </div>
                      ) : (
                        <span className="text-ink-3">—</span>
                      )}
                    </Td>
                    <Td className="num text-right" title="Historical directional hit rate on the test block, shrunk toward 50% for sample size">
                      {a.prediction?.confidence != null ? fmtPct(a.prediction.confidence * 100, 1, false) : "n/a"}
                    </Td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>
      <p className="mt-2 text-[10.5px] text-ink-3">
        Confidence = historical directional hit rate of the selected model on its out-of-sample test block, shrunk toward 50%
        for small samples. “n/a” means the previous-close baseline was selected (it makes no directional call).
      </p>
    </>
  );
}
