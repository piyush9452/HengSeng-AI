from __future__ import annotations

from datetime import timedelta
from typing import Literal

import numpy as np
from fastapi import APIRouter, Depends, Query
from sqlalchemy import and_, func, select
from sqlalchemy.orm import Session

from app.api.deps import dataset, meta
from app.database.session import get_db
from app.models.orm import Asset, Exchange, NewsArticle, SentimentResult, SocialPost
from app.schemas.api import RANGE_HOURS, NewsArticleOut, Page, RangeParam, SocialPostOut
from app.services import analytics
from app.utils.timeutils import utcnow

router = APIRouter(prefix="/api", tags=["content"])


def _sent_join(content_type: str, id_col):
    return and_(SentimentResult.content_type == content_type, SentimentResult.content_id == id_col)


@router.get("/social/posts", response_model=Page[SocialPostOut])
def social_posts(
    exchange: Literal["HKEX", "KRX"] | None = None,
    ticker: str | None = None,
    platform: str | None = None,
    sentiment: Literal["positive", "negative", "neutral"] | None = None,
    range: RangeParam = "10d",
    sort: Literal["recent", "engagement"] = "recent",
    page: int = Query(1, ge=1),
    page_size: int = Query(25, ge=1, le=100),
    db: Session = Depends(get_db),
):
    since = utcnow() - timedelta(hours=RANGE_HOURS[range])
    q = (select(SocialPost, Asset, Exchange, SentimentResult)
         .join(Asset, SocialPost.asset_id == Asset.id).join(Exchange)
         .outerjoin(SentimentResult, _sent_join("social", SocialPost.id))
         .where(SocialPost.dataset == dataset(), SocialPost.posted_at >= since))
    if exchange:
        q = q.where(Exchange.code == exchange)
    if ticker:
        q = q.where(Asset.ticker == ticker.upper())
    if platform:
        q = q.where(SocialPost.source_platform == platform)
    if sentiment:
        q = q.where(SentimentResult.label == sentiment)
    total = db.scalar(select(func.count()).select_from(q.subquery()))
    order = SentimentResult.engagement_weight.desc() if sort == "engagement" else SocialPost.posted_at.desc()
    rows = db.execute(q.order_by(order).offset((page - 1) * page_size).limit(page_size)).all()
    data = [SocialPostOut(
        id=p.id, ticker=a.ticker, asset_name=a.name, exchange=e.code, source_platform=p.source_platform,
        author=p.author, text=p.text, url=p.url, language=p.language, posted_at=p.posted_at, likes=p.likes,
        reposts=p.reposts, replies=p.replies, views=p.views, follower_count=p.follower_count,
        sentiment_label=s.label if s else None, sentiment_score=s.score if s else None,
        sentiment_model=s.model if s else None, engagement_weight=s.engagement_weight if s else None,
    ) for p, a, e, s in rows]
    return Page(meta=meta(), data=data, page=page, page_size=page_size, total=total or 0)


@router.get("/social/summary")
def social_summary(exchange: Literal["HKEX", "KRX"] | None = None, range: RangeParam = "10d",
                   db: Session = Depends(get_db)):
    hours = RANGE_HOURS[range]
    snaps = analytics.asset_snapshots(db, dataset(), hours, exchange)
    q = select(Asset.id, Asset.ticker).join(Exchange)
    if exchange:
        q = q.where(Exchange.code == exchange)
    tick = dict(db.execute(q).all())
    df = analytics.sentiment_df(db, dataset(), utcnow() - timedelta(hours=hours), list(tick))
    df = df[df["content_type"] == "social"]
    sources, source_timeline = [], []
    if len(df):
        for plat, g in df.groupby("platform"):
            sources.append({"platform": plat, "posts": int(len(g)), "assets": int(g["asset_id"].nunique()),
                            "sentiment": round(float(g["score"].mean()), 4),
                            "engagement_weighted": round(float(np.average(g["score"], weights=g["w"])), 4),
                            "positive": int((g["label"] == "positive").sum()),
                            "negative": int((g["label"] == "negative").sum()),
                            "neutral": int((g["label"] == "neutral").sum())})
        df["bucket"] = df["observed_at"].dt.floor("h" if hours <= 72 else "6h" if hours <= 168 else "D")
        for b, g in df.groupby("bucket"):
            row = {"t": b.isoformat()}
            for plat, pg in g.groupby("platform"):
                row[plat] = round(float(np.average(pg["score"], weights=pg["w"])), 4)
                row[f"{plat}_n"] = int(len(pg))
            source_timeline.append(row)
    ranked = sorted(snaps, key=lambda s: -s["mentions"])
    trending = sorted([s for s in snaps if s["mention_change_pct"] is not None],
                      key=lambda s: -s["mention_change_pct"])
    with_sent = [s for s in snaps if s["engagement_weighted_sentiment"] is not None]
    pick = lambda s: {k: s[k] for k in ("ticker", "name", "name_local", "exchange", "mentions",  # noqa: E731
                                        "engagement_weighted_sentiment", "social_sentiment", "mention_change_pct",
                                        "sentiment_momentum", "bullish", "bearish", "neutral")}
    return {"meta": meta(), "data": {
        "mention_ranking": [pick(s) for s in ranked],
        "trending": [pick(s) for s in trending[:5]],
        "most_bullish": [pick(s) for s in sorted(with_sent, key=lambda s: -s["engagement_weighted_sentiment"])[:5]],
        "most_bearish": [pick(s) for s in sorted(with_sent, key=lambda s: s["engagement_weighted_sentiment"])[:5]],
        "sources": sources, "source_timeline": source_timeline,
    }}


