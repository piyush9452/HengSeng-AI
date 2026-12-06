"""Central orchestrator.

Pipeline (each stage is an agent with its own schema, logging and error
isolation; a failed upstream stage degrades downstream output instead of
aborting the run):

  1. market_data            OHLCV history (provider: Yahoo Finance)
  2. social_collection      Apify actors -> normalized, ticker-matched posts
  3. news_research          Exa search -> filtered, deduplicated articles
  4. sentiment_analysis     FinBERT / lexicon scores + engagement weights
  5. financial_intelligence LLM / rules -> evidence-backed signals
  6. quant_prediction       features -> walk-forward models -> forecasts
  7. reporting              rankings, anomalies, insights
"""
from __future__ import annotations

import threading
import uuid

from app.agents.base import AgentContext
from app.agents.intelligence_agent import FinancialIntelligenceAgent, IntelInput
from app.agents.market_data_agent import MarketDataAgent, MarketDataInput
from app.agents.news_agent import NewsInput, NewsResearchAgent
from app.agents.prediction_agent import PredictionInput, QuantitativePredictionAgent
from app.agents.reporting_agent import ReportingAgent, ReportInput
from app.agents.sentiment_agent import SentimentAnalysisAgent, SentimentInput
from app.agents.social_agent import SocialCollectionAgent, SocialInput
from app.core.config import Settings, get_settings
from app.core.logging import get_logger
from app.database.session import session_scope
from app.models.orm import IngestionLog
from app.utils.timeutils import utcnow

log = get_logger("orchestrator")
ALL_STAGES = ["market_data", "social", "news", "sentiment", "intelligence", "prediction", "reporting"]

_lock = threading.Lock()
_state: dict = {"running": False, "run_id": None, "stage": None, "started_at": None}


def pipeline_state() -> dict:
    return dict(_state)


class Orchestrator:
    def __init__(self, settings: Settings | None = None):
        self.settings = settings or get_settings()

    def run(self, stages: list[str] | None = None, exchanges: list[str] | None = None,
            run_id: str | None = None) -> dict:
        if not _lock.acquire(blocking=False):
            raise RuntimeError("A pipeline run is already in progress")
        try:
            return self._run(stages or ALL_STAGES, exchanges or ["HKEX", "KRX"], run_id or str(uuid.uuid4()))
        finally:
            _state.update(running=False, stage=None)
            _lock.release()

    def _run(self, stages: list[str], exchanges: list[str], run_id: str) -> dict:
        s = self.settings
        ctx = AgentContext(run_id=run_id, settings=s, dataset=s.dataset)
        _state.update(running=True, run_id=run_id, started_at=utcnow().isoformat())
        with session_scope() as db:
            head = IngestionLog(run_id=run_id, dataset=ctx.dataset, agent="orchestrator", stage="pipeline",
                                status="running", details={"stages": stages, "exchanges": exchanges})
            db.add(head)
            db.flush()
            head_id = head.id

        plan = [
            ("market_data", MarketDataAgent(), MarketDataInput(exchanges=exchanges, years=s.price_history_years)),
            ("social", SocialCollectionAgent(), SocialInput(exchanges=exchanges, lookback_days=s.social_lookback_days)),
            ("news", NewsResearchAgent(), NewsInput(exchanges=exchanges, lookback_days=s.news_lookback_days,
                                                    per_asset=s.news_results_per_asset)),
            ("sentiment", SentimentAnalysisAgent(), SentimentInput()),
            ("intelligence", FinancialIntelligenceAgent(), IntelInput(exchanges=exchanges,
                                                                      lookback_days=s.social_lookback_days)),
            ("prediction", QuantitativePredictionAgent(), PredictionInput(exchanges=exchanges)),
            ("reporting", ReportingAgent(), ReportInput(exchanges=exchanges)),
        ]
        results = {}
        for key, agent, inp in plan:
            if key not in stages:
                continue
            _state["stage"] = key
            results[key] = agent.run(ctx, inp).model_dump(mode="json")

        statuses = [r["status"] for r in results.values()]
        overall = "success" if all(x in ("success", "skipped") for x in statuses) else \
            "failed" if all(x == "failed" for x in statuses) else "partial"
        with session_scope() as db:
            head = db.get(IngestionLog, head_id)
            head.status = overall
            head.finished_at = utcnow()
            head.items = sum(r.get("items", 0) for r in results.values())
            head.message = "; ".join(f"{k}={v['status']}" for k, v in results.items())
            head.details = {**head.details, "results": {k: {"status": v["status"], "message": v["message"]}
                                                       for k, v in results.items()}}
        log.info("pipeline %s finished: %s", run_id, overall)
        return {"run_id": run_id, "dataset": ctx.dataset, "status": overall, "stages": results}
