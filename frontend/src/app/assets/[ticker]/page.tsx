"use client";

import { AlertTriangle, ArrowLeft, Bot, Crosshair, ShieldAlert } from "lucide-react";
import Link from "next/link";
import { use, useMemo } from "react";

import { C, TimeLines } from "@/components/charts";
import { EvidenceList, NewsItem, PostCard } from "@/components/evidence";
import { PriceChart, type Level } from "@/components/price-chart";
import {
  AiTag,
  Badge,
  Card,
  CardBody,
  CardHeader,
  CardSkeleton,
  DirectionBadge,
  EmptyState,
  ErrorState,
  Score,
  SentimentBar,
  Skeleton,
} from "@/components/ui";
import { qs, useApi } from "@/lib/api";
import { cn, fmtDate, fmtDateTime, fmtPct, fmtPrice, MODEL_LABEL, PLATFORM_LABEL } from "@/lib/format";
import type {
  AssetDetail,
  AssetPredictions,
  Envelope,
  NewsArticle,
  Paged,
  PriceBar,
  Signal,
  SocialPost,
} from "@/lib/types";

interface SentimentPayload {
  timeline: { t: string; social: number | null; engagement_weighted: number | null; news_sentiment: number | null; mentions: number }[];
  by_source: { platform: string; count: number; sentiment: number }[];
  models_used: Record<string, number>;
}

