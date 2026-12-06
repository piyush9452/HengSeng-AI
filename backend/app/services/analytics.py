"""Read-side analytics shared by the API and the Reporting Agent.

Sentiment conventions
---------------------
* document score s in [-1, 1] (p_pos - p_neg);
* social sentiment = mean s; engagement-weighted = sum(w*r*s)/sum(w*r) with
  w = engagement weight (capped), r = ticker relevance;
* overall = 0.6 * engagement-weighted social + 0.4 * news (falls back to
  whichever is available);
* direction: > +0.10 bullish, < -0.10 bearish, otherwise neutral.
"""
from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timedelta

import numpy as np
import pandas as pd
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.orm import (
    Asset,
    Exchange,
    IngestionLog,
    MarketPrice,
    ModelRun,
    NewsArticle,
    Prediction,
    SentimentResult,
    SocialPost,
)
from app.utils.timeutils import utcnow

DIR_BAND = 0.10
MIN_BASE = 5  # minimum prior-window mentions for a growth rate


def direction(score: float | None) -> str | None:
    if score is None:
        return None
    return "bullish" if score > DIR_BAND else "bearish" if score < -DIR_BAND else "neutral"


def _r(x, n=4):
    return None if x is None or (isinstance(x, float) and np.isnan(x)) else round(float(x), n)


def sentiment_df(db: Session, dataset: str, since: datetime, asset_ids: list[int] | None = None) -> pd.DataFrame:
    q = select(SentimentResult).where(SentimentResult.dataset == dataset, SentimentResult.observed_at >= since)
    if asset_ids is not None:
        q = q.where(SentimentResult.asset_id.in_(asset_ids))
    rows = db.scalars(q).all()
    return pd.DataFrame([{
        "asset_id": r.asset_id, "content_type": r.content_type, "platform": r.source_platform,
        "observed_at": r.observed_at, "score": r.score, "label": r.label,
        "w": r.engagement_weight * r.relevance, "model": r.model,
    } for r in rows], columns=["asset_id", "content_type", "platform", "observed_at", "score", "label", "w",
                               "model"])


def _agg(df: pd.DataFrame) -> dict:
    soc = df[df["content_type"] == "social"]
    news = df[df["content_type"] == "news"]
    social = soc["score"].mean() if len(soc) else None
    ew = float(np.average(soc["score"], weights=soc["w"])) if len(soc) else None
    news_s = news["score"].mean() if len(news) else None
    if ew is not None and news_s is not None:
        overall = 0.6 * ew + 0.4 * news_s
    else:
        overall = ew if ew is not None else news_s
    return {
        "mentions": int(len(soc)), "news_count": int(len(news)),
        "social_sentiment": _r(social), "engagement_weighted_sentiment": _r(ew),
        "news_sentiment": _r(news_s), "overall_sentiment": _r(overall),
        "bullish": int((soc["label"] == "positive").sum()), "bearish": int((soc["label"] == "negative").sum()),
        "neutral": int((soc["label"] == "neutral").sum()),
    }


def current_selected_runs(db: Session, dataset: str) -> dict[int, ModelRun]:
    """Selected (validation-best) model run of the most recent training batch, per asset."""
    out: dict[int, ModelRun] = {}
    for r in db.scalars(select(ModelRun).where(ModelRun.dataset == dataset, ModelRun.is_selected.is_(True))
                        .order_by(ModelRun.started_at)):
        out[r.asset_id] = r  # later batches overwrite earlier ones
    return out


def latest_forecasts(db: Session, dataset: str) -> dict[int, dict]:
    """Latest forecast of the currently selected model for each asset."""
    sel = current_selected_runs(db, dataset)
    out = {}
    for asset_id, run in sel.items():
        p = db.scalars(select(Prediction).where(Prediction.model_run_id == run.id, Prediction.kind == "forecast")
                       .order_by(Prediction.as_of_date.desc()).limit(1)).first()
        if p:
            out[asset_id] = {
                "model": run.model_name, "as_of_date": p.as_of_date.isoformat(),
                "target_date": p.target_date.isoformat(), "base_close": p.base_close,
                "predicted_close": _r(p.predicted_close, 4), "predicted_return": _r(p.predicted_return, 5),
                "direction": p.direction, "confidence": p.confidence, "created_at": p.created_at.isoformat(),
                "test_metrics": run.metrics.get("test", {}),
                "beats_baseline": (run.metrics.get("test", {}).get("mae_skill_vs_baseline") or 0) > 0,
            }
    return out


def last_two_closes(db: Session, dataset: str) -> dict[int, list[MarketPrice]]:
    out: dict[int, list[MarketPrice]] = {}
    sub = select(MarketPrice.asset_id, func.max(MarketPrice.date).label("d")).where(
        MarketPrice.dataset == dataset).group_by(MarketPrice.asset_id).subquery()
    for asset_id, d in db.execute(select(sub.c.asset_id, sub.c.d)):
        rows = db.scalars(select(MarketPrice).where(MarketPrice.asset_id == asset_id, MarketPrice.dataset == dataset,
                                                    MarketPrice.date <= d)
                          .order_by(MarketPrice.date.desc()).limit(2)).all()
        out[asset_id] = rows
    return out