def news_query(db: Session, asset_id: int | None = None, exchange: str | None = None,
               sentiment: str | None = None, since=None, page: int = 1, page_size: int = 20,
               sort: str = "recent"):
    q = (select(NewsArticle, Asset, SentimentResult).join(Asset, NewsArticle.asset_id == Asset.id).join(Exchange)
         .outerjoin(SentimentResult, _sent_join("news", NewsArticle.id))
         .where(NewsArticle.dataset == dataset()))
    if asset_id:
        q = q.where(NewsArticle.asset_id == asset_id)
    if exchange:
        q = q.where(Exchange.code == exchange)
    if sentiment:
        q = q.where(SentimentResult.label == sentiment)
    if since:
        q = q.where(NewsArticle.published_at >= since)
    total = db.scalar(select(func.count()).select_from(q.subquery())) or 0
    if sort == "influence":  # |sentiment| x relevance
        order = (func.abs(SentimentResult.score) * NewsArticle.relevance).desc()
    else:
        order = NewsArticle.published_at.desc()
    rows = db.execute(q.order_by(order).offset((page - 1) * page_size).limit(page_size)).all()
    data = [NewsArticleOut(
        id=n.id, ticker=a.ticker, asset_name=a.name, title=n.title, url=n.url, source_domain=n.source_domain,
        author=n.author, published_at=n.published_at, excerpt=n.excerpt, ai_summary=n.ai_summary,
        events=n.events or [], sentiment_label=s.label if s else None, sentiment_score=s.score if s else None,
        sentiment_model=s.model if s else None) for n, a, s in rows]
    return data, total


@router.get("/news", response_model=Page[NewsArticleOut])
def news_feed(exchange: Literal["HKEX", "KRX"] | None = None, ticker: str | None = None,
              sentiment: Literal["positive", "negative", "neutral"] | None = None,
              sort: Literal["recent", "influence"] = "recent", range: RangeParam = "10d",
              page: int = Query(1, ge=1), page_size: int = Query(20, ge=1, le=100), db: Session = Depends(get_db)):
    asset_id = None
    if ticker:
        asset_id = db.scalar(select(Asset.id).where(Asset.ticker == ticker.upper()))
    since = utcnow() - timedelta(hours=RANGE_HOURS[range])
    data, total = news_query(db, asset_id, exchange, sentiment, since, page, page_size, sort)
    return Page(meta=meta(), data=data, page=page, page_size=page_size, total=total)


@router.get("/news/summary")
def news_summary(exchange: Literal["HKEX", "KRX"] | None = None, range: RangeParam = "10d",
                 db: Session = Depends(get_db)):
    hours = RANGE_HOURS[range]
    snaps = analytics.asset_snapshots(db, dataset(), hours, exchange)
    since = utcnow() - timedelta(hours=hours)
    q = (select(NewsArticle.events, SentimentResult.label).join(Asset, NewsArticle.asset_id == Asset.id)
         .join(Exchange).outerjoin(SentimentResult, _sent_join("news", NewsArticle.id))
         .where(NewsArticle.dataset == dataset(), NewsArticle.published_at >= since))
    if exchange:
        q = q.where(Exchange.code == exchange)
    dist = {"positive": 0, "negative": 0, "neutral": 0}
    events: dict[str, int] = {}
    for evs, label in db.execute(q):
        if label:
            dist[label] += 1
        for ev in evs or []:
            events[ev] = events.get(ev, 0) + 1
    divergence = sorted([{"ticker": s["ticker"], "name": s["name"], "social": s["engagement_weighted_sentiment"],
                          "news": s["news_sentiment"], "divergence": s["divergence"]}
                         for s in snaps if s["divergence"] is not None], key=lambda x: -abs(x["divergence"]))
    return {"meta": meta(), "data": {
        "distribution": dist, "events": sorted(events.items(), key=lambda kv: -kv[1]),
        "per_asset": [{"ticker": s["ticker"], "name": s["name"], "news_count": s["news_count"],
                       "news_sentiment": s["news_sentiment"]} for s in snaps],
        "divergence": divergence,
    }}
