"use client";

import { Slot } from "@radix-ui/react-slot";
import { cva, type VariantProps } from "class-variance-authority";
import { AlertTriangle, ArrowDownRight, ArrowUpRight, Inbox, Minus, RefreshCw, Sparkles } from "lucide-react";
import * as React from "react";

import { cn, fmtScore } from "@/lib/format";
import type { Direction } from "@/lib/types";

/* ---------------------------------------------------------------- Card */
export function Card({ className, ...p }: React.HTMLAttributes<HTMLDivElement>) {
  return <div className={cn("rounded-lg border border-line bg-panel", className)} {...p} />;
}

export function CardHeader({
  title,
  subtitle,
  right,
  className,
}: {
  title: React.ReactNode;
  subtitle?: React.ReactNode;
  right?: React.ReactNode;
  className?: string;
}) {
  return (
    <div className={cn("flex items-start justify-between gap-3 px-4 pt-3.5 pb-2", className)}>
      <div className="min-w-0">
        <h3 className="text-[13px] font-medium tracking-tight text-ink">{title}</h3>
        {subtitle && <p className="mt-0.5 text-[11px] text-ink-3">{subtitle}</p>}
      </div>
      {right && <div className="flex shrink-0 items-center gap-2">{right}</div>}
    </div>
  );
}

export function CardBody({ className, ...p }: React.HTMLAttributes<HTMLDivElement>) {
  return <div className={cn("px-4 pb-4", className)} {...p} />;
}

/* -------------------------------------------------------------- Button */
const buttonVariants = cva(
  "inline-flex items-center justify-center gap-1.5 whitespace-nowrap rounded-md text-xs font-medium transition-colors disabled:pointer-events-none disabled:opacity-50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent/60",
  {
    variants: {
      variant: {
        primary: "bg-accent text-white hover:bg-accent/90",
        ghost: "text-ink-2 hover:bg-raised hover:text-ink",
        outline: "border border-line-strong text-ink-2 hover:bg-raised hover:text-ink",
      },
      size: { sm: "h-7 px-2.5", md: "h-8 px-3", icon: "h-7 w-7" },
    },
    defaultVariants: { variant: "outline", size: "md" },
  },
);

export function Button({
  className,
  variant,
  size,
  asChild,
  ...p
}: React.ButtonHTMLAttributes<HTMLButtonElement> & VariantProps<typeof buttonVariants> & { asChild?: boolean }) {
  const Comp = asChild ? Slot : "button";
  return <Comp className={cn(buttonVariants({ variant, size }), className)} {...p} />;
}

/* --------------------------------------------------------------- Badge */
const badgeVariants = cva("inline-flex items-center gap-1 rounded px-1.5 py-0.5 text-[10.5px] font-medium leading-none", {
  variants: {
    tone: {
      default: "bg-raised text-ink-2",
      accent: "bg-accent-soft text-accent",
      bull: "bg-bull-soft text-bull",
      bear: "bg-bear-soft text-bear",
      neutral: "bg-raised text-ink-2",
      warn: "bg-warn-soft text-warn",
    },
  },
  defaultVariants: { tone: "default" },
});

export function Badge({ className, tone, ...p }: React.HTMLAttributes<HTMLSpanElement> & VariantProps<typeof badgeVariants>) {
  return <span className={cn(badgeVariants({ tone }), className)} {...p} />;
}

/** Direction is never conveyed by colour alone: icon + word. */
export function DirectionBadge({ direction, className }: { direction: Direction | string | null | undefined; className?: string }) {
  if (!direction) return <span className="text-ink-3">—</span>;
  const tone = direction === "bullish" ? "bull" : direction === "bearish" ? "bear" : "neutral";
  const Icon = direction === "bullish" ? ArrowUpRight : direction === "bearish" ? ArrowDownRight : Minus;
  return (
    <Badge tone={tone} className={className}>
      <Icon className="h-3 w-3" aria-hidden />
      <span className="capitalize">{direction}</span>
    </Badge>
  );
}

