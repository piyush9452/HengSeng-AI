from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import func, select

from app.api import routes_analytics, routes_assets, routes_content, routes_system
from app.core.config import get_settings
from app.core.errors import install_error_handlers
from app.core.logging import configure_logging, get_logger
from app.database.session import init_db, session_scope
from app.models.orm import MarketPrice
from app.pipelines.ingestion import start_background_run, start_scheduler, stop_scheduler
from app.services.repository import seed_universe

configure_logging()
log = get_logger("main")


@asynccontextmanager
async def lifespan(_: FastAPI):
    init_db()
    with session_scope() as db:
        seed_universe(db)
    s = get_settings()
    log.info("HengSeng AI API starting (DATA_MODE=%s)", s.data_mode)
    if s.bootstrap_pipeline:
        with session_scope() as db:
            empty = db.scalar(select(func.count(MarketPrice.id)).where(MarketPrice.dataset == s.dataset)) == 0
        if empty:
            log.info("Empty %s dataset: bootstrapping pipeline in background", s.dataset)
            start_background_run()
    start_scheduler()
    yield
    stop_scheduler()


def create_app() -> FastAPI:
    s = get_settings()
    app = FastAPI(
        title="HengSeng AI API",
        version="1.0.0",
        description="Sentiment & price-prediction intelligence for HKEX and KRX. Research output only; "
                    "not investment advice.",
        lifespan=lifespan,
    )
    app.add_middleware(CORSMiddleware, allow_origins=s.cors_origin_list, allow_methods=["GET", "POST"],
                       allow_headers=["*"])
    install_error_handlers(app)
    for r in (routes_system, routes_analytics, routes_assets, routes_content):
        app.include_router(r.router)
    return app


app = create_app()
