from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.agents.orchestrator import pipeline_state
from app.agents.sentiment_agent import get_engine
from app.api.deps import dataset, meta
from app.core.config import get_settings
from app.core.errors import AppError
from app.database.session import get_db
from app.ml.models import XGB_AVAILABLE
from app.models.orm import Asset, Exchange, IngestionLog, MarketPrice, NewsArticle, SocialPost
from app.pipelines.ingestion import start_background_run
from app.schemas.api import Envelope, ExchangeOut, IngestionRequest, IntegrationStatus, RunAccepted, StatusOut

router = APIRouter(prefix="/api", tags=["system"])


@router.get("/health")
def health(db: Session = Depends(get_db)):
    db.execute(select(1))
    return {"status": "ok", "dataset": dataset(), "pipeline_running": pipeline_state()["running"]}


@router.get("/status", response_model=Envelope[StatusOut])
def status(db: Session = Depends(get_db)):
    s = get_settings()
    ds = dataset()
    live = ds == "live"
    engine = get_engine(s.use_finbert, s.finbert_model)

    def integ(name, configured, detail):
        st = "demo" if not live else ("configured" if configured else "not_configured")
        return IntegrationStatus(name=name, configured=configured, status=st, detail=detail)

    tg = bool(s.telegram_channels_hkex or s.telegram_channels_krx)
    integrations = [
        integ("Apify (social)", bool(s.apify_token),
              "LIHKG, Naver, Telegram via apify~cheerio-scraper" + ("" if tg else "; no Telegram channels set")),
        integ("Exa (news)", bool(s.exa_api_key), "Exa /search, category=news"),
        integ("Anthropic (LLM extraction)", bool(s.anthropic_api_key),
              f"{s.llm_model}; falls back to rule-based extractor"),
        IntegrationStatus(name="Yahoo Finance (prices)", configured=True, status="demo" if not live else "configured",
                          detail="yfinance daily OHLCV, no key required"),
        IntegrationStatus(name="FinBERT", configured=engine.finbert_available,
                          status="available" if engine.finbert_available else "fallback",
                          detail="English text only; CJK/Korean use multilingual lexicon"),
        IntegrationStatus(name="XGBoost", configured=XGB_AVAILABLE, status="available" if XGB_AVAILABLE else
                          "unavailable", detail="gradient boosted trees"),
    ]
    fresh = {
        "last_price_date": str(db.scalar(select(func.max(MarketPrice.date)).where(MarketPrice.dataset == ds)) or ""),
        "last_post_at": db.scalar(select(func.max(SocialPost.posted_at)).where(SocialPost.dataset == ds)),
        "last_news_at": db.scalar(select(func.max(NewsArticle.published_at)).where(NewsArticle.dataset == ds)),
        "posts": db.scalar(select(func.count(SocialPost.id)).where(SocialPost.dataset == ds)),
        "articles": db.scalar(select(func.count(NewsArticle.id)).where(NewsArticle.dataset == ds)),
    }
    last = db.scalars(select(IngestionLog).where(IngestionLog.agent == "orchestrator", IngestionLog.dataset == ds)
                      .order_by(IngestionLog.started_at.desc()).limit(1)).first()
    last_run = None
    if last:
        last_run = {"run_id": last.run_id, "status": last.status, "started_at": last.started_at,
                    "finished_at": last.finished_at, "message": last.message,
                    "results": (last.details or {}).get("results")}
    return Envelope(meta=meta(), data=StatusOut(dataset=ds, integrations=integrations, pipeline=pipeline_state(),
                                                freshness=fresh, last_run=last_run))


@router.get("/exchanges", response_model=Envelope[list[ExchangeOut]])
def exchanges(db: Session = Depends(get_db)):
    counts = dict(db.execute(select(Asset.exchange_id, func.count(Asset.id)).group_by(Asset.exchange_id)).all())
    data = [ExchangeOut(code=e.code, name=e.name, country=e.country, currency=e.currency, timezone=e.timezone,
                        close_time_utc=e.close_time_utc, asset_count=counts.get(e.id, 0))
            for e in db.scalars(select(Exchange).order_by(Exchange.code))]
    return Envelope(meta=meta(), data=data)


@router.post("/ingestion/run", response_model=RunAccepted, status_code=202)
def run_ingestion(req: IngestionRequest | None = None):
    req = req or IngestionRequest()
    try:
        run_id = start_background_run(req.stages, req.exchanges)
    except RuntimeError as exc:
        raise AppError("pipeline_busy", str(exc), 409) from exc
    return RunAccepted(run_id=run_id, status="accepted", message="Pipeline started in background")


@router.get("/ingestion/runs")
def ingestion_runs(limit: int = Query(20, ge=1, le=100), db: Session = Depends(get_db)):
    heads = db.scalars(select(IngestionLog).where(IngestionLog.agent == "orchestrator",
                                                  IngestionLog.dataset == dataset())
                       .order_by(IngestionLog.started_at.desc()).limit(limit)).all()
    out = []
    for h in heads:
        steps = db.scalars(select(IngestionLog).where(IngestionLog.run_id == h.run_id,
                                                      IngestionLog.agent != "orchestrator")
                           .order_by(IngestionLog.started_at)).all()
        out.append({"run_id": h.run_id, "status": h.status, "started_at": h.started_at,
                    "finished_at": h.finished_at, "message": h.message, "items": h.items,
                    "steps": [{"agent": x.agent, "status": x.status, "message": x.message, "items": x.items,
                               "started_at": x.started_at, "finished_at": x.finished_at,
                               "output": (x.details or {}).get("output")} for x in steps]})
    return {"meta": meta(), "data": out}