def asset_snapshots(db: Session, dataset: str, hours: int = 240, exchange: str | None = None) -> list[dict]:
    now = utcnow()
    since = now - timedelta(hours=hours)
    q = select(Asset, Exchange).join(Exchange).where(Asset.active.is_(True))
    if exchange:
        q = q.where(Exchange.code == exchange)
    pairs = db.execute(q.order_by(Exchange.code, Asset.ticker)).all()
    ids = [a.id for a, _ in pairs]
    sdf = sentiment_df(db, dataset, now - timedelta(hours=2 * hours), ids)
    cur, prev = sdf[sdf["observed_at"] >= since], sdf[sdf["observed_at"] < since]
    closes = last_two_closes(db, dataset)
    fcs = latest_forecasts(db, dataset)
    out = []
    for a, e in pairs:
        g = _agg(cur[cur["asset_id"] == a.id])
        prev_g = _agg(prev[prev["asset_id"] == a.id])
        half = cur[(cur["asset_id"] == a.id) & (cur["content_type"] == "social")]
        mid = since + (now - since) / 2
        first, second = half[half["observed_at"] < mid], half[half["observed_at"] >= mid]
        momentum = (second["score"].mean() - first["score"].mean()) if len(first) and len(second) else None
        c = closes.get(a.id, [])
        price = c[0].close if c else None
        change = (c[0].close / c[1].close - 1) if len(c) == 2 else None
        out.append({
            "ticker": a.ticker, "name": a.name, "name_local": a.name_local, "exchange": e.code,
            "currency": e.currency, "sector": a.sector,
            "price": _r(price, 4), "price_date": c[0].date.isoformat() if c else None,
            "change_pct": _r(change * 100 if change is not None else None, 3),
            **g, "direction": direction(g["overall_sentiment"]),
            # Growth vs the prior equal window; suppressed on tiny bases (< MIN_BASE posts) where % change is noise.
            "mention_change_pct": _r((g["mentions"] / prev_g["mentions"] - 1) * 100, 1)
            if prev_g["mentions"] >= MIN_BASE else None,
            "sentiment_momentum": _r(momentum),
            "divergence": _r(g["engagement_weighted_sentiment"] - g["news_sentiment"])
            if g["engagement_weighted_sentiment"] is not None and g["news_sentiment"] is not None else None,
            "prediction": fcs.get(a.id),
        })
    return out


def _bucket(df: pd.DataFrame, hours: int) -> pd.Series:
    freq = "h" if hours <= 72 else "D"
    if hours > 72:
        freq = "6h" if hours <= 168 else "D"
    return df["observed_at"].dt.floor(freq)


def overview(db: Session, dataset: str, hours: int, exchange: str | None) -> dict:
    now = utcnow()
    since = now - timedelta(hours=hours)
    snaps = asset_snapshots(db, dataset, hours, exchange)
    q = select(Asset.id, Exchange.code).join(Exchange)
    if exchange:
        q = q.where(Exchange.code == exchange)
    asset_ex = dict(db.execute(q).all())
    sdf = sentiment_df(db, dataset, since, list(asset_ex))
    sdf["exchange"] = sdf["asset_id"].map(asset_ex)

    timeline = []
    if len(sdf):
        sdf["bucket"] = _bucket(sdf, hours)
        soc = sdf[sdf["content_type"] == "social"]
        for b, g in soc.groupby("bucket"):
            row = {"t": b.isoformat(), "mentions": int(len(g)),
                   "bullish": int((g["label"] == "positive").sum()),
                   "bearish": int((g["label"] == "negative").sum()),
                   "social_sentiment": _r(np.average(g["score"], weights=g["w"]))}
            for plat, pg in g.groupby("platform"):
                row[f"src_{plat}"] = int(len(pg))
            timeline.append(row)
        news = sdf[sdf["content_type"] == "news"]
        nb = {b.isoformat(): _r(g["score"].mean()) for b, g in news.groupby("bucket")}
        for row in timeline:
            row["news_sentiment"] = nb.get(row["t"])

    dist = {"positive": 0, "negative": 0, "neutral": 0}
    by_type = {}
    for ct in ("social", "news"):
        sub = sdf[sdf["content_type"] == ct]
        by_type[ct] = {lbl: int((sub["label"] == lbl).sum()) for lbl in dist}
        for lbl in dist:
            dist[lbl] += by_type[ct][lbl]

    exchanges = []
    for code in sorted(set(asset_ex.values())):
        g = _agg(sdf[sdf["exchange"] == code]) if len(sdf) else _agg(sdf)
        exchanges.append({"exchange": code, **g, "direction": direction(g["overall_sentiment"])})

    total = _agg(sdf)
    bull, bear = total["bullish"], total["bearish"]
    runs = [r for aid, r in current_selected_runs(db, dataset).items() if aid in asset_ex]
    accs = [r.metrics["test"]["directional_accuracy"] for r in runs
            if r.metrics.get("test", {}).get("directional_accuracy") is not None]
    skill = [r.metrics["test"].get("mae_skill_vs_baseline") for r in runs
             if r.metrics.get("test", {}).get("mae_skill_vs_baseline") is not None]
    last_ing = db.scalar(select(func.max(IngestionLog.finished_at)).where(IngestionLog.dataset == dataset,
                                                                         IngestionLog.agent == "orchestrator"))
    last_post = db.scalar(select(func.max(SocialPost.ingested_at)).where(SocialPost.dataset == dataset))
    return {
        "kpis": {
            "assets_monitored": len(snaps),
            "social_mentions": total["mentions"],
            "news_articles": total["news_count"],
            "overall_sentiment": total["overall_sentiment"],
            "overall_direction": direction(total["overall_sentiment"]),
            "bullish_posts": bull, "bearish_posts": bear,
            "bull_bear_ratio": _r(bull / bear, 3) if bear else None,
            "model_directional_accuracy": _r(np.mean(accs)) if accs else None,
            "model_mae_skill_vs_baseline": _r(np.mean(skill)) if skill else None,
            "models_evaluated": len(runs),
            "last_ingestion_at": (last_ing or last_post).isoformat() if (last_ing or last_post) else None,
        },
        "sentiment_distribution": dist,
        "sentiment_distribution_by_type": by_type,
        "timeline": timeline,
        "news_vs_social": [{"ticker": s["ticker"], "name": s["name"], "social": s["engagement_weighted_sentiment"],
                            "news": s["news_sentiment"]} for s in snaps],
        "exchanges": exchanges,
        "assets": snaps,
    }


