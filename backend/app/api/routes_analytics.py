from __future__ import annotations

import csv
import io
from typing import Literal

from fastapi import APIRouter, Depends, Query
from fastapi.responses import Response, StreamingResponse
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.agents.orchestrator import pipeline_state
from app.api.deps import dataset, meta
from app.core.errors import AppError, NotFound
from app.database.session import get_db
from app.models.orm import Asset, Exchange, ModelRun, Prediction, PredictionEvaluation
from app.pipelines.ingestion import start_background_run
from app.schemas.api import RANGE_HOURS, Page, PredictionRow, RangeParam, RunAccepted, TrainRequest
from app.services import analytics
from app.services.pdf_report import render_pdf
from app.services.reporting import build_report

router = APIRouter(prefix="/api", tags=["analytics"])


@router.get("/dashboard/overview")
def dashboard_overview(exchange: Literal["HKEX", "KRX"] | None = None, range: RangeParam = "10d",
                       db: Session = Depends(get_db)):
    return {"meta": meta(), "data": analytics.overview(db, dataset(), RANGE_HOURS[range], exchange)}


@router.get("/models/performance")
def models_performance(exchange: Literal["HKEX", "KRX"] | None = None, db: Session = Depends(get_db)):
    rows = analytics.model_summary(db, dataset(), exchange)
    agg: dict[str, dict] = {}
    for r in rows:
        t = r["metrics"].get("test", {})
        a = agg.setdefault(r["model"], {"model": r["model"], "mape": [], "dir": [], "skill": [], "selected": 0})
        a["mape"].append(t.get("mape"))
        if t.get("directional_accuracy") is not None:
            a["dir"].append(t["directional_accuracy"])
        if t.get("mae_skill_vs_baseline") is not None:
            a["skill"].append(t["mae_skill_vs_baseline"])
        a["selected"] += int(r["selected"])

    def mean(xs):
        xs = [x for x in xs if x is not None]
        return round(sum(xs) / len(xs), 4) if xs else None

    comparison = [{"model": k, "avg_mape": mean(v["mape"]), "avg_directional_accuracy": mean(v["dir"]),
                   "avg_mae_skill_vs_baseline": mean(v["skill"]), "assets_beating_baseline":
                   sum(1 for s in v["skill"] if s > 0), "times_selected": v["selected"], "assets": len(v["mape"])}
                  for k, v in agg.items()]
    return {"meta": meta(), "data": {"comparison": comparison, "runs": rows, "methodology": {
        "target": "Close(t+1); models predict log(Close(t+1)/Close(t))",
        "splits": "chronological 70% train / 15% validation / 15% test, no shuffling",
        "validation": "expanding-window walk-forward; hyper-parameters and model choice from validation MAE only",
        "baseline": "previous close (zero return)",
        "caveat": "Social/news sentiment covers only the most recent ~10 days, so its incremental value cannot be "
                  "established statistically from this sample.",
    }}}