export function scoreTone(v: number | null | undefined) {
  if (v === null || v === undefined) return "text-ink-3";
  return v > 0.1 ? "text-bull" : v < -0.1 ? "text-bear" : "text-ink-2";
}

export function Score({ value, className }: { value: number | null | undefined; className?: string }) {
  return <span className={cn("num", scoreTone(value), className)}>{fmtScore(value)}</span>;
}

/** Horizontal -1..+1 gauge with a neutral midpoint. */
export function SentimentBar({ value, className }: { value: number | null | undefined; className?: string }) {
  const v = Math.max(-1, Math.min(1, value ?? 0));
  const left = v < 0 ? 50 + v * 50 : 50;
  const width = Math.abs(v) * 50;
  return (
    <div className={cn("relative h-1.5 w-full rounded-full bg-raised", className)} role="img" aria-label={`sentiment ${fmtScore(value)}`}>
      <div className="absolute top-0 left-1/2 h-full w-px bg-line-strong" />
      {value !== null && value !== undefined && (
        <div
          className={cn("absolute top-0 h-full rounded-full", v > 0.1 ? "bg-bull" : v < -0.1 ? "bg-bear" : "bg-neutral")}
          style={{ left: `${left}%`, width: `${Math.max(width, 1)}%` }}
        />
      )}
    </div>
  );
}

/* ------------------------------------------------------------ Skeleton */
export function Skeleton({ className }: { className?: string }) {
  return (
    <div className={cn("relative overflow-hidden rounded bg-raised/70", className)}>
      <div className="absolute inset-0 -translate-x-full animate-[shimmer_1.6s_infinite] bg-gradient-to-r from-transparent via-white/[0.04] to-transparent" />
    </div>
  );
}

export function CardSkeleton({ h = "h-56" }: { h?: string }) {
  return (
    <Card className="p-4">
      <Skeleton className="mb-3 h-3.5 w-40" />
      <Skeleton className={cn("w-full", h)} />
    </Card>
  );
}

/* ----------------------------------------------------- Empty and error */
export function EmptyState({ title, hint, className }: { title: string; hint?: React.ReactNode; className?: string }) {
  return (
    <div className={cn("flex flex-col items-center justify-center gap-2 px-6 py-10 text-center", className)}>
      <Inbox className="h-5 w-5 text-ink-3" aria-hidden />
      <p className="text-sm text-ink-2">{title}</p>
      {hint && <p className="max-w-md text-xs text-ink-3">{hint}</p>}
    </div>
  );
}

export function ErrorState({ message, onRetry, className }: { message: string; onRetry?: () => void; className?: string }) {
  return (
    <div className={cn("flex flex-col items-center justify-center gap-2 px-6 py-10 text-center", className)} role="alert">
      <AlertTriangle className="h-5 w-5 text-warn" aria-hidden />
      <p className="max-w-md text-sm text-ink-2">{message}</p>
      {onRetry && (
        <Button size="sm" onClick={onRetry}>
          <RefreshCw className="h-3 w-3" /> Retry
        </Button>
      )}
    </div>
  );
}

/* ----------------------------------------------------------- Segmented */
export function Segmented<T extends string>({
  value,
  onChange,
  options,
  label,
}: {
  value: T;
  onChange: (v: T) => void;
  options: { value: T; label: string }[];
  label: string;
}) {
  return (
    <div role="radiogroup" aria-label={label} className="inline-flex rounded-md border border-line bg-panel-2 p-0.5">
      {options.map((o) => (
        <button
          key={o.value}
          role="radio"
          aria-checked={value === o.value}
          onClick={() => onChange(o.value)}
          className={cn(
            "h-6 rounded px-2.5 text-[11px] font-medium transition-colors",
            value === o.value ? "bg-raised text-ink shadow-sm" : "text-ink-3 hover:text-ink-2",
          )}
        >
          {o.label}
        </button>
      ))}
    </div>
  );
}

