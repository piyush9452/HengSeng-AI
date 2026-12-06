"""Historical OHLCV provider: Yahoo Finance via the ``yfinance`` library.

Yahoo Finance symbols: HKEX ``0700.HK``; KRX ``005930.KS``. Data are daily bars
(unadjusted OHLC + adjusted close). Yahoo data are delayed and provided for
research purposes; see docs/DATA_SOURCES.md for terms and limitations.
"""
from __future__ import annotations

import pandas as pd

from app.core.logging import get_logger

log = get_logger("market_data")
PROVIDER = "yahoo_finance"


class MarketDataError(RuntimeError):
    pass


def fetch_daily_ohlcv(symbol: str, years: int = 3) -> pd.DataFrame:
    """Return DataFrame[date, open, high, low, close, adj_close, volume]."""
    import yfinance as yf

    try:
        df = yf.Ticker(symbol).history(period=f"{years}y", interval="1d", auto_adjust=False, actions=False)
    except Exception as exc:  # yfinance raises a variety of exception types
        raise MarketDataError(f"{symbol}: {exc}") from exc
    if df is None or df.empty:
        raise MarketDataError(f"{symbol}: provider returned no rows")
    df = df.rename(columns=str.lower).reset_index()
    df["date"] = pd.to_datetime(df["Date"] if "Date" in df else df["date"]).dt.date
    if "adj close" in df:
        df = df.rename(columns={"adj close": "adj_close"})
    else:
        df["adj_close"] = df["close"]
    df = df[["date", "open", "high", "low", "close", "adj_close", "volume"]].dropna(subset=["close"])
    df = df[df["volume"] >= 0].drop_duplicates("date").sort_values("date")
    log.info("%s: %d daily bars %s..%s", symbol, len(df), df["date"].iloc[0], df["date"].iloc[-1])
    return df.reset_index(drop=True)
