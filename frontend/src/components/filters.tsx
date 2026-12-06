"use client";

import { createContext, useContext, useEffect, useState } from "react";

import type { Exchange, Range } from "@/lib/types";

type ExchangeFilter = Exchange | "ALL";

interface Filters {
  exchange: ExchangeFilter;
  range: Range;
  setExchange: (e: ExchangeFilter) => void;
  setRange: (r: Range) => void;
  /** exchange param for API calls ("" = all exchanges) */
  exParam: string;
}

const Ctx = createContext<Filters | null>(null);
const KEY = "hengseng.filters";

export function FiltersProvider({ children }: { children: React.ReactNode }) {
  const [exchange, setExchange] = useState<ExchangeFilter>("ALL");
  const [range, setRange] = useState<Range>("10d");

  useEffect(() => {
    try {
      const saved = JSON.parse(localStorage.getItem(KEY) ?? "{}");
      if (saved.exchange) setExchange(saved.exchange);
      if (saved.range) setRange(saved.range);
    } catch {
      /* ignore */
    }
  }, []);
  useEffect(() => {
    localStorage.setItem(KEY, JSON.stringify({ exchange, range }));
  }, [exchange, range]);

  return (
    <Ctx.Provider value={{ exchange, range, setExchange, setRange, exParam: exchange === "ALL" ? "" : exchange }}>
      {children}
    </Ctx.Provider>
  );
}

export function useFilters() {
  const c = useContext(Ctx);
  if (!c) throw new Error("useFilters outside FiltersProvider");
  return c;
}

export const RANGE_OPTIONS: { value: Range; label: string }[] = [
  { value: "24h", label: "24H" },
  { value: "3d", label: "3D" },
  { value: "7d", label: "7D" },
  { value: "10d", label: "10D" },
];

export const EXCHANGE_OPTIONS: { value: ExchangeFilter; label: string }[] = [
  { value: "ALL", label: "All" },
  { value: "HKEX", label: "HKEX" },
  { value: "KRX", label: "KRX" },
];
