"use client";

import { Info } from "lucide-react";
import { useEffect, useState } from "react";

import { C, DivergingBars, PolarityStack } from "@/components/charts";
import { NewsItem } from "@/components/evidence";
import { useFilters } from "@/components/filters";
import {
  AiTag,
  Badge,
  Card,
  CardBody,
  CardHeader,
  CardSkeleton,
  EmptyState,
  ErrorState,
  NativeSelect,
  PageHeader,
  Pager,
  Score,
  Segmented,
  Skeleton,
} from "@/components/ui";
import { qs, useApi } from "@/lib/api";
import type { Envelope, NewsArticle, Paged } from "@/lib/types";

interface NewsSummary {
  distribution: { positive: number; negative: number; neutral: number };
  events: [string, number][];
  per_asset: { ticker: string; name: string; news_count: number; news_sentiment: number | null }[];
  divergence: { ticker: string; name: string; social: number | null; news: number | null; divergence: number }[];
}

export default function NewsPage() {
  const { exParam, range } = useFilters();
  const sum = useApi<Envelope<NewsSummary>>(`/api/news/summary${qs({ exchange: exParam, range })}`);
  const [sort, setSort] = useState<"recent" | "influence">("recent");
  const [sentiment, setSentiment] = useState("");
  const [page, setPage] = useState(1);
  useEffect(() => setPage(1), [exParam, range, sort, sentiment]);
  const feed = useApi<Paged<NewsArticle>>(`/api/news${qs({ exchange: exParam, range, sort, sentiment, page, page_size: 10 })}`);
  const influential = useApi<Paged<NewsArticle>>(`/api/news${qs({ exchange: exParam, range, sort: "influence", page_size: 5 })}`);
  const s = sum.data?.data;
  const maxEv = Math.max(1, ...(s?.events.map((e) => e[1]) ?? [1]));

  return (
    <>
      <PageHeader title="News Intelligence" subtitle="Asset-specific financial news discovered with Exa, relevance-filtered and deduplicated" />
      <div className="mb-3 flex flex-wrap items-center gap-2 rounded-md border border-line bg-panel-2 px-3 py-2 text-[11px] text-ink-2">
        <Info className="h-3.5 w-3.5 text-accent" />
        Provenance: <Badge>Original excerpt</Badge> is verbatim text from the publisher. <AiTag label="AI summary (Exa)" /> is
        machine-generated and may be imperfect. Sentiment is scored on the original title + excerpt only.
      </div>

      {sum.error ? (
        <Card><ErrorState message={sum.error.message} onRetry={() => sum.reload()} /></Card>
      ) : !s ? (
        <div className="grid gap-3 lg:grid-cols-3">
          <CardSkeleton h="h-40" />
          <CardSkeleton h="h-40" />
          <CardSkeleton h="h-40" />
        </div>
      ) : (
        <div className="grid gap-3 lg:grid-cols-3">
          <Card>
            <CardHeader title="News sentiment distribution" subtitle="Articles by financial impact polarity" />
            <CardBody>
              <PolarityStack rows={[{ label: "All articles", ...s.distribution }]} />
              <div className="mt-4 space-y-1.5">
                {s.per_asset.map((a) => (
                  <div key={a.ticker} className="flex items-center justify-between text-[11px]">
                    <span className="text-ink-2">
                      <span className="num">{a.ticker}</span> <span className="text-ink-3">{a.name}</span>
                    </span>
                    <span>
                      <Score value={a.news_sentiment} /> <span className="text-ink-3">· {a.news_count}</span>
                    </span>
                  </div>
                ))}
              </div>
            </CardBody>
          </Card>
          <Card>
            <CardHeader title="Detected financial events" subtitle="Keyword taxonomy over titles & excerpts" />
            <CardBody className="space-y-2">
              {s.events.length === 0 ? (
                <EmptyState title="No events detected" />
              ) : (
                s.events.map(([e, n]) => (
                  <div key={e}>
                    <div className="flex justify-between text-[11px]">
                      <span className="text-ink-2 capitalize">{e.replace("_", " ")}</span>
                      <span className="num text-ink-3">{n}</span>
                    </div>
                    <div className="mt-0.5 h-1 rounded bg-raised">
                      <div className="h-1 rounded bg-accent" style={{ width: `${(n / maxEv) * 100}%` }} />
                    </div>
                  </div>
                ))
              )}
            </CardBody>
          </Card>
          <Card>
            <CardHeader title="News vs social divergence" subtitle="Largest gaps first; |gap| ≥ 0.35 flagged as anomaly" />
            <CardBody>
              {s.divergence.length ? (
                <DivergingBars
                  labelKey="ticker"
                  data={s.divergence.slice(0, 6)}
                  series={[
                    { key: "social", name: "Social", color: C.s1 },
                    { key: "news", name: "News", color: C.s2 },
                  ]}
                />
              ) : (
                <EmptyState title="Needs both news and social coverage" />
              )}
            </CardBody>
          </Card>
        </div>
      )}

      <div className="mt-3 grid gap-3 xl:grid-cols-3">
        <Card className="xl:col-span-2">
          <CardHeader
            title="Latest news feed"
            right={
              <>
                <NativeSelect
                  label="Sentiment"
                  value={sentiment}
                  onChange={setSentiment}
                  options={[
                    { value: "", label: "All impact" },
                    { value: "positive", label: "Positive" },
                    { value: "negative", label: "Negative" },
                    { value: "neutral", label: "Neutral" },
                  ]}
                />
                <Segmented label="Sort" value={sort} onChange={setSort} options={[{ value: "recent", label: "Recent" }, { value: "influence", label: "Influence" }]} />
              </>
            }
          />
          <CardBody className="space-y-2">
            {feed.error ? (
              <ErrorState message={feed.error.message} onRetry={() => feed.reload()} />
            ) : !feed.data ? (
              Array.from({ length: 4 }).map((_, i) => <Skeleton key={i} className="h-24" />)
            ) : feed.data.data.length === 0 ? (
              <EmptyState title="No articles" hint="In live mode this requires EXA_API_KEY." />
            ) : (
              <>
                {feed.data.data.map((n) => (
                  <div key={n.id}>
                    <div className="mb-1 text-[10.5px] text-ink-3">
                      <span className="num text-ink-2">{n.ticker}</span> · {n.asset_name}
                    </div>
                    <NewsItem n={n} />
                  </div>
                ))}
                <Pager page={page} pageSize={feed.data.page_size} total={feed.data.total} onPage={setPage} />
              </>
            )}
          </CardBody>
        </Card>
        <Card>
          <CardHeader title="Most influential articles" subtitle="Ranked by |sentiment| × ticker relevance" />
          <CardBody className="space-y-2">
            {influential.data?.data.length ? (
              influential.data.data.map((n) => <NewsItem key={n.id} n={n} />)
            ) : (
              <EmptyState title="No articles" />
            )}
          </CardBody>
        </Card>
      </div>
    </>
  );
}
