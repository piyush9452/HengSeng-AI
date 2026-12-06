from __future__ import annotations

from datetime import timedelta
from typing import Literal

import numpy as np
from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import dataset, get_asset, meta
from app.database.session import get_db
from app.models.orm import ExtractedSignal, MarketPrice, ModelRun, Prediction
from app.schemas.api import RANGE_HOURS, Envelope, NewsArticleOut, Page, RangeParam
from app.services import analytics
from app.utils.timeutils import utcnow

router = APIRouter(prefix="/api/assets", tags=["assets"])

SORTABLE = {"ticker", "name", "price", "change_pct", "mentions", "overall_sentiment", "news_sentiment",
            "predicted_return", "confidence"}


@router.get("")
def list_assets(
    exchange: Literal["HKEX", "KRX"] | None = None,
    direction: Literal["bullish", "bearish", "neutral"] | None = None,
    prediction: Literal["bullish", "bearish", "neutral"] | None = None,
    min_mentions: int = Query(0, ge=0),
    q: str | None = Query(None, max_length=64),
    range: RangeParam = "10d",
    sort: str = "mentions",
    order: Literal["asc", "desc"] = "desc",
    db: Session = Depends(get_db),
):
    rows = analytics.asset_snapshots(db, dataset(), RANGE_HOURS[range], exchange)
    if direction:
        rows = [r for r in rows if r["direction"] == direction]
    if prediction:
        rows = [r for r in rows if r["prediction"] and r["prediction"]["direction"] == prediction]
    rows = [r for r in rows if r["mentions"] >= min_mentions]
    if q:
        ql = q.lower()
        rows = [r for r in rows if ql in r["ticker"].lower() or ql in r["name"].lower() or q in r["name_local"]]
    key = sort if sort in SORTABLE else "mentions"

    def k(r):
        v = (r["prediction"] or {}).get(key) if key in ("predicted_return", "confidence") else r.get(key)
        return (v is None, v if v is not None else 0)

    rows.sort(key=k, reverse=order == "desc")
    if order == "desc":  # keep None values last
        rows = [r for r in rows if not k(r)[0]] + [r for r in rows if k(r)[0]]
    return {"meta": meta(), "data": rows, "total": len(rows)}


@router.get("/{ticker}")
def asset_detail(ticker: str, range: RangeParam = "10d", db: Session = Depends(get_db)):
    a, e = get_asset(db, ticker)
    snap = next(s for s in analytics.asset_snapshots(db, dataset(), RANGE_HOURS[range], e.code)
                if s["ticker"] == a.ticker)
    sigs = db.scalars(select(ExtractedSignal).where(ExtractedSignal.asset_id == a.id,
                                                    ExtractedSignal.dataset == dataset())).all()
    grouped: dict[str, list] = {}
    for s in sigs:
        grouped.setdefault(s.signal_type, []).append({
            "id": s.id, "value": s.value, "text": s.text, "attributes": s.attributes, "evidence": s.evidence,
            "extractor": s.extractor, "created_at": s.created_at,
        })
    for k in ("support", "resistance"):
        grouped.get(k, []).sort(key=lambda x: -(x["attributes"] or {}).get("mentions", 0))
    return {"meta": meta(), "data": {
        **snap, "local_code": a.local_code, "timezone": e.timezone, "close_time_utc": e.close_time_utc,
        "aliases": a.aliases, "signals": grouped,
        "extractor": sigs[0].extractor if sigs else None,
    }}


@router.get("/{ticker}/sentiment")
def asset_sentiment(ticker: str, range: RangeParam = "10d", db: Session = Depends(get_db)):
    a, _ = get_asset(db, ticker)
    hours = RANGE_HOURS[range]
    df = analytics.sentiment_df(db, dataset(), utcnow() - timedelta(hours=hours), [a.id])
    timeline, by_source = [], []
    if len(df):
        df["bucket"] = df["observed_at"].dt.floor("h" if hours <= 72 else "6h" if hours <= 168 else "D")
        for b, g in df.groupby("bucket"):
            soc, news = g[g["content_type"] == "social"], g[g["content_type"] == "news"]
            timeline.append({
                "t": b.isoformat(), "mentions": int(len(soc)), "news": int(len(news)),
                "social": round(float(soc["score"].mean()), 4) if len(soc) else None,
                "engagement_weighted": round(float(np.average(soc["score"], weights=soc["w"])), 4) if len(soc) else None,
                "news_sentiment": round(float(news["score"].mean()), 4) if len(news) else None,
                "bullish": int((soc["label"] == "positive").sum()), "bearish": int((soc["label"] == "negative").sum()),
            })
        for plat, g in df.groupby("platform"):
            by_source.append({"platform": plat, "count": int(len(g)), "sentiment": round(float(g["score"].mean()), 4),
                              "positive": int((g["label"] == "positive").sum()),
                              "negative": int((g["label"] == "negative").sum()),
                              "neutral": int((g["label"] == "neutral").sum())})
    models = {m: int(c) for m, c in df["model"].value_counts().items()} if len(df) else {}
    return {"meta": meta(), "data": {"ticker": a.ticker, "timeline": timeline, "by_source": by_source,
                                     "models_used": models, **analytics._agg(df)}}