export function NativeSelect({
  value,
  onChange,
  options,
  label,
  className,
}: {
  value: string;
  onChange: (v: string) => void;
  options: { value: string; label: string }[];
  label: string;
  className?: string;
}) {
  return (
    <label className={cn("relative inline-flex items-center", className)}>
      <span className="sr-only">{label}</span>
      <select
        value={value}
        onChange={(e) => onChange(e.target.value)}
        className="h-7 appearance-none rounded-md border border-line bg-panel-2 pr-7 pl-2.5 text-[11px] text-ink-2 hover:border-line-strong focus:ring-2 focus:ring-accent/50 focus:outline-none"
      >
        {options.map((o) => (
          <option key={o.value} value={o.value}>
            {o.label}
          </option>
        ))}
      </select>
      <span className="pointer-events-none absolute right-2 text-[9px] text-ink-3">▼</span>
    </label>
  );
}

/* ---------------------------------------------------------------- KPI */
export function Kpi({
  label,
  value,
  sub,
  icon,
  className,
}: {
  label: string;
  value: React.ReactNode;
  sub?: React.ReactNode;
  icon?: React.ReactNode;
  className?: string;
}) {
  return (
    <Card className={cn("px-4 py-3", className)}>
      <div className="flex items-center justify-between text-[11px] text-ink-3">
        <span>{label}</span>
        {icon}
      </div>
      <div className="num mt-1.5 text-[22px] leading-none font-semibold tracking-tight text-ink">{value}</div>
      {sub && <div className="mt-1.5 text-[11px] text-ink-3">{sub}</div>}
    </Card>
  );
}

/* ------------------------------------------------------ Provenance tags */
export function AiTag({ label = "AI-generated" }: { label?: string }) {
  return (
    <Badge tone="accent" title="Generated by a model; not original reporting">
      <Sparkles className="h-2.5 w-2.5" aria-hidden /> {label}
    </Badge>
  );
}

export function PageHeader({ title, subtitle, right }: { title: string; subtitle?: string; right?: React.ReactNode }) {
  return (
    <div className="mb-4 flex flex-wrap items-end justify-between gap-3">
      <div>
        <h1 className="text-lg font-semibold tracking-tight text-ink">{title}</h1>
        {subtitle && <p className="mt-0.5 text-xs text-ink-3">{subtitle}</p>}
      </div>
      {right && <div className="flex flex-wrap items-center gap-2">{right}</div>}
    </div>
  );
}

export function Th({ className, ...p }: React.ThHTMLAttributes<HTMLTableCellElement>) {
  return (
    <th
      className={cn("sticky top-0 z-[1] bg-panel px-3 py-2 text-left text-[10.5px] font-medium tracking-wide text-ink-3 uppercase", className)}
      {...p}
    />
  );
}

export function Td({ className, ...p }: React.TdHTMLAttributes<HTMLTableCellElement>) {
  return <td className={cn("px-3 py-2 text-xs whitespace-nowrap", className)} {...p} />;
}

export function Pager({ page, pageSize, total, onPage }: { page: number; pageSize: number; total: number; onPage: (p: number) => void }) {
  const pages = Math.max(1, Math.ceil(total / pageSize));
  return (
    <div className="mt-3 flex items-center justify-between text-[11px] text-ink-3">
      <span>
        {(page - 1) * pageSize + 1}–{Math.min(page * pageSize, total)} of {total}
      </span>
      <div className="flex gap-1.5">
        <Button size="sm" disabled={page <= 1} onClick={() => onPage(page - 1)}>
          Prev
        </Button>
        <span className="num px-2 py-1">
          {page} / {pages}
        </span>
        <Button size="sm" disabled={page >= pages} onClick={() => onPage(page + 1)}>
          Next
        </Button>
      </div>
    </div>
  );
}
