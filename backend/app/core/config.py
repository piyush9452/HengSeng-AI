"""Application settings, loaded from environment variables / .env.

Every external credential is optional. When a credential is missing the
corresponding integration reports itself as ``not_configured``; the platform
never substitutes fabricated data for a missing live source. Sample data is
only produced when ``DATA_MODE=demo`` and is tagged ``dataset='demo'``
everywhere it is stored and displayed.
"""
from __future__ import annotations

from functools import lru_cache
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=(".env", "../.env"), extra="ignore")

    app_name: str = "HengSeng AI"
    environment: str = "development"
    data_mode: Literal["demo", "live"] = "demo"

    database_url: str = "sqlite:///./data/hengseng.db"
    cors_origins: str = "http://localhost:3000,http://127.0.0.1:3000"

    # --- Integrations (all optional) ---
    apify_token: str | None = None
    exa_api_key: str | None = None
    anthropic_api_key: str | None = None
    llm_model: str = "claude-opus-5-5"

    # Apify actor configuration. Generic, official Apify actors are used with
    # source-specific page functions (see app/services/apify_sources.py).
    apify_cheerio_actor: str = "apify~cheerio-scraper"
    apify_timeout_s: int = 240
    apify_max_items_per_source: int = 200
    # Public Telegram channels (comma separated usernames, without @). These
    # are read through the public t.me/s/<channel> web preview only.
    telegram_channels_hkex: str = ""
    telegram_channels_krx: str = ""
    enable_lihkg: bool = False
    enable_naver: bool = False

    # --- Pipeline ---
    social_lookback_days: int = 10
    news_lookback_days: int = 10
    price_history_years: int = 3
    news_results_per_asset: int = 10
    use_finbert: bool = True
    finbert_model: str = "ProsusAI/finbert"

    # Walk-forward validation
    wf_train_frac: float = 0.70
    wf_val_frac: float = 0.15
    wf_refit_every: int = 5

    # Run the full pipeline once at API startup when the database has no prices for this dataset.
    bootstrap_pipeline: bool = False

    # Scheduler (APScheduler). 0 disables background refresh.
    refresh_interval_minutes: int = Field(default=0, ge=0)

    @property
    def dataset(self) -> str:
        return self.data_mode

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