export default function AssetDetailPage({ params }: { params: Promise<{ ticker: string }> }) {
  const { ticker: raw } = use(params);
  const ticker = decodeURIComponent(raw).toUpperCase();
  const detail = useApi<Envelope<AssetDetail>>(`/api/assets/${ticker}`);
  const sentiment = useApi<Envelope<SentimentPayload>>(`/api/assets/${ticker}/sentiment?range=10d`);
  const preds = useApi<Envelope<AssetPredictions | null>>(`/api/assets/${ticker}/predictions`);
  const prices = useApi<Envelope<PriceBar[]>>(`/api/assets/${ticker}/prices?days=400`);
  const posts = useApi<Paged<SocialPost>>(`/api/social/posts${qs({ ticker, sort: "engagement", page_size: 8 })}`);
  const news = useApi<Paged<NewsArticle>>(`/api/assets/${ticker}/news?page_size=8`);

  const a = detail.data?.data;
  const p = preds.data?.data ?? null;

  const levels: Level[] = useMemo(() => {
    const out: Level[] = [];
    for (const kind of ["support", "resistance"] as const)
      for (const s of (a?.signals[kind] ?? []).slice(0, 3))
        if (s.value !== null) out.push({ price: s.value, kind, mentions: Number(s.attributes.mentions ?? 1) });
    return out;
  }, [a]);

  const dailySent = useMemo(() => {
    const m = new Map<string, number>();
    for (const r of sentiment.data?.data.timeline ?? [])
      if (r.engagement_weighted !== null) m.set(r.t.slice(0, 10), r.engagement_weighted);
    return Array.from(m, ([date, value]) => ({ date, value }));
  }, [sentiment.data]);

  if (detail.error)
    return (
      <Card>
        <ErrorState message={detail.error.message} onRetry={() => detail.reload()} />
      </Card>
    );
  if (!a)
    return (
      <div className="space-y-3">
        <Skeleton className="h-16" />
        <div className="grid gap-3 lg:grid-cols-3">
          <CardSkeleton />
          <CardSkeleton />
          <CardSkeleton />
        </div>
        <CardSkeleton h="h-96" />
      </div>
    );

  const fc = p?.latest_forecast;
  const sig = a.signals;
  const summary = sig.summary?.[0];
  const extractorIsLlm = (a.extractor ?? "").startsWith("llm");

  return (
    <>
      <Link href="/assets" className="mb-3 inline-flex items-center gap-1 text-[11px] text-ink-3 hover:text-ink">
        <ArrowLeft className="h-3 w-3" /> Asset explorer
      </Link>

      {/* ---------------------------------------------------------- Overview */}
      <Card className="mb-3 flex flex-wrap items-center gap-x-8 gap-y-3 px-5 py-4">
        <div>
          <div className="flex items-center gap-2">
            <h1 className="num text-xl font-semibold tracking-tight">{a.ticker}</h1>
            <Badge>{a.exchange}</Badge>
            <DirectionBadge direction={a.direction} />
          </div>
          <div className="mt-0.5 text-sm text-ink-2">
            {a.name} <span className="text-ink-3">· {a.name_local} · {a.sector}</span>
          </div>
        </div>
        <div>
          <div className="text-[10.5px] text-ink-3">Last close ({a.currency})</div>
          <div className="num text-2xl font-semibold">{fmtPrice(a.price, a.currency)}</div>
        </div>
        <div>
          <div className="text-[10.5px] text-ink-3">Session change</div>
          <div className={cn("num text-lg font-medium", (a.change_pct ?? 0) >= 0 ? "text-bull" : "text-bear")}>
            {(a.change_pct ?? 0) >= 0 ? "▲" : "▼"} {fmtPct(a.change_pct)}
          </div>
        </div>
        <div>
          <div className="text-[10.5px] text-ink-3">Market timestamp</div>
          <div className="text-sm text-ink-2">
            {fmtDate(a.price_date)} close <span className="text-ink-3">({a.close_time_utc} UTC)</span>
          </div>
        </div>
        <div className="ml-auto max-w-xs text-[10.5px] text-ink-3">
          Daily bars from {prices.data ? "the configured market-data provider" : "…"}. Prices are end-of-day, not real-time.
        </div>
      </Card>

      <div className="grid gap-3 lg:grid-cols-3">
        {/* ------------------------------------------------ Sentiment block */}
        <Card>
          <CardHeader title="Sentiment intelligence" subtitle="Last 10 days · −1 bearish … +1 bullish" />
          <CardBody>
            <div className="flex items-end justify-between">
              <div>
                <div className="text-[10.5px] text-ink-3">Overall score</div>
                <Score value={a.overall_sentiment} className="text-3xl font-semibold" />
              </div>
              <DirectionBadge direction={a.direction} className="text-xs" />
            </div>
            <SentimentBar value={a.overall_sentiment} className="mt-3" />
            <dl className="mt-4 grid grid-cols-2 gap-x-4 gap-y-2.5 text-xs">
              <Row k="Social (mean)" v={<Score value={a.social_sentiment} />} />
              <Row k="Engagement-weighted" v={<Score value={a.engagement_weighted_sentiment} />} />
              <Row k="News" v={<Score value={a.news_sentiment} />} />
              <Row k="Momentum (2nd vs 1st half)" v={<Score value={a.sentiment_momentum} />} />
              <Row k="Mentions" v={<span className="num">{a.mentions}</span>} />
              <Row k="News articles" v={<span className="num">{a.news_count}</span>} />
              <Row
                k="Bull / bear / neutral"
                v={
                  <span className="num">
                    <span className="text-bull">{a.bullish}</span> / <span className="text-bear">{a.bearish}</span> / {a.neutral}
                  </span>
                }
              />
              <Row k="Social − news divergence" v={<Score value={a.divergence} />} />
            </dl>
            {sentiment.data && (
              <div className="mt-3 text-[10.5px] text-ink-3">
                Models: {Object.entries(sentiment.data.data.models_used).map(([m, n]) => `${m} (${n})`).join(", ") || "—"}
              </div>
            )}
          </CardBody>
        </Card>

        {/* ------------------------------------------------ Prediction block */}
        <Card className="relative overflow-hidden">
          <CardHeader
            title="Next-session price prediction"
            subtitle="Target: Close(t+1)"
            right={<Badge tone="warn"><ShieldAlert className="h-3 w-3" /> Estimate</Badge>}
          />
          <CardBody>
            {preds.loading && !p ? (
              <Skeleton className="h-48" />
            ) : !p || !fc ? (
              <EmptyState title="No model trained yet" hint="Run the pipeline (Refresh data) to train models." />
            ) : (
              <>
                <div className="grid grid-cols-2 gap-3">
                  <div>
                    <div className="text-[10.5px] text-ink-3">Current ({fmtDate(fc.as_of_date)})</div>
                    <div className="num text-xl font-semibold">{fmtPrice(fc.base_close, a.currency)}</div>
                  </div>
                  <div>
                    <div className="text-[10.5px] text-ink-3">Predicted ({fmtDate(fc.target_date)})</div>
                    <div className="num text-xl font-semibold text-warn">{fmtPrice(fc.predicted_close, a.currency)}</div>
                  </div>
                </div>
                <div className="mt-3 flex items-center gap-2">
                  <DirectionBadge direction={fc.direction} />
                  <span className="num text-sm">{fmtPct(fc.predicted_return * 100, 2)}</span>
                  <span className="text-[10.5px] text-ink-3">expected change</span>
                </div>
                <dl className="mt-4 grid grid-cols-2 gap-x-4 gap-y-2.5 text-xs">
                  <Row k="Model" v={MODEL_LABEL[p.selected_model]} />
                  <Row
                    k="Confidence (hit rate)"
                    v={fc.confidence != null ? <span className="num">{fmtPct(fc.confidence * 100, 1, false)}</span> : "n/a"}
                  />
                  <Row k="Prediction timestamp" v={fmtDateTime(fc.created_at)} />
                  <Row
                    k="Test MAE skill vs baseline"
                    v={(() => {
                      const s = p.models.find((m) => m.selected)?.metrics.test.mae_skill_vs_baseline;
                      return s == null ? "—" : <span className={cn("num", s > 0 ? "text-bull" : "text-ink-2")}>{fmtPct(s * 100, 1)}</span>;
                    })()}
                  />
                </dl>
                <div className="mt-3 space-y-1 border-t border-line pt-3">
                  <div className="text-[10.5px] text-ink-3">All model forecasts</div>
                  {Object.entries(p.forecasts_by_model).map(([m, f]) =>
                    f ? (
                      <div key={m} className="flex items-center justify-between text-[11px]">
                        <span className={cn("text-ink-2", m === p.selected_model && "font-medium text-ink")}>
                          {MODEL_LABEL[m]} {m === p.selected_model && <Badge tone="accent">selected</Badge>}
                        </span>
                        <span className="num">
                          {fmtPrice(f.predicted_close, a.currency)} <span className="text-ink-3">({fmtPct(f.predicted_return * 100)})</span>
                        </span>
                      </div>
                    ) : null,
                  )}
                </div>
                <p className="mt-3 flex gap-1.5 rounded border border-warn/25 bg-warn-soft p-2 text-[10.5px] text-warn">
                  <AlertTriangle className="mt-px h-3 w-3 shrink-0" />
                  Statistical estimate from historical patterns. Not a guaranteed outcome or financial advice. Model chosen on
                  validation data; see Predictions for full out-of-sample evaluation.
                </p>
              </>
            )}
          </CardBody>
        </Card>

        {/* ------------------------------------------------ Trading intel */}
        <Card>
          <CardHeader
            title="Trading intelligence"
            subtitle="Extracted from cited posts & articles"
            right={extractorIsLlm ? <AiTag label="LLM-extracted" /> : <Badge title="Deterministic multilingual pattern extractor">Rule-based</Badge>}
          />
          <CardBody>
            {summary ? (
              <>
                <div className="flex items-center gap-2 text-[10.5px] text-ink-3">
                  <Bot className="h-3 w-3" /> Suggested direction <DirectionBadge direction={sig.direction?.[0]?.text} />
                </div>
                <p className="mt-2 text-[12px] leading-relaxed text-ink-2">{summary.text}</p>
                <LevelTable title="Support levels" items={sig.support ?? []} tone="bull" currency={a.currency} />
                <LevelTable title="Resistance levels" items={sig.resistance ?? []} tone="bear" currency={a.currency} />
                <p className="mt-2 text-[10px] text-ink-3">
                  Levels are only those literally written in a cited source; values not found verbatim in evidence are rejected.
                  Distance is relative to last close.
                </p>
              </>
            ) : (
              <EmptyState title="No extracted intelligence" hint="Requires social or news content for this asset." />
            )}
          </CardBody>
        </Card>
      </div>

      {/* ---------------------------------------------------------- Chart */}
      <Card className="mt-3">
        <CardHeader
          title="Price, predictions & sentiment"
          subtitle="Daily close · walk-forward predicted close on the test block · next-session forecast · extracted S/R · sentiment pane"
          right={
            <div className="flex flex-wrap items-center gap-3 text-[10.5px] text-ink-2">
              <LegendSwatch color="#e5e9f0" label="Actual close" />
              <LegendSwatch color={C.s1} label="Predicted (backtest)" dashed />
              <LegendSwatch color="#f59e0b" label="Forecast" dashed />
              <LegendSwatch color={C.bull} label="Support" dashed />
              <LegendSwatch color={C.bear} label="Resistance" dashed />
            </div>
          }
        />
        <CardBody>
          {prices.data?.data.length ? (
            <PriceChart
              prices={prices.data.data}
              backtest={p?.backtest ?? []}
              forecast={fc ?? null}
              levels={levels}
              sentiment={dailySent}
            />
          ) : prices.loading ? (
            <Skeleton className="h-[420px]" />
          ) : (
            <EmptyState title="No price history" hint="The market-data stage has not stored prices for this asset." />
          )}
        </CardBody>
      </Card>

      <div className="mt-3 grid gap-3 lg:grid-cols-2">
        <Card>
          <CardHeader title="Bullish arguments" subtitle="Highest-weighted positive evidence" />
          <CardBody className="space-y-2.5">
            <Args items={sig.bullish_argument ?? []} tone="bull" />
          </CardBody>
        </Card>
        <Card>
          <CardHeader title="Bearish arguments" subtitle="Highest-weighted negative evidence" />
          <CardBody className="space-y-2.5">
            <Args items={sig.bearish_argument ?? []} tone="bear" />
          </CardBody>
        </Card>
      </div>

      <div className="mt-3 grid gap-3 lg:grid-cols-3">
        <Card>
          <CardHeader title="Extracted trading positions" subtitle="Stances authors state explicitly" right={<Crosshair className="h-3.5 w-3.5 text-ink-3" />} />
          <CardBody className="max-h-[420px] space-y-2 overflow-auto">
            {(sig.position ?? []).length === 0 ? (
              <EmptyState title="No explicit positions found" />
            ) : (
              (sig.position ?? []).map((s) => (
                <div key={s.id} className="rounded border border-line bg-panel-2 p-2.5">
                  <div className="flex items-center gap-2 text-[11px]">
                    <Badge tone={s.text === "long" ? "bull" : s.text === "short" ? "bear" : "neutral"} className="uppercase">
                      {s.text}
                    </Badge>
                    {s.attributes.target != null && <span className="num text-ink-2">target {fmtPrice(Number(s.attributes.target), a.currency)}</span>}
                    {s.attributes.stop != null && <span className="num text-ink-2">stop {fmtPrice(Number(s.attributes.stop), a.currency)}</span>}
                  </div>
                  {s.evidence[0]?.quote && <p className="mt-1.5 line-clamp-2 text-[11.5px] text-ink-2">“{s.evidence[0].quote}”</p>}
                  <EvidenceList evidence={s.evidence} label="source" />
                </div>
              ))
            )}
          </CardBody>
        </Card>
        <Card className="lg:col-span-2">
          <CardHeader title="Sentiment trend" subtitle="Daily social (EW) vs news sentiment" />
          <CardBody>
            {sentiment.data?.data.timeline.length ? (
              <TimeLines
                data={sentiment.data.data.timeline}
                height={200}
                domain={[-1, 1]}
                zeroLine
                valueFmt={(v) => (v > 0 ? `+${v.toFixed(2)}` : v.toFixed(2))}
                series={[
                  { key: "engagement_weighted", name: "Social (engagement-weighted)", color: C.s1 },
                  { key: "news_sentiment", name: "News", color: C.s2, dashed: true },
                ]}
              />
            ) : (
              <EmptyState title="No sentiment data in window" />
            )}
            <div className="mt-3 flex flex-wrap gap-2">
              {(sentiment.data?.data.by_source ?? []).map((s) => (
                <div key={s.platform} className="rounded border border-line bg-panel-2 px-2.5 py-1.5 text-[11px]">
                  <span className="text-ink-2">{PLATFORM_LABEL[s.platform] ?? s.platform}</span>{" "}
                  <Score value={s.sentiment} /> <span className="text-ink-3">· {s.count}</span>
                </div>
              ))}
            </div>
          </CardBody>
        </Card>
      </div>

      <div className="mt-3 grid gap-3 lg:grid-cols-2">
        <Card>
          <CardHeader title="Social evidence" subtitle="Highest-engagement posts (untrusted third-party content)" />
          <CardBody className="space-y-2">
            {posts.data?.data.length ? (
              posts.data.data.map((x) => <PostCard key={x.id} p={x} />)
            ) : posts.loading ? (
              <Skeleton className="h-40" />
            ) : (
              <EmptyState title="No social posts for this asset" />
            )}
          </CardBody>
        </Card>
        <Card>
          <CardHeader title="News evidence" subtitle="Original headlines; AI summaries are labelled" />
          <CardBody className="space-y-2">
            {news.data?.data.length ? (
              news.data.data.map((n) => <NewsItem key={n.id} n={n} />)
            ) : news.loading ? (
              <Skeleton className="h-40" />
            ) : (
              <EmptyState title="No news for this asset" />
            )}
          </CardBody>
        </Card>
      </div>
    </>
  );
}

