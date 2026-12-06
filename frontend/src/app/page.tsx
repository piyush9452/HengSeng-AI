"use client";

import { Clock, Database, Gauge, MessagesSquare, Newspaper, Scale, Target } from "lucide-react";
import Link from "next/link";

import { C, DivergingBars, PLATFORM_COLOR, PolarityStack, TimeBars, TimeLines } from "@/components/charts";
import { useFilters } from "@/components/filters";
import {
  Card,
  CardBody,
  CardHeader,
  CardSkeleton,
  DirectionBadge,
  EmptyState,
  ErrorState,
  Kpi,
  PageHeader,
  Score,
  SentimentBar,
  Skeleton,
  Td,
  Th,
} from "@/components/ui";
import { qs, useApi } from "@/lib/api";
import { cn, fmtCompact, fmtDateTime, fmtNum, fmtPct, fmtPrice, PLATFORM_LABEL, timeAgo } from "@/lib/format";
import type { Envelope, Overview } from "@/lib/types";

export default function ExecutiveDashboard() {
  const { exParam, range } = useFilters();
  const { data, error, loading, reload } = useApi<Envelope<Overview>>(
    `/api/dashboard/overview${qs({ exchange: exParam, range })}`,
  );
  const o = data?.data;

  if (error) return <Card><ErrorState message={error.message} onRetry={() => reload()} /></Card>;

  const platforms = o
    ? Array.from(new Set(o.timeline.flatMap((r) => Object.keys(r).filter((k) => k.startsWith("src_")))))
        .map((k) => k.slice(4))
        .sort((a, b) => ["lihkg", "telegram", "naver"].indexOf(a) - ["lihkg", "telegram", "naver"].indexOf(b))
    : [];
  const k = o?.kpis;

  return (
    <>
      <PageHeader
        title="Executive Overview"
        subtitle={`Cross-exchange sentiment, coverage and model health · window ${range.toUpperCase()}`}
      />

      <div className="grid grid-cols-2 gap-3 md:grid-cols-4 xl:grid-cols-7">
        {!k ? (
          Array.from({ length: 7 }).map((_, i) => <Skeleton key={i} className="h-[86px]" />)
        ) : (
          <>
            <Kpi label="Assets monitored" value={k.assets_monitored} icon={<Database className="h-3.5 w-3.5" />} sub="HKEX + KRX universe" />
            <Kpi label="Social mentions" value={fmtCompact(k.social_mentions)} icon={<MessagesSquare className="h-3.5 w-3.5" />} sub="ticker-matched posts" />
            <Kpi
              label="Overall sentiment"
              value={<Score value={k.overall_sentiment} />}
              icon={<Gauge className="h-3.5 w-3.5" />}
              sub={<DirectionBadge direction={k.overall_direction} />}
            />
            <Kpi
              label="Bull / bear ratio"
              value={k.bull_bear_ratio === null ? "—" : `${fmtNum(k.bull_bear_ratio, 2)}×`}
              icon={<Scale className="h-3.5 w-3.5" />}
              sub={
                <span>
                  <span className="text-bull">▲ {k.bullish_posts}</span> · <span className="text-bear">▼ {k.bearish_posts}</span> posts
                </span>
              }
            />
            <Kpi label="News analyzed" value={fmtCompact(k.news_articles)} icon={<Newspaper className="h-3.5 w-3.5" />} sub="Exa, deduplicated" />
            <Kpi
              label="Model directional acc."
              value={k.model_directional_accuracy === null ? "—" : fmtPct(k.model_directional_accuracy * 100, 1, false)}
              icon={<Target className="h-3.5 w-3.5" />}
              sub={
                <span title="Mean test-block MAE skill of selected models vs previous-close baseline (positive = better)">
                  MAE vs baseline{" "}
                  <span className={cn("num", (k.model_mae_skill_vs_baseline ?? 0) > 0 ? "text-bull" : "text-ink-2")}>
                    {k.model_mae_skill_vs_baseline === null ? "—" : fmtPct(k.model_mae_skill_vs_baseline * 100, 1)}
                  </span>
                </span>
              }
            />
            <Kpi
              label="Latest ingestion"
              value={<span className="text-[17px]">{timeAgo(k.last_ingestion_at)}</span>}
              icon={<Clock className="h-3.5 w-3.5" />}
              sub={fmtDateTime(k.last_ingestion_at)}
            />
          </>
        )}
      </div>

      <div className="mt-3 grid gap-3 xl:grid-cols-3">
        {loading && !o ? (
          <>
            <div className="xl:col-span-2"><CardSkeleton /></div>
            <CardSkeleton />
          </>
        ) : o ? (
          <>
            <Card className="xl:col-span-2">
              <CardHeader title="Social mentions over time" subtitle="Ticker-matched posts per bucket, by source (UTC)" />
              <CardBody>
                {o.timeline.length ? (
                  <TimeBars
                    data={o.timeline}
                    series={platforms.map((p) => ({ key: `src_${p}`, name: PLATFORM_LABEL[p] ?? p, color: PLATFORM_COLOR[p] ?? C.neutral }))}
                  />
                ) : (
                  <EmptyState title="No social posts in this window" hint="Run the pipeline or widen the date range." />
                )}
              </CardBody>
            </Card>
            <Card>
              <CardHeader title="Sentiment distribution" subtitle="Classified documents by polarity" />
              <CardBody>
                <PolarityStack
                  rows={[
                    { label: "Social posts", ...polarity(o.sentiment_distribution_by_type.social) },
                    { label: "News articles", ...polarity(o.sentiment_distribution_by_type.news) },
                    { label: "All content", ...o.sentiment_distribution },
                  ]}
                />
              </CardBody>
            </Card>
          </>
        ) : null}
      </div>

      {o && (
        <div className="mt-3 grid gap-3 xl:grid-cols-2">
          <Card>
            <CardHeader title="Bullish vs bearish trend" subtitle="Count of positive vs negative social posts per bucket" />
            <CardBody>
              {o.timeline.length ? (
                <TimeLines
                  data={o.timeline}
                  height={Math.max(220, o.news_vs_social.length * 34 + 40)}
                  series={[
                    { key: "bullish", name: "Bullish posts ▲", color: C.bull },
                    { key: "bearish", name: "Bearish posts ▼", color: C.bear, dashed: true },
                  ]}
                />
              ) : (
                <EmptyState title="No data" />
              )}
            </CardBody>
          </Card>
          <Card>
            <CardHeader title="News vs social sentiment" subtitle="Per asset, −1 (bearish) to +1 (bullish)" />
            <CardBody>
              <DivergingBars
                labelKey="ticker"
                data={o.news_vs_social}
                series={[
                  { key: "social", name: "Social (engagement-weighted)", color: C.s1 },
                  { key: "news", name: "News", color: C.s2 },
                ]}
              />
            </CardBody>
          </Card>
        </div>
      )}

      {o && (
        <div className="mt-3 grid gap-3 xl:grid-cols-3">
          <Card>
            <CardHeader title="Exchange sentiment overview" />
            <CardBody className="space-y-3">
              {o.exchanges.map((e) => (
                <div key={e.exchange} className="rounded-md border border-line bg-panel-2 p-3">
                  <div className="flex items-center justify-between">
                    <span className="text-sm font-medium">{e.exchange}</span>
                    <DirectionBadge direction={e.direction} />
                  </div>
                  <SentimentBar value={e.overall_sentiment} className="mt-2.5" />
                  <div className="mt-2.5 grid grid-cols-4 gap-2 text-[11px]">
                    <Metric label="Overall" value={<Score value={e.overall_sentiment} />} />
                    <Metric label="Social EW" value={<Score value={e.engagement_weighted_sentiment} />} />
                    <Metric label="News" value={<Score value={e.news_sentiment} />} />
                    <Metric label="Mentions" value={<span className="num">{e.mentions}</span>} />
                  </div>
                </div>
              ))}
            </CardBody>
          </Card>
          <Card className="xl:col-span-2">
            <CardHeader
              title="Assets at a glance"
              subtitle="Sorted by mention volume"
              right={<Link href="/assets" className="text-[11px] text-accent hover:underline">Open explorer →</Link>}
            />
            <div className="max-h-[330px] overflow-auto">
              <table className="w-full">
                <thead>
                  <tr>
                    <Th>Asset</Th>
                    <Th className="text-right">Last</Th>
                    <Th className="text-right">Chg</Th>
                    <Th className="text-right">Mentions</Th>
                    <Th>Sentiment</Th>
                    <Th>AI next session</Th>
                  </tr>
                </thead>
                <tbody>
                  {[...o.assets].sort((a, b) => b.mentions - a.mentions).map((a) => (
                    <tr key={a.ticker} className="border-t border-line hover:bg-raised/40">
                      <Td>
                        <Link href={`/assets/${a.ticker}`} className="hover:text-accent">
                          <span className="num font-medium">{a.ticker}</span>{" "}
                          <span className="text-ink-3">{a.name}</span>
                        </Link>
                      </Td>
                      <Td className="num text-right">{fmtPrice(a.price, a.currency)}</Td>
                      <Td className={cn("num text-right", (a.change_pct ?? 0) >= 0 ? "text-bull" : "text-bear")}>
                        {fmtPct(a.change_pct)}
                      </Td>
                      <Td className="num text-right">{a.mentions}</Td>
                      <Td>
                        <div className="flex items-center gap-2">
                          <Score value={a.overall_sentiment} className="w-10" />
                          <DirectionBadge direction={a.direction} />
                        </div>
                      </Td>
                      <Td>
                        {a.prediction ? (
                          <span className="flex items-center gap-2">
                            <DirectionBadge direction={a.prediction.direction} />
                            <span className="num text-ink-2">{fmtPct(a.prediction.predicted_return * 100)}</span>
                          </span>
                        ) : (
                          <span className="text-ink-3">not trained</span>
                        )}
                      </Td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </Card>
        </div>
      )}
    </>
  );
}

function polarity(d: Record<string, number> | undefined) {
  return { positive: d?.positive ?? 0, negative: d?.negative ?? 0, neutral: d?.neutral ?? 0 };
}

function Metric({ label, value }: { label: string; value: React.ReactNode }) {
  return (
    <div>
      <div className="text-[10px] text-ink-3">{label}</div>
      <div className="mt-0.5">{value}</div>
    </div>
  );
}
