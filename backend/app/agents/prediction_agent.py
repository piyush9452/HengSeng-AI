from __future__ import annotations

import uuid

import numpy as np
from pydantic import BaseModel
from sqlalchemy import delete, select

from app.agents.base import AgentContext, AgentOutput, BaseAgent
from app.database.session import session_scope
from app.ml.features import ALL_FEATURES, SENTIMENT_FEATURES, build_feature_frame
from app.ml.models import MODEL_GRIDS, available_models, feature_importance, make_model
from app.ml.walk_forward import (
    chronological_split,
    dates_of,
    price_metrics,
    shrunk_confidence,
    tune_on_validation,
    walk_forward_predict,
)
from app.models.orm import MarketPrice, ModelRun, Prediction, PredictionEvaluation
from app.services.repository import asset_dicts, prices_frame, sentiment_frame
from app.utils.timeutils import next_business_day, utcnow

NEUTRAL_BAND = 0.0015  # |predicted log-return| below 15 bps -> neutral


def direction_of(r: float) -> str:
    return "bullish" if r > NEUTRAL_BAND else "bearish" if r < -NEUTRAL_BAND else "neutral"


class PredictionInput(BaseModel):
    exchanges: list[str] = ["HKEX", "KRX"]
    tickers: list[str] | None = None


class PredictionOutput(AgentOutput):
    batch_id: str = ""
    per_asset: dict[str, dict] = {}
    evaluated: int = 0


