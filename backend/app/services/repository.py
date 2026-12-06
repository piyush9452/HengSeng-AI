from __future__ import annotations

import pandas as pd
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.universe import load_universe
from app.models.orm import Asset, Exchange, MarketPrice, SentimentResult


def seed_universe(db: Session) -> None:
    exchanges, assets = load_universe()
    by_code = {e.code: e for e in db.scalars(select(Exchange))}
    for e in exchanges:
        if e["code"] not in by_code:
            obj = Exchange(**e)
            db.add(obj)
            by_code[e["code"]] = obj
    db.flush()
    existing = {a.ticker: a for a in db.scalars(select(Asset))}
    for a in assets:
        fields = {k: v for k, v in a.items() if k != "exchange"}
        if a["ticker"] in existing:
            for k, v in fields.items():
                setattr(existing[a["ticker"]], k, v)
        else:
            db.add(Asset(exchange_id=by_code[a["exchange"]].id, **fields))
    db.flush()


def asset_dicts(db: Session, exchange_codes: list[str] | None = None) -> list[dict]:
    q = select(Asset, Exchange).join(Exchange).where(Asset.active.is_(True))
    if exchange_codes:
        q = q.where(Exchange.code.in_(exchange_codes))
    return [
        {"id": a.id, "ticker": a.ticker, "local_code": a.local_code, "name": a.name,
         "name_local": a.name_local, "aliases": a.aliases or [], "exchange": e.code,
         "close_time_utc": e.close_time_utc, "currency": e.currency}
        for a, e in db.execute(q.order_by(Exchange.code, Asset.ticker))
    ]


def prices_frame(db: Session, asset_id: int, dataset: str) -> pd.DataFrame:
    rows = db.scalars(
        select(MarketPrice).where(MarketPrice.asset_id == asset_id, MarketPrice.dataset == dataset)
        .order_by(MarketPrice.date)
    ).all()
    return pd.DataFrame([{"date": r.date, "open": r.open, "high": r.high, "low": r.low, "close": r.close,
                          "volume": r.volume} for r in rows])


def sentiment_frame(db: Session, asset_id: int, dataset: str) -> pd.DataFrame:
    rows = db.scalars(
        select(SentimentResult).where(SentimentResult.asset_id == asset_id, SentimentResult.dataset == dataset)
    ).all()
    return pd.DataFrame([{"observed_at": r.observed_at, "content_type": r.content_type, "score": r.score,
                          "label": r.label, "engagement_weight": r.engagement_weight,
                          "relevance": r.relevance, "source_platform": r.source_platform} for r in rows])
