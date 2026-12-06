"use client";

import { Flame, TrendingDown, TrendingUp } from "lucide-react";
import Link from "next/link";
import { useEffect, useState } from "react";

import { C, PLATFORM_COLOR, PolarityStack, TimeLines } from "@/components/charts";
import { PostCard } from "@/components/evidence";
import { useFilters } from "@/components/filters";
import {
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
import { fmtPct, fmtScore, PLATFORM_LABEL } from "@/lib/format";
import type { Envelope, Paged, SocialPost } from "@/lib/types";

interface Item {
  ticker: string;
  name: string;
  name_local: string;
  exchange: string;
  mentions: number;
  engagement_weighted_sentiment: number | null;
  mention_change_pct: number | null;
  sentiment_momentum: number | null;
  bullish: number;
  bearish: number;
  neutral: number;
}
interface Summary {
  mention_ranking: Item[];
  trending: Item[];
  most_bullish: Item[];
  most_bearish: Item[];
  sources: { platform: string; posts: number; assets: number; sentiment: number; engagement_weighted: number; positive: number; negative: number; neutral: number }[];
  source_timeline: Record<string, number | string>[];
}

const ORDER = ["lihkg", "telegram", "naver"];

export default function SocialPage() {
  const { exParam, range } = useFilters();
  const sum = useApi<Envelope<Summary>>(`/api/social/summary${qs({ exchange: exParam, range })}`);
  const [sort, setSort] = useState<"engagement" | "recent">("engagement");
  const [platform, setPlatform] = useState("");
  const [sentiment, setSentiment] = useState("");
  const [page, setPage] = useState(1);
  useEffect(() => setPage(1), [exParam, range, sort, platform, sentiment]);
  const posts = useApi<Paged<SocialPost>>(
    `/api/social/posts${qs({ exchange: exParam, range, sort, platform, sentiment, page, page_size: 12 })}`,
  );
  const s = sum.data?.data;
  const maxMentions = Math.max(1, ...(s?.mention_ranking.map((m) => m.mentions) ?? [1]));
  const platforms = (s?.sources ?? []).map((x) => x.platform).sort((a, b) => ORDER.indexOf(a) - ORDER.indexOf(b));

  return (
    <>
      <PageHeader
        title="Social Intelligence"
        subtitle={`${
          platforms.length ? `Sources with data: ${platforms.map((p) => PLATFORM_LABEL[p] ?? p).join(" · ")}` : "No social sources returned data"
        } · collected via Apify from public pages only`}
      />
      {sum.error ? (
        <Card>
          <ErrorState message={sum.error.message} onRetry={() => sum.reload()} />
        </Card>
      ) : !s ? (
        <div className="grid gap-3 lg:grid-cols-4">
          {Array.from({ length: 4 }).map((_, i) => <CardSkeleton key={i} h="h-40" />)}
        </div>
      ) : (
        <>
          <div className="grid gap-3 lg:grid-cols-4">
            <Card>
              <CardHeader title="Mention ranking" subtitle="Posts per asset" />
              <CardBody className="space-y-1.5">
                {s.mention_ranking.slice(0, 10).map((m, i) => (
                  <Link key={m.ticker} href={`/assets/${m.ticker}`} className="group block">
                    <div className="flex items-center justify-between text-[11px]">
                      <span className="text-ink-2 group-hover:text-ink">
                        <span className="num mr-1.5 text-ink-3">{i + 1}</span>
                        <span className="num">{m.ticker}</span> <span className="text-ink-3">{m.name_local}</span>
                      </span>
                      <span className="num">{m.mentions}</span>
                    </div>
                    <div className="mt-0.5 h-1 rounded bg-raised">
                      <div className="h-1 rounded bg-accent" style={{ width: `${(m.mentions / maxMentions) * 100}%` }} />
                    </div>
                  </Link>
                ))}
              </CardBody>
            </Card>
            <RankList title="Trending tickers" subtitle="Mention growth vs prior equal window (needs ≥5 prior posts)" icon={<Flame className="h-3.5 w-3.5 text-warn" />} items={s.trending} value={(m) => fmtPct(m.mention_change_pct, 0)} />
            <RankList title="Most bullish" subtitle="Engagement-weighted sentiment" icon={<TrendingUp className="h-3.5 w-3.5 text-bull" />} items={s.most_bullish} value={(m) => <Score value={m.engagement_weighted_sentiment} />} />
            <RankList title="Most bearish" subtitle="Engagement-weighted sentiment" icon={<TrendingDown className="h-3.5 w-3.5 text-bear" />} items={s.most_bearish} value={(m) => <Score value={m.engagement_weighted_sentiment} />} />
          </div>

          <div className="mt-3 grid gap-3 xl:grid-cols-5">
            <Card className="xl:col-span-2">
              <CardHeader title="Source-wise comparison" subtitle="Volume, coverage and polarity by platform" />
              <CardBody>
                {s.sources.length === 0 ? (
                  <EmptyState title="No social sources returned data" hint="In live mode, check APIFY_TOKEN and TELEGRAM_CHANNELS_* (see Status in the sidebar)." />
                ) : (
                  <div className="space-y-4">
                    {platforms.map((pl) => {
                      const x = s.sources.find((y) => y.platform === pl)!;
                      return (
                        <div key={pl}>
                          <div className="mb-1.5 flex items-center justify-between text-xs">
                            <span className="flex items-center gap-1.5 font-medium">
                              <span className="h-2 w-2 rounded-sm" style={{ background: PLATFORM_COLOR[pl] }} />
                              {PLATFORM_LABEL[pl] ?? pl}
                            </span>
                            <span className="text-[11px] text-ink-3">
                              {x.posts} posts · {x.assets} assets · EW <Score value={x.engagement_weighted} />
                            </span>
                          </div>
                          <PolarityStack rows={[{ label: "", positive: x.positive, negative: x.negative, neutral: x.neutral }]} />
                        </div>
                      );
                    })}
                  </div>
                )}
              </CardBody>
            </Card>
            <Card className="xl:col-span-3">
              <CardHeader title="Sentiment change over time by source" subtitle="Engagement-weighted sentiment per bucket (UTC)" />
              <CardBody>
                {s.source_timeline.length ? (
                  <TimeLines
                    data={s.source_timeline}
                    height={250}
                    domain={[-1, 1]}
                    zeroLine
                    valueFmt={(v) => fmtScore(v)}
                    series={platforms.map((p) => ({ key: p, name: PLATFORM_LABEL[p] ?? p, color: PLATFORM_COLOR[p] ?? C.neutral }))}
                  />
                ) : (
                  <EmptyState title="No data" />
                )}
              </CardBody>
            </Card>
          </div>
        </>
      )}

      <Card className="mt-3">
        <CardHeader
          title={sort === "engagement" ? "High-engagement posts" : "Latest posts"}
          subtitle="Post evidence · original text as collected (untrusted third-party content)"
          right={
            <>
              <NativeSelect
                label="Platform"
                value={platform}
                onChange={setPlatform}
                options={[{ value: "", label: "All platforms" }, ...ORDER.map((p) => ({ value: p, label: PLATFORM_LABEL[p] }))]}
              />
              <NativeSelect
                label="Sentiment"
                value={sentiment}
                onChange={setSentiment}
                options={[
                  { value: "", label: "All sentiment" },
                  { value: "positive", label: "Positive" },
                  { value: "negative", label: "Negative" },
                  { value: "neutral", label: "Neutral" },
                ]}
              />
              <Segmented
                label="Sort posts"
                value={sort}
                onChange={setSort}
                options={[
                  { value: "engagement", label: "Engagement" },
                  { value: "recent", label: "Recent" },
                ]}
              />
            </>
          }
        />
        <CardBody>
          {posts.error ? (
            <ErrorState message={posts.error.message} onRetry={() => posts.reload()} />
          ) : !posts.data ? (
            <div className="grid gap-2 md:grid-cols-2">
              {Array.from({ length: 6 }).map((_, i) => <Skeleton key={i} className="h-28" />)}
            </div>
          ) : posts.data.data.length === 0 ? (
            <EmptyState title="No posts match these filters" />
          ) : (
            <>
              <div className="grid gap-2 md:grid-cols-2">
                {posts.data.data.map((p) => <PostCard key={p.id} p={p} showTicker />)}
              </div>
              <Pager page={page} pageSize={posts.data.page_size} total={posts.data.total} onPage={setPage} />
            </>
          )}
        </CardBody>
      </Card>
    </>
  );
}

function RankList({
  title,
  subtitle,
  icon,
  items,
  value,
}: {
  title: string;
  subtitle: string;
  icon: React.ReactNode;
  items: Item[];
  value: (m: Item) => React.ReactNode;
}) {
  return (
    <Card>
      <CardHeader title={title} subtitle={subtitle} right={icon} />
      <CardBody>
        {items.length === 0 ? (
          <EmptyState title="Not enough data" className="py-6" />
        ) : (
          <ol className="space-y-2">
            {items.map((m, i) => (
              <li key={m.ticker}>
                <Link href={`/assets/${m.ticker}`} className="flex items-center justify-between text-[11.5px] hover:text-accent">
                  <span>
                    <span className="num mr-1.5 text-ink-3">{i + 1}</span>
                    <span className="num">{m.ticker}</span> <span className="text-ink-3">{m.name}</span>
                  </span>
                  <span className="num">{value(m)}</span>
                </Link>
              </li>
            ))}
          </ol>
        )}
      </CardBody>
    </Card>
  );
}
