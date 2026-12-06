"use client";

import * as Collapsible from "@radix-ui/react-collapsible";
import { motion } from "framer-motion";
import { ChevronRight, ExternalLink, Eye, Heart, MessageCircle, Repeat2, Users } from "lucide-react";
import { useState } from "react";

import { AiTag, Badge, Score } from "@/components/ui";
import { cn, fmtCompact, fmtDateTime, PLATFORM_LABEL } from "@/lib/format";
import type { Evidence, NewsArticle, SocialPost } from "@/lib/types";

/** Links to the reserved .invalid TLD (demo data) are rendered as plain text. */
export function SourceLink({ url, children, className }: { url?: string | null; children: React.ReactNode; className?: string }) {
  if (!url) return <span className={className}>{children}</span>;
  let host = "";
  try {
    host = new URL(url).hostname;
  } catch {
    return <span className={className}>{children}</span>;
  }
  if (host.endsWith(".invalid"))
    return (
      <span className={cn("inline-flex items-center gap-1", className)} title="Sample data — no real source">
        {children} <Badge tone="warn">sample</Badge>
      </span>
    );
  return (
    <a href={url} target="_blank" rel="noopener noreferrer nofollow" className={cn("inline-flex items-center gap-1 hover:text-accent", className)}>
      {children}
      <ExternalLink className="h-3 w-3 shrink-0 opacity-60" aria-hidden />
    </a>
  );
}

export function EvidenceList({ evidence, label = "evidence" }: { evidence: Evidence[]; label?: string }) {
  const [open, setOpen] = useState(false);
  if (!evidence.length) return null;
  return (
    <Collapsible.Root open={open} onOpenChange={setOpen}>
      <Collapsible.Trigger className="mt-1 inline-flex items-center gap-1 text-[10.5px] text-ink-3 hover:text-ink-2">
        <ChevronRight className={cn("h-3 w-3 transition-transform", open && "rotate-90")} />
        {evidence.length} {label}
        {evidence.length === 1 ? "" : " items"}
      </Collapsible.Trigger>
      <Collapsible.Content>
        <motion.ul initial={{ opacity: 0, y: -4 }} animate={{ opacity: 1, y: 0 }} className="mt-1.5 space-y-1.5 border-l border-line-strong pl-3">
          {evidence.map((e, i) => (
            <li key={`${e.doc_id}-${i}`} className="text-[11px]">
              {e.quote && <q className="text-ink-2">{e.quote}</q>}
              {!e.quote && e.title && <span className="text-ink-2">{e.title}</span>}
              <div className="mt-0.5 flex flex-wrap items-center gap-x-2 text-[10px] text-ink-3">
                <Badge>{e.type === "news" ? "News" : PLATFORM_LABEL[e.platform ?? ""] ?? e.platform}</Badge>
                {e.author && <span>@{e.author}</span>}
                {e.posted_at && <span>{fmtDateTime(e.posted_at)}</span>}
                <SourceLink url={e.url}>source</SourceLink>
                <span className="num opacity-60">{e.doc_id}</span>
              </div>
            </li>
          ))}
        </motion.ul>
      </Collapsible.Content>
    </Collapsible.Root>
  );
}

export function PostCard({ p, showTicker }: { p: SocialPost; showTicker?: boolean }) {
  const [expanded, setExpanded] = useState(false);
  const long = p.text.length > 220;
  return (
    <div className="rounded-md border border-line bg-panel-2 p-3">
      <div className="flex flex-wrap items-center gap-2 text-[10.5px] text-ink-3">
        <Badge>{PLATFORM_LABEL[p.source_platform] ?? p.source_platform}</Badge>
        {showTicker && <span className="num text-ink-2">{p.ticker}</span>}
        <span className="text-ink-2">@{p.author ?? "unknown"}</span>
        <span>{fmtDateTime(p.posted_at)}</span>
        <span className="ml-auto flex items-center gap-1.5">
          {p.sentiment_label && (
            <Badge tone={p.sentiment_label === "positive" ? "bull" : p.sentiment_label === "negative" ? "bear" : "neutral"}>
              {p.sentiment_label === "positive" ? "▲" : p.sentiment_label === "negative" ? "▼" : "•"} {p.sentiment_label}
            </Badge>
          )}
          <Score value={p.sentiment_score} />
        </span>
      </div>
      <p className={cn("mt-2 text-[12.5px] leading-relaxed text-ink", !expanded && long && "line-clamp-3")} lang={p.language ?? undefined}>
        {p.text}
      </p>
      {long && (
        <button className="mt-1 text-[10.5px] text-accent hover:underline" onClick={() => setExpanded((x) => !x)}>
          {expanded ? "Show less" : "Show full post"}
        </button>
      )}
      <div className="mt-2 flex flex-wrap items-center gap-3 text-[10.5px] text-ink-3">
        <span className="flex items-center gap-1" title="Likes"><Heart className="h-3 w-3" />{fmtCompact(p.likes)}</span>
        <span className="flex items-center gap-1" title="Reposts"><Repeat2 className="h-3 w-3" />{fmtCompact(p.reposts)}</span>
        <span className="flex items-center gap-1" title="Replies"><MessageCircle className="h-3 w-3" />{fmtCompact(p.replies)}</span>
        <span className="flex items-center gap-1" title="Views"><Eye className="h-3 w-3" />{fmtCompact(p.views)}</span>
        {p.follower_count != null && (
          <span className="flex items-center gap-1" title="Author followers / channel subscribers"><Users className="h-3 w-3" />{fmtCompact(p.follower_count)}</span>
        )}
        <span title="Engagement weight used in aggregation (1–10, log-dampened)">w=<span className="num">{p.engagement_weight?.toFixed(2) ?? "—"}</span></span>
        <span className="text-ink-3" title="Sentiment model">{p.sentiment_model}</span>
        <SourceLink url={p.url} className="ml-auto">open</SourceLink>
      </div>
    </div>
  );
}

export function NewsItem({ n }: { n: NewsArticle }) {
  return (
    <div className="rounded-md border border-line bg-panel-2 p-3">
      <div className="flex flex-wrap items-center gap-2 text-[10.5px] text-ink-3">
        <span>{n.source_domain}</span>
        <span>{fmtDateTime(n.published_at)}</span>
        {n.events.map((e) => (
          <Badge key={e}>{e}</Badge>
        ))}
        <span className="ml-auto flex items-center gap-1.5">
          {n.sentiment_label && (
            <Badge tone={n.sentiment_label === "positive" ? "bull" : n.sentiment_label === "negative" ? "bear" : "neutral"}>
              {n.sentiment_label === "positive" ? "▲" : n.sentiment_label === "negative" ? "▼" : "•"} {n.sentiment_label}
            </Badge>
          )}
          <Score value={n.sentiment_score} />
        </span>
      </div>
      <SourceLink url={n.url} className="mt-1.5 text-[13px] font-medium text-ink">
        {n.title}
      </SourceLink>
      {n.excerpt && (
        <p className="mt-1.5 line-clamp-2 text-[11.5px] text-ink-2">
          <Badge className="mr-1">Original excerpt</Badge>
          {n.excerpt}
        </p>
      )}
      {n.ai_summary && (
        <p className="mt-1.5 line-clamp-3 text-[11.5px] text-ink-2">
          <AiTag label="AI summary (Exa)" /> <span className="ml-1">{n.ai_summary}</span>
        </p>
      )}
    </div>
  );
}
