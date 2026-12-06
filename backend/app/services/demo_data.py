"""SAMPLE DATA GENERATOR (DATA_MODE=demo only).

Produces synthetic prices, social posts and news so the full pipeline
(sentiment -> extraction -> features -> walk-forward models -> reports) can be
exercised without API keys. Everything produced here is stored with
``dataset='demo'``, URLs point at the reserved ``.invalid`` TLD, and the UI
shows a persistent SAMPLE DATA banner. Nothing here is presented as market fact.

Design choice: synthetic post sentiment depends only on *past* synthetic
returns (crowds chase recent moves). No future information is planted, so the
models cannot "discover" an artificial edge in demo mode.
"""
from __future__ import annotations

import hashlib
from datetime import date, datetime, timedelta

import numpy as np
import pandas as pd

from app.utils.timeutils import utcnow

# Indicative starting levels for the random walk. Synthetic; not quotes.
_BASE = {
    "0700.HK": 420.0, "9988.HK": 95.0, "0005.HK": 72.0, "1299.HK": 60.0, "3690.HK": 140.0,
    "005930.KS": 72000.0, "000660.KS": 180000.0, "035420.KS": 190000.0,
    "005380.KS": 230000.0, "035720.KS": 42000.0,
}


def _rng(*keys: str) -> np.random.Generator:
    seed = int(hashlib.sha256("|".join(keys).encode()).hexdigest()[:8], 16)
    return np.random.default_rng(seed)


def demo_prices(ticker: str, years: int = 3, end: date | None = None) -> pd.DataFrame:
    end = end or utcnow().date()
    days = pd.bdate_range(end=end - timedelta(days=1), periods=int(252 * years))
    rng = _rng("prices", ticker)
    vol = 0.018 if ticker.endswith(".HK") else 0.02
    # GARCH-lite: volatility clustering via a slowly varying scale
    scale = np.exp(np.cumsum(rng.normal(0, 0.03, len(days))) * 0.15)
    rets = rng.standard_t(5, len(days)) * vol * 0.75 * scale / np.mean(scale) + 0.0002
    close = _BASE.get(ticker, 100.0) * np.exp(np.cumsum(rets))
    open_ = close * np.exp(rng.normal(0, vol / 3, len(days)))
    high = np.maximum(open_, close) * (1 + np.abs(rng.normal(0, vol / 2, len(days))))
    low = np.minimum(open_, close) * (1 - np.abs(rng.normal(0, vol / 2, len(days))))
    volume = rng.lognormal(16 if ticker.endswith(".HK") else 14, 0.4, len(days))
    tick = 0.01 if ticker.endswith(".HK") else 50
    rnd = lambda x: np.round(x / tick) * tick  # noqa: E731
    return pd.DataFrame({
        "date": days.date, "open": rnd(open_), "high": rnd(high), "low": rnd(low),
        "close": rnd(close), "adj_close": rnd(close), "volume": np.round(volume),
    })


_TEMPLATES = {
    "zh": {
        "bull": ["{n} 業績勁，睇好後市，目標 {r}", "{n} 企穩 {s} 支持位，可以分注吸", "{n} 回購又嚟，好友入場",
                 "揸住 {n} 長線，今次突破 {r} 阻力就起飛", "{n} 估值偏低，繼續加倉"],
        "bear": ["{n} 跌穿 {s} 就要止蝕", "{n} 監管風險未完，沽住先", "{n} 成交萎縮，{r} 阻力太大",
                 "{n} 盈利預警，諗住減持", "淡友睇 {n} 再試 {s}"],
        "neu": ["{n} 今日橫行，等業績先", "大家點睇 {n}？", "{n} 成交一般，觀望中"],
    },
    "ko": {
        "bull": ["{n} 실적 좋다 목표가 {r} 간다", "{n} {s} 지지선 확인, 매수", "{n} 외국인 순매수 지속, 상승 기대",
                 "{n} 저평가 구간, 추가 매수", "{n} {r} 저항 돌파하면 급등"],
        "bear": ["{n} {s} 깨지면 손절", "{n} 고점 신호, 매도합니다", "{n} 실적 우려, 하락 예상",
                 "{n} {r} 저항 못 뚫고 밀림", "{n} 공매도 증가 조심"],
        "neu": ["{n} 오늘 보합, 관망", "{n} 어떻게 보세요?", "{n} 거래량 평범"],
    },
}