@router.get("/predictions/history", response_model=Page[PredictionRow])
def predictions_history(exchange: Literal["HKEX", "KRX"] | None = None, ticker: str | None = None,
                        kind: Literal["forecast", "backtest"] = "backtest", selected_only: bool = True,
                        page: int = Query(1, ge=1), page_size: int = Query(50, ge=1, le=1000),
                        db: Session = Depends(get_db)):
    sel_ids = [r.id for r in analytics.current_selected_runs(db, dataset()).values()]
    q = (select(Prediction, ModelRun, Asset, PredictionEvaluation)
         .join(ModelRun, Prediction.model_run_id == ModelRun.id).join(Asset, Prediction.asset_id == Asset.id)
         .join(Exchange).outerjoin(PredictionEvaluation).where(Prediction.dataset == dataset(),
                                                               Prediction.kind == kind))
    if selected_only:
        q = q.where(ModelRun.id.in_(sel_ids)) if kind == "backtest" else q.where(ModelRun.is_selected.is_(True))
    if exchange:
        q = q.where(Exchange.code == exchange)
    if ticker:
        q = q.where(Asset.ticker == ticker.upper())
    total = db.scalar(select(func.count()).select_from(q.subquery())) or 0
    rows = db.execute(q.order_by(Prediction.as_of_date.desc(), Asset.ticker)
                      .offset((page - 1) * page_size).limit(page_size)).all()
    data = [PredictionRow(
        id=p.id, ticker=a.ticker, model=r.model_name, kind=p.kind, as_of_date=p.as_of_date,
        target_date=p.target_date, base_close=p.base_close, predicted_close=p.predicted_close,
        predicted_return=p.predicted_return, direction=p.direction, confidence=p.confidence,
        actual_close=ev.actual_close if ev else None, error=ev.abs_error if ev else None,
        pct_error=ev.pct_error if ev else None, direction_correct=ev.direction_correct if ev else None,
        created_at=p.created_at) for p, r, a, ev in rows]
    return Page(meta=meta(), data=data, page=page, page_size=page_size, total=total)


@router.post("/predictions/train", response_model=RunAccepted, status_code=202)
def train(req: TrainRequest | None = None):
    req = req or TrainRequest()
    if pipeline_state()["running"]:
        raise AppError("pipeline_busy", "A pipeline run is already in progress", 409)
    run_id = start_background_run(["prediction", "reporting"], req.exchanges)
    return RunAccepted(run_id=run_id, status="accepted", message="Model training started in background")


def _report(db: Session, exchange: str, range: str) -> dict:
    if not db.scalar(select(Exchange.id).where(Exchange.code == exchange)):
        raise NotFound("Exchange", exchange)
    return build_report(db, dataset(), exchange, RANGE_HOURS[range])


@router.get("/reports/{exchange}")
def report(exchange: Literal["HKEX", "KRX"], range: RangeParam = "10d", db: Session = Depends(get_db)):
    return {"meta": meta(), "data": _report(db, exchange, range)}


@router.get("/reports/{exchange}/export.csv")
def report_csv(exchange: Literal["HKEX", "KRX"], range: RangeParam = "10d", db: Session = Depends(get_db)):
    rep = _report(db, exchange, range)
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow([f"# HengSeng AI report {exchange} | dataset={rep['dataset']} | generated {rep['generated_at']} UTC"])
    w.writerow(["# Research output only; not investment advice." +
                (" SAMPLE DATA." if rep["dataset"] == "demo" else "")])
    w.writerow(["ticker", "name", "price", "change_pct", "mentions", "overall_sentiment", "social_ew_sentiment",
                "news_sentiment", "direction", "divergence", "pred_model", "pred_close", "pred_return",
                "pred_direction", "pred_confidence", "pred_target_date"])
    for a in rep["assets"]:
        p = a["prediction"] or {}
        w.writerow([a["ticker"], a["name"], a["price"], a["change_pct"], a["mentions"], a["overall_sentiment"],
                    a["engagement_weighted_sentiment"], a["news_sentiment"], a["direction"], a["divergence"],
                    p.get("model"), p.get("predicted_close"), p.get("predicted_return"), p.get("direction"),
                    p.get("confidence"), p.get("target_date")])
    buf.seek(0)
    name = f"hengseng_{exchange}_{rep['dataset']}_report.csv"
    return StreamingResponse(iter([buf.getvalue()]), media_type="text/csv",
                             headers={"Content-Disposition": f'attachment; filename="{name}"'})


@router.get("/reports/{exchange}/export.pdf")
def report_pdf(exchange: Literal["HKEX", "KRX"], range: RangeParam = "10d", db: Session = Depends(get_db)):
    rep = _report(db, exchange, range)
    name = f"hengseng_{exchange}_{rep['dataset']}_report.pdf"
    return Response(render_pdf(rep), media_type="application/pdf",
                    headers={"Content-Disposition": f'attachment; filename="{name}"'})
