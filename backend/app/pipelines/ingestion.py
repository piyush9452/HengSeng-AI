"""Reusable ingestion jobs: background (API-triggered) and scheduled runs.

CLI:  python -m app.pipelines.ingestion [--stages market_data,social,...] [--exchanges HKEX,KRX]
"""
from __future__ import annotations

import argparse
import json
import threading
import uuid

from app.agents.orchestrator import Orchestrator, pipeline_state
from app.core.config import get_settings
from app.core.logging import configure_logging, get_logger

log = get_logger("pipeline")
_scheduler = None


def start_background_run(stages: list[str] | None = None, exchanges: list[str] | None = None) -> str:
    if pipeline_state()["running"]:
        raise RuntimeError("A pipeline run is already in progress")
    run_id = str(uuid.uuid4())

    def _target():
        try:
            Orchestrator().run(stages, exchanges, run_id)
        except Exception:  # noqa: BLE001
            log.exception("background pipeline run %s failed", run_id)

    threading.Thread(target=_target, name=f"pipeline-{run_id[:8]}", daemon=True).start()
    return run_id


def start_scheduler() -> None:
    global _scheduler
    minutes = get_settings().refresh_interval_minutes
    if minutes <= 0 or _scheduler is not None:
        return
    from apscheduler.schedulers.background import BackgroundScheduler

    _scheduler = BackgroundScheduler(timezone="UTC")
    _scheduler.add_job(lambda: pipeline_state()["running"] or Orchestrator().run(), "interval",
                       minutes=minutes, id="refresh", max_instances=1, coalesce=True)
    _scheduler.start()
    log.info("scheduler started: full refresh every %d minutes", minutes)


def stop_scheduler() -> None:
    global _scheduler
    if _scheduler is not None:
        _scheduler.shutdown(wait=False)
        _scheduler = None


def main() -> None:
    configure_logging()
    from app.database.session import init_db, session_scope
    from app.services.repository import seed_universe

    p = argparse.ArgumentParser(description="Run the HengSeng AI pipeline")
    p.add_argument("--stages", default=None)
    p.add_argument("--exchanges", default=None)
    args = p.parse_args()
    init_db()
    with session_scope() as db:
        seed_universe(db)
    result = Orchestrator().run(args.stages.split(",") if args.stages else None,
                                args.exchanges.split(",") if args.exchanges else None)
    print(json.dumps({k: (v if k != "stages" else {s: r["status"] + ": " + r["message"] for s, r in v.items()})
                      for k, v in result.items()}, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
