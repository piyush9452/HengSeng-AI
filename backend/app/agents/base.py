"""Agent framework.

Every agent declares:
* ``name`` and a one-line ``responsibility``,
* a Pydantic ``Input`` and ``Output`` schema,
* ``execute(ctx, inp) -> Output``.

``BaseAgent.run`` adds structured logging, persistence of a row in
``ingestion_logs`` per invocation, bounded retries for transient failures,
and conversion of uncaught errors into a ``failed`` output instead of crashing
the orchestrator.
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import ClassVar, Generic, TypeVar

from pydantic import BaseModel

from app.core.config import Settings
from app.core.logging import get_logger
from app.database.session import session_scope
from app.models.orm import IngestionLog
from app.utils.timeutils import utcnow


class AgentOutput(BaseModel):
    status: str = "success"  # success | partial | failed | skipped
    message: str = ""
    items: int = 0


I = TypeVar("I", bound=BaseModel)
O = TypeVar("O", bound=AgentOutput)


@dataclass
class AgentContext:
    run_id: str
    settings: Settings
    dataset: str
    shared: dict = field(default_factory=dict)  # orchestrator scratch space


class BaseAgent(Generic[I, O]):
    name: ClassVar[str] = "agent"
    responsibility: ClassVar[str] = ""
    Input: ClassVar[type[BaseModel]]
    Output: ClassVar[type[AgentOutput]]
    max_attempts: ClassVar[int] = 1
    retry_delay_s: ClassVar[float] = 2.0

    def __init__(self) -> None:
        self.log = get_logger(f"agent.{self.name}")

    def execute(self, ctx: AgentContext, inp: I) -> O:  # pragma: no cover - abstract
        raise NotImplementedError

    def run(self, ctx: AgentContext, inp: I) -> O:
        inp = self.Input.model_validate(inp)  # type: ignore[assignment]
        with session_scope() as db:
            entry = IngestionLog(run_id=ctx.run_id, dataset=ctx.dataset, agent=self.name, stage=self.name,
                                 status="running", details={"input": inp.model_dump(mode="json")})
            db.add(entry)
            db.flush()
            log_id = entry.id
        self.log.info("start run=%s", ctx.run_id)
        last_exc: Exception | None = None
        out: O | None = None
        for attempt in range(1, self.max_attempts + 1):
            try:
                out = self.execute(ctx, inp)
                break
            except Exception as exc:  # noqa: BLE001 - agents must not crash the pipeline
                last_exc = exc
                self.log.exception("attempt %d/%d failed: %s", attempt, self.max_attempts, exc)
                if attempt < self.max_attempts:
                    time.sleep(self.retry_delay_s * attempt)
        if out is None:
            out = self.Output(status="failed", message=f"{type(last_exc).__name__}: {last_exc}")  # type: ignore
        with session_scope() as db:
            entry = db.get(IngestionLog, log_id)
            entry.status = out.status
            entry.message = out.message[:2000]
            entry.items = out.items
            entry.details = {**entry.details, "output": out.model_dump(mode="json")}
            entry.finished_at = utcnow()
        self.log.info("done status=%s items=%d %s", out.status, out.items, out.message)
        return out