def sentiment_heatmap(db: Session, dataset: str, exchange: str, days: int = 10) -> dict:
    now = utcnow()
    pairs = db.execute(select(Asset.id, Asset.ticker).join(Exchange).where(Exchange.code == exchange)).all()
    sdf = sentiment_df(db, dataset, now - timedelta(days=days), [i for i, _ in pairs])
    sdf = sdf[sdf["content_type"] == "social"]
    dates = [(now - timedelta(days=d)).date().isoformat() for d in range(days - 1, -1, -1)]
    cells = []
    for aid, ticker in pairs:
        g = sdf[sdf["asset_id"] == aid]
        by_day = defaultdict(list)
        for r in g.itertuples():
            by_day[r.observed_at.date().isoformat()].append((r.score, r.w))
        for d in dates:
            vals = by_day.get(d, [])
            score = float(np.average([v[0] for v in vals], weights=[v[1] for v in vals])) if vals else None
            cells.append({"ticker": ticker, "date": d, "sentiment": _r(score), "mentions": len(vals)})
    return {"dates": dates, "tickers": [t for _, t in pairs], "cells": cells}


def model_summary(db: Session, dataset: str, exchange: str | None = None) -> list[dict]:
    q = (select(ModelRun, Asset, Exchange).join(Asset, ModelRun.asset_id == Asset.id).join(Exchange)
         .where(ModelRun.dataset == dataset))
    if exchange:
        q = q.where(Exchange.code == exchange)
    latest_batch: dict[int, str] = {}
    rows = db.execute(q.order_by(ModelRun.started_at.desc())).all()
    for run, a, _ in rows:
        latest_batch.setdefault(a.id, run.batch_id)
    out = []
    for run, a, e in rows:
        if run.batch_id != latest_batch[a.id]:
            continue
        out.append({
            "run_id": run.id, "ticker": a.ticker, "name": a.name, "exchange": e.code, "model": run.model_name,
            "selected": run.is_selected, "params": run.params, "metrics": run.metrics,
            "train": [str(run.train_start), str(run.train_end)], "validation": [str(run.val_start), str(run.val_end)],
            "test": [str(run.test_start), str(run.test_end)], "n_train": run.n_train, "n_val": run.n_val,
            "n_test": run.n_test, "feature_importance": dict(list((run.feature_importance or {}).items())[:12]),
            "notes": run.notes, "trained_at": run.finished_at.isoformat() if run.finished_at else None,
        })
    return out


def anomalies(snaps: list[dict]) -> list[dict]:
    out = []
    for s in snaps:
        if s["divergence"] is not None and abs(s["divergence"]) >= 0.35:
            out.append({"ticker": s["ticker"], "type": "sentiment_divergence", "value": s["divergence"],
                        "message": f"{s['name']}: social sentiment ({s['engagement_weighted_sentiment']:+.2f}) "
                                   f"diverges from news ({s['news_sentiment']:+.2f})."})
        if s["mention_change_pct"] is not None and s["mention_change_pct"] >= 100 and s["mentions"] >= 10:
            out.append({"ticker": s["ticker"], "type": "mention_spike", "value": s["mention_change_pct"],
                        "message": f"{s['name']}: mentions up {s['mention_change_pct']:.0f}% vs prior window."})
        if s["sentiment_momentum"] is not None and abs(s["sentiment_momentum"]) >= 0.3:
            out.append({"ticker": s["ticker"], "type": "sentiment_shift", "value": s["sentiment_momentum"],
                        "message": f"{s['name']}: sentiment shifted {s['sentiment_momentum']:+.2f} within window."})
    return out