_NEWS = {
    "pos": ["{n} beats quarterly revenue expectations as core segment grows",
            "{n} announces expanded share buyback programme",
            "Analysts raise price targets on {n} after strong guidance",
            "{n} secures major partnership, shares gain"],
    "neg": ["{n} shares slide as regulators open review",
            "{n} warns of margin pressure amid weaker demand",
            "Brokers cut {n} outlook on slowing growth",
            "{n} faces lawsuit over data practices"],
    "neu": ["{n} to hold annual general meeting next month",
            "{n} appoints new chief financial officer",
            "What to watch as {n} reports earnings"],
}


def demo_social_posts(asset: dict, prices: pd.DataFrame, platforms: list[str], days: int = 10,
                      now: datetime | None = None) -> list[dict]:
    now = now or utcnow()
    lang = "zh" if asset["ticker"].endswith(".HK") else "ko"
    rng = _rng("social", asset["ticker"], now.strftime("%Y%m%d"))
    closes = prices.set_index(pd.to_datetime(prices["date"]))["close"]
    posts = []
    for platform in platforms:
        n = int(rng.integers(25, 70))
        for i in range(n):
            ts = now - timedelta(seconds=float(rng.uniform(0, days * 86400)))
            past = closes[closes.index < pd.Timestamp(ts.date())]
            last = float(past.iloc[-1]) if len(past) else float(closes.iloc[-1])
            mom = float(past.iloc[-1] / past.iloc[-6] - 1) if len(past) > 6 else 0.0
            p_bull = float(np.clip(0.38 + mom * 6, 0.12, 0.75))
            kind = rng.choice(["bull", "bear", "neu"], p=[p_bull, (1 - p_bull) * 0.7, (1 - p_bull) * 0.3])
            tick = 0.1 if lang == "zh" else 100
            s = round(last * float(rng.uniform(0.93, 0.98)) / tick) * tick
            r = round(last * float(rng.uniform(1.03, 1.08)) / tick) * tick
            fmt = (lambda v: f"{v:.1f}") if lang == "zh" else (lambda v: f"{int(v):,}")
            text = str(rng.choice(_TEMPLATES[lang][kind])).format(n=asset["name_local"], s=fmt(s), r=fmt(r))
            followers = int(rng.lognormal(7, 1.6)) if platform == "telegram" else None
            posts.append({
                "platform": platform, "external_id": f"demo-{platform}-{asset['ticker']}-{i}",
                "author": f"demo_user_{int(rng.integers(1, 400))}", "text": text,
                "url": f"https://{platform}.demo.invalid/{asset['local_code']}/{i}",
                "posted_at": ts.replace(microsecond=0),
                "likes": int(rng.lognormal(1.5, 1.3)), "reposts": int(rng.lognormal(0.3, 1.0)),
                "replies": int(rng.lognormal(1.0, 1.0)), "views": int(rng.lognormal(6, 1.2)),
                "follower_count": followers, "hinted_ticker": asset["ticker"],
            })
    return posts


def demo_news(asset: dict, days: int = 10, now: datetime | None = None) -> list[dict]:
    now = now or utcnow()
    rng = _rng("news", asset["ticker"], now.strftime("%Y%m%d"))
    out = []
    for i in range(int(rng.integers(5, 11))):
        kind = rng.choice(["pos", "neg", "neu"], p=[0.4, 0.35, 0.25])
        title = str(rng.choice(_NEWS[kind])).format(n=asset["name"])
        ts = now - timedelta(seconds=float(rng.uniform(0, days * 86400)))
        out.append({
            "url": f"https://news.demo.invalid/{asset['local_code']}/{i}",
            "title": title, "publishedDate": ts.isoformat(), "author": "Demo Newswire",
            "text": f"[SAMPLE ARTICLE] {title}. This synthetic article exists only to exercise the pipeline.",
            "summary": f"[SAMPLE] {title}.",
        })
    return out