function Row({ k, v }: { k: string; v: React.ReactNode }) {
  return (
    <div>
      <dt className="text-[10.5px] text-ink-3">{k}</dt>
      <dd className="mt-0.5 text-ink">{v}</dd>
    </div>
  );
}

function LegendSwatch({ color, label, dashed }: { color: string; label: string; dashed?: boolean }) {
  return (
    <span className="flex items-center gap-1.5">
      <span className="h-0 w-4 border-t-2" style={{ borderColor: color, borderStyle: dashed ? "dashed" : "solid" }} />
      {label}
    </span>
  );
}

function LevelTable({ title, items, tone, currency }: { title: string; items: Signal[]; tone: "bull" | "bear"; currency: string }) {
  return (
    <div className="mt-4">
      <div className="mb-1.5 text-[10.5px] font-medium tracking-wide text-ink-3 uppercase">{title}</div>
      {items.length === 0 ? (
        <div className="text-[11px] text-ink-3">None stated in sources.</div>
      ) : (
        <ul className="space-y-1.5">
          {items.slice(0, 4).map((s) => (
            <li key={s.id}>
              <div className="flex items-center justify-between text-xs">
                <span className={cn("num font-medium", tone === "bull" ? "text-bull" : "text-bear")}>{fmtPrice(s.value, currency)}</span>
                <span className="num text-[10.5px] text-ink-3">
                  {fmtPct(Number(s.attributes.distance_pct ?? 0), 1)} · {String(s.attributes.mentions)} mention
                  {Number(s.attributes.mentions) === 1 ? "" : "s"}
                </span>
              </div>
              <EvidenceList evidence={s.evidence} label="source" />
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

function Args({ items, tone }: { items: Signal[]; tone: "bull" | "bear" }) {
  if (!items.length) return <EmptyState title="No arguments with supporting evidence" />;
  return (
    <>
      {items.map((s) => (
        <div key={s.id} className={cn("border-l-2 pl-3", tone === "bull" ? "border-bull/60" : "border-bear/60")}>
          <p className="text-[12px] leading-relaxed text-ink">{s.text}</p>
          <EvidenceList evidence={s.evidence} label="citation" />
        </div>
      ))}
    </>
  );
}
