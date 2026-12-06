from __future__ import annotations

from pydantic import BaseModel
from sqlalchemy import delete

from app.agents.base import AgentContext, AgentOutput, BaseAgent
from app.database.session import session_scope
from app.models.orm import MarketPrice, RawDocument
from app.services import demo_data, market_data
from app.services.repository import asset_dicts


class MarketDataInput(BaseModel):
    exchanges: list[str] | None = None
    years: int = 3


class MarketDataOutput(AgentOutput):
    per_asset: dict[str, dict] = {}


class MarketDataAgent(BaseAgent[MarketDataInput, MarketDataOutput]):
    name = "market_data"
    responsibility = "Fetch daily OHLCV history from the documented provider and store it (UTC dates)."
    Input = MarketDataInput
    Output = MarketDataOutput

    def execute(self, ctx: AgentContext, inp: MarketDataInput) -> MarketDataOutput:
        with session_scope() as db:
            assets = asset_dicts(db, inp.exchanges)
        per_asset, total, failures = {}, 0, 0
        for a in assets:
            try:
                if ctx.dataset == "demo":
                    df, provider = demo_data.demo_prices(a["ticker"], inp.years), "demo:synthetic"
                else:
                    df, provider = market_data.fetch_daily_ohlcv(a["ticker"], inp.years), market_data.PROVIDER
            except Exception as exc:  # noqa: BLE001
                failures += 1
                per_asset[a["ticker"]] = {"status": "failed", "error": str(exc)[:300]}
                continue
            with session_scope() as db:
                raw = RawDocument(dataset=ctx.dataset, source=provider, external_id=a["ticker"],
                                  ingestion_run_id=ctx.run_id,
                                  payload={"rows": len(df), "first": str(df["date"].iloc[0]),
                                           "last": str(df["date"].iloc[-1])})
                db.add(raw)
                # Replace the series: providers revise history (splits, corrections).
                db.execute(delete(MarketPrice).where(MarketPrice.asset_id == a["id"],
                                                     MarketPrice.dataset == ctx.dataset))
                db.add_all([
                    MarketPrice(dataset=ctx.dataset, asset_id=a["id"], date=r.date, open=float(r.open),
                                high=float(r.high), low=float(r.low), close=float(r.close),
                                adj_close=float(r.adj_close), volume=float(r.volume), provider=provider)
                    for r in df.itertuples()
                ])
            total += len(df)
            per_asset[a["ticker"]] = {"status": "success", "rows": len(df), "last": str(df["date"].iloc[-1])}
        status = "success" if failures == 0 else ("failed" if failures == len(assets) else "partial")
        return MarketDataOutput(status=status, items=total, per_asset=per_asset,
                                message=f"{len(assets) - failures}/{len(assets)} assets updated")