@router.get("/{ticker}/news", response_model=Page[NewsArticleOut])
def asset_news(ticker: str, page: int = Query(1, ge=1), page_size: int = Query(20, ge=1, le=100),
               db: Session = Depends(get_db)):
    a, _ = get_asset(db, ticker)
    from app.api.routes_content import news_query

    rows, total = news_query(db, asset_id=a.id, page=page, page_size=page_size)
    return Page(meta=meta(), data=rows, page=page, page_size=page_size, total=total)


@router.get("/{ticker}/prices")
def asset_prices(ticker: str, days: int = Query(250, ge=10, le=2000), db: Session = Depends(get_db)):
    a, _ = get_asset(db, ticker)
    rows = db.scalars(select(MarketPrice).where(MarketPrice.asset_id == a.id, MarketPrice.dataset == dataset())
                      .order_by(MarketPrice.date.desc()).limit(days)).all()[::-1]
    return {"meta": meta(), "data": [{"date": r.date.isoformat(), "open": r.open, "high": r.high, "low": r.low,
                                      "close": r.close, "volume": r.volume} for r in rows],
            "provider": rows[-1].provider if rows else None}


@router.get("/{ticker}/predictions")
def asset_predictions(ticker: str, db: Session = Depends(get_db)):
    a, _ = get_asset(db, ticker)
    ds = dataset()
    runs = db.scalars(select(ModelRun).where(ModelRun.asset_id == a.id, ModelRun.dataset == ds)
                      .order_by(ModelRun.started_at.desc())).all()
    if not runs:
        return {"meta": meta(), "data": None}
    batch = runs[0].batch_id
    latest = [r for r in runs if r.batch_id == batch]
    selected = next((r for r in latest if r.is_selected), latest[0])
    backtest = db.scalars(select(Prediction).where(Prediction.model_run_id == selected.id,
                                                   Prediction.kind == "backtest")
                          .order_by(Prediction.as_of_date)).all()
    # Forecast history: the selected model's forecast from every training batch.
    forecasts = db.scalars(select(Prediction).join(ModelRun).where(
        Prediction.asset_id == a.id, Prediction.dataset == ds, Prediction.kind == "forecast",
        ModelRun.is_selected.is_(True)).order_by(Prediction.as_of_date.desc()).limit(60)).all()
    run_names = {r.id: r.model_name for r in runs}
    latest_fc = {r.model_name: None for r in latest}
    for r in latest:
        p = db.scalars(select(Prediction).where(Prediction.model_run_id == r.id, Prediction.kind == "forecast")
                       ).first()
        if p:
            latest_fc[r.model_name] = {"predicted_close": p.predicted_close, "predicted_return": p.predicted_return,
                                       "direction": p.direction, "confidence": p.confidence}

    def row(p: Prediction):
        ev = p.evaluation
        return {"as_of_date": p.as_of_date.isoformat(), "target_date": p.target_date.isoformat(),
                "model": run_names.get(p.model_run_id), "base_close": p.base_close,
                "predicted_close": round(p.predicted_close, 4), "predicted_return": p.predicted_return,
                "direction": p.direction, "confidence": p.confidence, "created_at": p.created_at.isoformat(),
                "actual_close": ev.actual_close if ev else None, "error": ev.abs_error if ev else None,
                "pct_error": ev.pct_error if ev else None, "direction_correct": ev.direction_correct if ev else None}

    forecast = next((p for p in forecasts if p.model_run_id == selected.id), None)
    return {"meta": meta(), "data": {
        "selected_model": selected.model_name,
        "latest_forecast": row(forecast) if forecast else None,
        "forecasts_by_model": latest_fc,
        "forecast_history": [row(p) for p in forecasts],
        "backtest": [row(p) for p in backtest],
        "models": [{"model": r.model_name, "selected": r.is_selected, "metrics": r.metrics, "params": r.params,
                    "feature_importance": r.feature_importance, "notes": r.notes,
                    "split": {"train": [str(r.train_start), str(r.train_end)],
                              "validation": [str(r.val_start), str(r.val_end)],
                              "test": [str(r.test_start), str(r.test_end)]},
                    "n_train": r.n_train, "n_val": r.n_val, "n_test": r.n_test,
                    "trained_at": r.finished_at} for r in latest],
    }}


@router.get("/{ticker}/signals")
def asset_signals(ticker: str, db: Session = Depends(get_db)):
    a, _ = get_asset(db, ticker)
    sigs = db.scalars(select(ExtractedSignal).where(ExtractedSignal.asset_id == a.id,
                                                    ExtractedSignal.dataset == dataset())).all()
    return {"meta": meta(), "data": [{"type": s.signal_type, "value": s.value, "text": s.text,
                                      "attributes": s.attributes, "evidence": s.evidence,
                                      "extractor": s.extractor} for s in sigs]}

