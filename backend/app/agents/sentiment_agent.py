from __future__ import annotations

from functools import lru_cache

from pydantic import BaseModel
from sqlalchemy import select

from app.agents.base import AgentContext, AgentOutput, BaseAgent
from app.database.session import session_scope
from app.ml.sentiment_model import SentimentEngine, engagement_weight
from app.models.orm import NewsArticle, SentimentResult, SocialPost

BATCH = 256


@lru_cache(maxsize=2)
def get_engine(use_finbert: bool, model: str) -> SentimentEngine:
    return SentimentEngine(use_finbert=use_finbert, finbert_model=model)


class SentimentInput(BaseModel):
    rescore: bool = False


class SentimentOutput(AgentOutput):
    social_scored: int = 0
    news_scored: int = 0
    models_used: dict[str, int] = {}
    finbert_available: bool = False


class SentimentAnalysisAgent(BaseAgent[SentimentInput, SentimentOutput]):
    name = "sentiment_analysis"
    responsibility = ("Score every unscored post/article with FinBERT (English) or the multilingual "
                      "financial lexicon; attach relevance and engagement weights.")
    Input = SentimentInput
    Output = SentimentOutput

    def execute(self, ctx: AgentContext, inp: SentimentInput) -> SentimentOutput:
        engine = get_engine(ctx.settings.use_finbert, ctx.settings.finbert_model)
        out = SentimentOutput(finbert_available=engine.finbert_available)
        with session_scope() as db:
            if inp.rescore:
                db.query(SentimentResult).filter(SentimentResult.dataset == ctx.dataset).delete()
            done = set(db.execute(select(SentimentResult.content_type, SentimentResult.content_id)
                                  .where(SentimentResult.dataset == ctx.dataset)).all())
            posts = [p for p in db.scalars(select(SocialPost).where(SocialPost.dataset == ctx.dataset))
                     if ("social", p.id) not in done]
            news = [n for n in db.scalars(select(NewsArticle).where(NewsArticle.dataset == ctx.dataset))
                    if ("news", n.id) not in done]

            for i in range(0, len(posts), BATCH):
                chunk = posts[i:i + BATCH]
                for p, sc in zip(chunk, engine.score_many([p.text for p in chunk]), strict=True):
                    db.add(SentimentResult(
                        dataset=ctx.dataset, asset_id=p.asset_id, content_type="social", content_id=p.id,
                        source_platform=p.source_platform, observed_at=p.posted_at, model=sc.model,
                        label=sc.label, score=sc.score, p_positive=sc.p_positive, p_negative=sc.p_negative,
                        p_neutral=sc.p_neutral, relevance=1.0 if p.match_method == "source" else 0.8,
                        engagement_weight=engagement_weight(p.likes, p.reposts, p.replies, p.views,
                                                            p.follower_count),
                    ))
                    out.models_used[sc.model] = out.models_used.get(sc.model, 0) + 1
                out.social_scored += len(chunk)

            for i in range(0, len(news), BATCH):
                chunk = news[i:i + BATCH]
                # Score the original title + excerpt, never the AI-generated summary.
                texts = [f"{n.title}. {(n.excerpt or '')[:600]}" for n in chunk]
                for n, sc in zip(chunk, engine.score_many(texts), strict=True):
                    db.add(SentimentResult(
                        dataset=ctx.dataset, asset_id=n.asset_id, content_type="news", content_id=n.id,
                        source_platform="news", observed_at=n.published_at, model=sc.model, label=sc.label,
                        score=sc.score, p_positive=sc.p_positive, p_negative=sc.p_negative,
                        p_neutral=sc.p_neutral, relevance=n.relevance, engagement_weight=1.0,
                    ))
                    out.models_used[sc.model] = out.models_used.get(sc.model, 0) + 1
                out.news_scored += len(chunk)
        out.items = out.social_scored + out.news_scored
        out.message = f"scored {out.social_scored} posts, {out.news_scored} articles"
        if not engine.finbert_available:
            out.message += " (FinBERT unavailable: lexicon model used)"
        return out
