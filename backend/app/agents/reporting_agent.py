from __future__ import annotations

from pydantic import BaseModel
from sqlalchemy import select

from app.agents.base import AgentContext, AgentOutput, BaseAgent
from app.database.session import session_scope
from app.models.orm import Exchange, Report
from app.services.reporting import build_report


class ReportInput(BaseModel):
    exchanges: list[str] = ["HKEX", "KRX"]
    window_hours: int = 240


class ReportOutput(AgentOutput):
    insights: dict[str, list[str]] = {}
    anomalies: int = 0


class ReportingAgent(BaseAgent[ReportInput, ReportOutput]):
    name = "reporting"
    responsibility = "Generate and persist exchange-level rankings, anomalies and executive insights."
    Input = ReportInput
    Output = ReportOutput

    def execute(self, ctx: AgentContext, inp: ReportInput) -> ReportOutput:
        out = ReportOutput()
        with session_scope() as db:
            ex = {e.code: e.id for e in db.scalars(select(Exchange).where(Exchange.code.in_(inp.exchanges)))}
            for code, ex_id in ex.items():
                rep = build_report(db, ctx.dataset, code, inp.window_hours)
                db.add(Report(dataset=ctx.dataset, exchange_id=ex_id, ingestion_run_id=ctx.run_id, payload=rep))
                out.insights[code] = rep["insights"]
                out.anomalies += len(rep["anomalies"])
                out.items += 1
        out.message = f"{out.items} exchange reports, {out.anomalies} anomalies flagged"
        return out
