from __future__ import annotations

from datetime import date, datetime
from typing import Any, Generic, Literal, TypeVar

from pydantic import BaseModel, Field

T = TypeVar("T")
RangeParam = Literal["24h", "3d", "7d", "10d"]
RANGE_HOURS = {"24h": 24, "3d": 72, "7d": 168, "10d": 240}


class Meta(BaseModel):
    dataset: Literal["demo", "live"]
    is_sample_data: bool
    generated_at: datetime
    disclaimer: str = ("Research output only. Sentiment scores and price predictions are statistical estimates, "
                       "not investment advice.")


class Envelope(BaseModel, Generic[T]):
    meta: Meta
    data: T


class Page(BaseModel, Generic[T]):
    meta: Meta
    data: list[T]
    page: int
    page_size: int
    total: int


class ExchangeOut(BaseModel):
    code: str
    name: str
    country: str
    currency: str
    timezone: str
    close_time_utc: str
    asset_count: int


class SocialPostOut(BaseModel):
    id: int
    ticker: str
    asset_name: str
    exchange: str
    source_platform: str
    author: str | None
    text: str
    url: str | None
    language: str | None
    posted_at: datetime
    likes: int
    reposts: int
    replies: int
    views: int
    follower_count: int | None
    sentiment_label: str | None
    sentiment_score: float | None
    sentiment_model: str | None
    engagement_weight: float | None


class NewsArticleOut(BaseModel):
    id: int
    ticker: str
    asset_name: str
    title: str
    url: str
    source_domain: str | None
    author: str | None
    published_at: datetime
    excerpt: str | None = Field(description="Verbatim text from the original article")
    ai_summary: str | None = Field(description="AI-generated summary (Exa); not original reporting")
    events: list[str]
    sentiment_label: str | None
    sentiment_score: float | None
    sentiment_model: str | None


class PredictionRow(BaseModel):
    id: int
    ticker: str
    model: str
    kind: str
    as_of_date: date
    target_date: date
    base_close: float
    predicted_close: float
    predicted_return: float
    direction: str
    confidence: float | None
    actual_close: float | None
    error: float | None
    pct_error: float | None
    direction_correct: bool | None
    created_at: datetime


class IngestionRequest(BaseModel):
    stages: list[Literal["market_data", "social", "news", "sentiment", "intelligence", "prediction",
                         "reporting"]] | None = None
    exchanges: list[Literal["HKEX", "KRX"]] | None = None


class TrainRequest(BaseModel):
    exchanges: list[Literal["HKEX", "KRX"]] = ["HKEX", "KRX"]
    tickers: list[str] | None = None


class RunAccepted(BaseModel):
    run_id: str
    status: str
    message: str


class IntegrationStatus(BaseModel):
    name: str
    configured: bool
    status: str
    detail: str


class StatusOut(BaseModel):
    dataset: str
    integrations: list[IntegrationStatus]
    pipeline: dict[str, Any]
    freshness: dict[str, Any]
    last_run: dict[str, Any] | None
