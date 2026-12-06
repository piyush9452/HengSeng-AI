"""Feature engineering for next-session close prediction.

Row ``t`` contains only information available at the close of trading day t:

* price features use bars up to and including t (rolling windows are
  backward-looking; nothing is centered or forward-filled from the future);
* text features use posts/articles whose *information date* maps to t, i.e.
  published before the exchange close of day t (see
  ``app.utils.timeutils.information_date``);
* the target is ``log(close[t+1] / close[t])`` — the only forward-looking
  column, and it is never used as an input.

Tree models are scale-invariant, so no global scaler is fitted; any future
scaler must be fitted inside the walk-forward loop on training rows only.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from app.utils.timeutils import information_date

PRICE_FEATURES = [
    "ret_1", "ret_5", "ret_10", "ret_20", "ma_ratio_5", "ma_ratio_10", "ma_ratio_20",
    "rsi_14", "vol_10", "vol_20", "hl_range", "oc_ret", "volume_z20",
]
SENTIMENT_FEATURES = [
    "social_sent", "social_sent_ew", "news_sent", "mentions_log", "bull_ratio", "bear_ratio",
    "sent_momentum", "has_sentiment",
]
ALL_FEATURES = PRICE_FEATURES + SENTIMENT_FEATURES


def rsi(close: pd.Series, window: int = 14) -> pd.Series:
    delta = close.diff()
    gain = delta.clip(lower=0).ewm(alpha=1 / window, adjust=False, min_periods=window).mean()
    loss = (-delta.clip(upper=0)).ewm(alpha=1 / window, adjust=False, min_periods=window).mean()
    rs = gain / loss.replace(0, np.nan)
    return (100 - 100 / (1 + rs)).fillna(50.0)


def price_features(prices: pd.DataFrame) -> pd.DataFrame:
    df = prices.copy().sort_values("date").reset_index(drop=True)
    df["date"] = pd.to_datetime(df["date"])
    c = df["close"].astype(float)
    logret = np.log(c / c.shift(1))
    df["ret_1"] = logret
    for w in (5, 10, 20):
        df[f"ret_{w}"] = np.log(c / c.shift(w))
    for w in (5, 10, 20):
        df[f"ma_ratio_{w}"] = c / c.rolling(w).mean() - 1
    df["rsi_14"] = rsi(c, 14)
    df["vol_10"] = logret.rolling(10).std()
    df["vol_20"] = logret.rolling(20).std()
    df["hl_range"] = (df["high"] - df["low"]) / c
    df["oc_ret"] = c / df["open"] - 1
    v = df["volume"].astype(float)
    df["volume_z20"] = (v - v.rolling(20).mean()) / v.rolling(20).std().replace(0, np.nan)
    df["target"] = np.log(c.shift(-1) / c)
    df["next_close"] = c.shift(-1)
    return df


def daily_sentiment(sent: pd.DataFrame, trading_days: pd.Series, close_time_utc: str) -> pd.DataFrame:
    """Aggregate per-document sentiment onto trading days without look-ahead.

    ``sent`` columns: observed_at (naive UTC), content_type, score, label,
    engagement_weight, relevance.
    """
    cols = ["date", *SENTIMENT_FEATURES]
    if sent is None or sent.empty:
        return pd.DataFrame(columns=cols)
    s = sent.copy()
    s["info_date"] = pd.to_datetime([information_date(ts, close_time_utc) for ts in s["observed_at"]])
    days = pd.to_datetime(pd.Series(trading_days)).sort_values().reset_index(drop=True)
    # Roll each information date forward to the first trading day >= it.
    idx = days.searchsorted(s["info_date"], side="left")
    s = s[idx < len(days)].copy()  # info that only becomes usable after the last close is excluded
    if s.empty:
        return pd.DataFrame(columns=cols)
    s["date"] = days.iloc[idx[idx < len(days)]].values
    s["w"] = s["engagement_weight"] * s["relevance"]

    def agg(g: pd.DataFrame) -> pd.Series:
        soc = g[g["content_type"] == "social"]
        news = g[g["content_type"] == "news"]
        n = len(soc)
        return pd.Series({
            "social_sent": soc["score"].mean() if n else 0.0,
            "social_sent_ew": np.average(soc["score"], weights=soc["w"]) if n else 0.0,
            "news_sent": news["score"].mean() if len(news) else 0.0,
            "mentions": n,
            "bull_ratio": (soc["label"] == "positive").mean() if n else 0.0,
            "bear_ratio": (soc["label"] == "negative").mean() if n else 0.0,
        })

    daily = s.groupby("date").apply(agg, include_groups=False).reset_index()
    daily["mentions_log"] = np.log1p(daily["mentions"])
    daily["has_sentiment"] = 1.0
    return daily.drop(columns=["mentions"])


def build_feature_frame(prices: pd.DataFrame, sent: pd.DataFrame | None, close_time_utc: str) -> pd.DataFrame:
    df = price_features(prices)
    daily = daily_sentiment(sent if sent is not None else pd.DataFrame(), df["date"], close_time_utc)
    if not daily.empty:
        daily["date"] = pd.to_datetime(daily["date"])
        df = df.merge(daily, on="date", how="left")
    for col in SENTIMENT_FEATURES:
        if col not in df:
            df[col] = 0.0
    df[SENTIMENT_FEATURES] = df[SENTIMENT_FEATURES].fillna(0.0)
    # Sentiment momentum: EW sentiment over last 3 sessions minus the 3 before (backward only)
    ew = df["social_sent_ew"]
    df["sent_momentum"] = ew.rolling(3, min_periods=1).mean() - ew.shift(3).rolling(3, min_periods=1).mean()
    df["sent_momentum"] = df["sent_momentum"].fillna(0.0)
    df = df.replace([np.inf, -np.inf], np.nan)
    # Drop warm-up rows where backward windows are incomplete (keep the last row: target is NaN)
    return df.dropna(subset=PRICE_FEATURES).reset_index(drop=True)
