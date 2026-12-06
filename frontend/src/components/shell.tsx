"use client";

import {
  Activity,
  BarChart3,
  Brain,
  FileText,
  LayoutDashboard,
  Loader2,
  MessagesSquare,
  Newspaper,
  RefreshCw,
  Table2,
} from "lucide-react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect, useRef, useState } from "react";

import { EXCHANGE_OPTIONS, RANGE_OPTIONS, useFilters } from "@/components/filters";
import { Badge, Button, Segmented } from "@/components/ui";
import { apiFetch, broadcastRefresh, useApi } from "@/lib/api";
import { cn, fmtDateTime, timeAgo } from "@/lib/format";
import type { Envelope, Status } from "@/lib/types";

const NAV = [
  { href: "/", label: "Executive", icon: LayoutDashboard },
  { href: "/assets", label: "Asset Explorer", icon: Table2 },
  { href: "/social", label: "Social Intel", icon: MessagesSquare },
  { href: "/news", label: "News Intel", icon: Newspaper },
  { href: "/predictions", label: "Predictions", icon: Brain },
  { href: "/reports", label: "Reports", icon: FileText },
];

function Sidebar({ status }: { status: Status | null }) {
  const path = usePathname();
  return (
    <aside className="fixed inset-y-0 left-0 z-30 hidden w-[208px] flex-col border-r border-line bg-panel-2 lg:flex">
      <div className="flex h-14 items-center gap-2 border-b border-line px-4">
        <div className="flex h-7 w-7 items-center justify-center rounded-md bg-accent/15 ring-1 ring-accent/40">
          <Activity className="h-4 w-4 text-accent" />
        </div>
        <div className="leading-tight">
          <div className="text-[13px] font-semibold tracking-tight">HengSeng AI</div>
          <div className="text-[10px] text-ink-3">Sentiment Intelligence</div>
        </div>
      </div>
      <nav className="flex-1 space-y-0.5 p-2" aria-label="Primary">
        {NAV.map(({ href, label, icon: Icon }) => {
          const active = href === "/" ? path === "/" : path.startsWith(href);
          return (
            <Link
              key={href}
              href={href}
              className={cn(
                "flex h-8 items-center gap-2.5 rounded-md px-2.5 text-[12.5px] transition-colors",
                active ? "bg-raised text-ink" : "text-ink-2 hover:bg-raised/60 hover:text-ink",
              )}
            >
              <Icon className={cn("h-3.5 w-3.5", active ? "text-accent" : "text-ink-3")} />
              {label}
            </Link>
          );
        })}
      </nav>
      <div className="border-t border-line p-3 text-[10.5px] text-ink-3">
        <div className="mb-1.5 font-medium tracking-wide text-ink-2 uppercase">Integrations</div>
        <ul className="space-y-1">
          {(status?.integrations ?? []).map((i) => (
            <li key={i.name} className="flex items-center justify-between gap-2" title={i.detail}>
              <span className="truncate">{i.name}</span>
              <span
                className={cn(
                  "shrink-0",
                  ["configured", "available"].includes(i.status)
                    ? "text-bull"
                    : i.status === "demo"
                      ? "text-warn"
                      : "text-ink-3",
                )}
              >
                {i.status.replace("_", " ")}
              </span>
            </li>
          ))}
        </ul>
      </div>
    </aside>
  );
}