class QuantitativePredictionAgent(BaseAgent[PredictionInput, PredictionOutput]):
    name = "quant_prediction"
    responsibility = ("Build leakage-safe features, tune on validation, evaluate baseline/RF/XGBoost by "
                      "walk-forward on a held-out test block, and forecast the next session close.")
    Input = PredictionInput
    Output = PredictionOutput

    def execute(self, ctx: AgentContext, inp: PredictionInput) -> PredictionOutput:
        out = PredictionOutput(batch_id=str(uuid.uuid4()))
        out.evaluated = self.evaluate_matured(ctx.dataset)
        with session_scope() as db:
            assets = asset_dicts(db, inp.exchanges)
        if inp.tickers:
            assets = [a for a in assets if a["ticker"] in inp.tickers]
        failures = 0
        for a in assets:
            try:
                out.per_asset[a["ticker"]] = self._train_asset(ctx, a, out.batch_id)
                out.items += 1
            except Exception as exc:  # noqa: BLE001
                failures += 1
                self.log.exception("%s training failed", a["ticker"])
                out.per_asset[a["ticker"]] = {"status": "failed", "error": str(exc)[:300]}
        out.status = "success" if not failures else ("failed" if failures == len(assets) else "partial")
        out.message = f"trained {out.items}/{len(assets)} assets; evaluated {out.evaluated} matured forecasts"
        return out

    # ------------------------------------------------------------------
    def _train_asset(self, ctx: AgentContext, a: dict, batch_id: str) -> dict:
        s = ctx.settings
        with session_scope() as db:
            prices = prices_frame(db, a["id"], ctx.dataset)
            sent = sentiment_frame(db, a["id"], ctx.dataset)
        if len(prices) < 150:
            raise ValueError(f"insufficient price history ({len(prices)} rows)")
        frame = build_feature_frame(prices, sent, a["close_time_utc"])
        labelled = frame[frame["target"].notna()].reset_index(drop=True)
        latest = frame.iloc[-1]
        X = labelled[ALL_FEATURES].to_numpy(dtype=float)
        y = labelled["target"].to_numpy(dtype=float)
        base_close = labelled["close"].to_numpy(dtype=float)
        next_close = labelled["next_close"].to_numpy(dtype=float)
        split = chronological_split(len(labelled), s.wf_train_frac, s.wf_val_frac)
        test = slice(split.val_end, split.n)
        sent_rows = int(labelled["has_sentiment"].sum())
        notes = (f"{sent_rows} of {len(labelled)} labelled sessions have text-derived sentiment "
                 f"({int(labelled['has_sentiment'].iloc[test].sum())} in the test block). Sentiment features are "
                 "zero-filled elsewhere, so model skill is driven mainly by price features; sentiment "
                 "contribution cannot be validated statistically on this sample.")

        results = {}
        for name in available_models():
            grid = MODEL_GRIDS[name]
            params, val_m = tune_on_validation(name, grid, X, y, split, s.wf_refit_every, base_close, next_close)
            preds = walk_forward_predict(name, params, X, y, split.val_end, split.n, s.wf_refit_every)
            test_m = price_metrics(base_close[test], next_close[test], preds)
            final = make_model(name, params).fit(X, y)  # refit on all labelled rows for the forecast
            fc_ret = float(final.predict(latest[ALL_FEATURES].to_numpy(dtype=float).reshape(1, -1))[0])
            results[name] = {"params": params, "val": val_m, "test": test_m, "preds": preds,
                             "forecast": fc_ret, "importance": feature_importance(final, ALL_FEATURES)}

        base_mae = results["baseline"]["test"]["mae"]
        for r in results.values():
            r["test"]["mae_skill_vs_baseline"] = round(1 - r["test"]["mae"] / base_mae, 4) if base_mae else None
        selected = min(results, key=lambda k: results[k]["val"]["mae"])  # chosen on validation only

        tr0, tr1 = dates_of(labelled, 0, split.train_end)
        v0, v1 = dates_of(labelled, split.train_end, split.val_end)
        te0, te1 = dates_of(labelled, split.val_end, split.n)
        test_dates = labelled["date"].iloc[test].dt.date.to_numpy()
        as_of = latest["date"].date()
        target_date = next_business_day(as_of)
        with session_scope() as db:
            # Drop backtest rows from older batches (forecast history is kept for live evaluation).
            old_runs = select(ModelRun.id).where(ModelRun.asset_id == a["id"], ModelRun.dataset == ctx.dataset)
            db.execute(delete(Prediction).where(Prediction.kind == "backtest",
                                                Prediction.model_run_id.in_(old_runs)))
            db.execute(delete(Prediction).where(Prediction.kind == "forecast", Prediction.asset_id == a["id"],
                                                Prediction.dataset == ctx.dataset, Prediction.as_of_date == as_of))
            for name, r in results.items():
                run = ModelRun(
                    dataset=ctx.dataset, asset_id=a["id"], batch_id=batch_id, model_name=name,
                    is_selected=(name == selected), train_start=tr0, train_end=tr1, val_start=v0, val_end=v1,
                    test_start=te0, test_end=te1, n_train=split.train_end, n_val=split.val_end - split.train_end,
                    n_test=split.n - split.val_end, params=r["params"], features=ALL_FEATURES,
                    metrics={"validation": r["val"], "test": r["test"], "sentiment_rows": sent_rows,
                             "sentiment_features": SENTIMENT_FEATURES},
                    feature_importance=r["importance"], notes=notes, finished_at=utcnow(),
                )
                db.add(run)
                db.flush()
                for d, bc, nc, pr in zip(test_dates, base_close[test], next_close[test], r["preds"], strict=True):
                    pc = float(bc * np.exp(pr))
                    p = Prediction(dataset=ctx.dataset, asset_id=a["id"], model_run_id=run.id, kind="backtest",
                                   as_of_date=d, target_date=next_business_day(d), base_close=float(bc),
                                   predicted_close=pc, predicted_return=float(np.expm1(pr)),
                                   direction=direction_of(float(pr)))
                    actual_dir = np.sign(nc - bc)
                    p.evaluation = PredictionEvaluation(
                        actual_close=float(nc), abs_error=abs(pc - nc), pct_error=(pc - nc) / nc * 100,
                        direction_correct=None if pr == 0 or actual_dir == 0 else bool(np.sign(pr) == actual_dir))
                    db.add(p)
                hit = r["test"]["directional_accuracy"]
                conf = shrunk_confidence(hit, r["test"]["directional_n"]) if name != "baseline" else None
                fc = r["forecast"]
                db.add(Prediction(
                    dataset=ctx.dataset, asset_id=a["id"], model_run_id=run.id, kind="forecast", as_of_date=as_of,
                    target_date=target_date, base_close=float(latest["close"]),
                    predicted_close=float(latest["close"] * np.exp(fc)), predicted_return=float(np.expm1(fc)),
                    direction=direction_of(fc), confidence=conf))
        sel = results[selected]
        return {"status": "success", "selected_model": selected, "rows": len(labelled),
                "test_mae": sel["test"]["mae"], "baseline_mae": base_mae,
                "beats_baseline": sel["test"]["mae"] < base_mae, "forecast_return": round(float(np.expm1(sel["forecast"])), 5),
                "target_date": str(target_date)}

    def evaluate_matured(self, dataset: str) -> int:
        """Attach actual outcomes to forecasts whose target session has closed."""
        n = 0
        with session_scope() as db:
            pending = db.scalars(select(Prediction).where(Prediction.dataset == dataset,
                                                          Prediction.kind == "forecast")
                                 .where(~Prediction.evaluation.has())).all()
            for p in pending:
                bar = db.scalars(select(MarketPrice).where(MarketPrice.asset_id == p.asset_id,
                                                           MarketPrice.dataset == dataset,
                                                           MarketPrice.date >= p.target_date)
                                 .order_by(MarketPrice.date).limit(1)).first()
                if bar is None:
                    continue
                actual_dir = np.sign(bar.close - p.base_close)
                pred_dir = np.sign(p.predicted_close - p.base_close)
                p.evaluation = PredictionEvaluation(
                    actual_close=bar.close, abs_error=abs(p.predicted_close - bar.close),
                    pct_error=(p.predicted_close - bar.close) / bar.close * 100,
                    direction_correct=None if pred_dir == 0 or actual_dir == 0 else bool(pred_dir == actual_dir))
                n += 1
        return n