function RefreshControl({ status, reload }: { status: Status | null; reload: () => void }) {
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<string | null>(null);
  const wasRunning = useRef(false);
  const running = busy || !!status?.pipeline.running;

  useEffect(() => {
    if (wasRunning.current && !status?.pipeline.running) {
      broadcastRefresh();
      setMsg(status?.last_run ? `Last run: ${status.last_run.status}` : null);
    }
    wasRunning.current = !!status?.pipeline.running;
  }, [status?.pipeline.running, status?.last_run]);

  const run = async () => {
    setBusy(true);
    setMsg(null);
    try {
      await apiFetch("/api/ingestion/run", { method: "POST", body: "{}" });
      reload();
    } catch (e) {
      setMsg(e instanceof Error ? e.message : "Failed to start");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="flex items-center gap-2">
      {running && (
        <span className="hidden items-center gap-1.5 text-[11px] text-ink-2 md:flex">
          <Loader2 className="h-3 w-3 animate-spin text-accent" />
          {status?.pipeline.stage ? `Running: ${status.pipeline.stage.replace("_", " ")}` : "Starting…"}
        </span>
      )}
      {!running && msg && <span className="hidden text-[11px] text-ink-3 md:inline">{msg}</span>}
      <Button size="sm" variant="outline" onClick={run} disabled={running} title="Run the full ingestion + modelling pipeline">
        <RefreshCw className={cn("h-3 w-3", running && "animate-spin")} /> Refresh data
      </Button>
    </div>
  );
}

export function AppShell({ children }: { children: React.ReactNode }) {
  const { exchange, setExchange, range, setRange } = useFilters();
  const path = usePathname();
  const { data, reload, error } = useApi<Envelope<Status>>("/api/status", { pollMs: 5000 });
  const status = data?.data ?? null;
  const showFilters = !path.startsWith("/assets/");
  const demo = status?.dataset === "demo";

  return (
    <div className="min-h-screen">
      <Sidebar status={status} />
      <div className="lg:pl-[208px]">
        {demo && (
          <div className="flex items-center justify-center gap-2 border-b border-warn/30 bg-warn-soft px-4 py-1.5 text-[11.5px] text-warn">
            <BarChart3 className="h-3.5 w-3.5" />
            <span>
              <b>SAMPLE DATA</b> — DATA_MODE=demo. Prices, posts and news are synthetic and exist only to exercise the
              pipeline. Set DATA_MODE=live for real integrations.
            </span>
          </div>
        )}
        <header className="sticky top-0 z-20 flex h-14 items-center gap-3 border-b border-line bg-bg/85 px-4 backdrop-blur md:px-6">
          <nav className="flex gap-1 overflow-x-auto lg:hidden" aria-label="Primary (mobile)">
            {NAV.map(({ href, icon: Icon, label }) => (
              <Link key={href} href={href} className="rounded p-1.5 text-ink-2 hover:bg-raised" aria-label={label}>
                <Icon className="h-4 w-4" />
              </Link>
            ))}
          </nav>
          {showFilters && (
            <div className="flex items-center gap-2">
              <Segmented label="Exchange" value={exchange} onChange={setExchange} options={EXCHANGE_OPTIONS} />
              <Segmented label="Date range" value={range} onChange={setRange} options={RANGE_OPTIONS} />
            </div>
          )}
          <div className="ml-auto flex items-center gap-3">
            {error ? (
              <Badge tone="bear">API offline</Badge>
            ) : status ? (
              <div className="hidden text-right text-[10.5px] leading-tight text-ink-3 sm:block">
                <div>
                  Mode{" "}
                  <span className={cn("font-medium uppercase", demo ? "text-warn" : "text-bull")}>{status.dataset}</span> · last
                  run {timeAgo(status.last_run?.finished_at ?? status.last_run?.started_at)}
                </div>
                <div title="Latest market close in database">
                  Prices to {status.freshness.last_price_date || "—"} · posts to {fmtDateTime(status.freshness.last_post_at)}
                </div>
              </div>
            ) : null}
            <RefreshControl status={status} reload={() => reload(true)} />
          </div>
        </header>
        <main className="mx-auto max-w-[1600px] px-4 py-5 md:px-6">{children}</main>
        <footer className="border-t border-line px-6 py-4 text-[10.5px] text-ink-3">
          Research output only. Sentiment scores and price predictions are statistical estimates with documented
          limitations, not investment advice. Social content is untrusted third-party material.
        </footer>
      </div>
    </div>
  );
}
