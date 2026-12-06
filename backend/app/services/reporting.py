from __future__ import annotations

import numpy as np
from sqlalchemy.orm import Session

from app.services import analytics
from app.utils.timeutils import utcnow

RANKINGS = {
    "mention_volume": ("mentions", True),
    "overall_sentiment": ("overall_sentiment", True),
    "bullish_momentum": ("sentiment_momentum", True),
    "bearish_momentum": ("sentiment_momentum", False),
    "news_sentiment": ("news_sentiment", True),
    "predicted_change": ("_pred_ret", True),
}


def _rank(snaps: list[dict], key: str, desc: bool) -> list[dict]:
    vals = [s for s in snaps if s.get(key) is not None]
    vals.sort(key=lambda s: s[key], reverse=desc)
    return [{"rank": i + 1, "ticker": s["ticker"], "name": s["name"], "value": s[key]} for i, s in enumerate(vals)]


def build_report(db: Session, dataset: str, exchange: str, hours: int = 240) -> dict:
    snaps = analytics.asset_snapshots(db, dataset, hours, exchange)
    for s in snaps:
        s["_pred_ret"] = s["prediction"]["predicted_return"] if s["prediction"] else None
    rankings = {name: _rank(snaps, key, desc) for name, (key, desc) in RANKINGS.items()}
    with_sent = [s for s in snaps if s["overall_sentiment"] is not None]
    bull = sorted([s for s in with_sent if s["overall_sentiment"] > 0], key=lambda s: -s["overall_sentiment"])[:5]
    bear = sorted([s for s in with_sent if s["overall_sentiment"] < 0], key=lambda s: s["overall_sentiment"])[:5]
    discussed = sorted(snaps, key=lambda s: -s["mentions"])[:5]
    divergence = sorted([s for s in snaps if s["divergence"] is not None], key=lambda s: -abs(s["divergence"]))
    models = [m for m in analytics.model_summary(db, dataset, exchange)]
    selected = [m for m in models if m["selected"]]
    anomalies = analytics.anomalies(snaps)

    insights: list[str] = []
    total_mentions = sum(s["mentions"] for s in snaps)
    if with_sent:
        avg = float(np.mean([s["overall_sentiment"] for s in with_sent]))
        insights.append(f"{exchange} aggregate sentiment is {analytics.direction(avg)} ({avg:+.2f}) across "
                        f"{total_mentions} social mentions and {sum(s['news_count'] for s in snaps)} news articles.")
    else:
        insights.append(f"No scored social or news content for {exchange} in this window.")
    if discussed and discussed[0]["mentions"]:
        d = discussed[0]
        insights.append(f"Most discussed: {d['name']} ({d['ticker']}) with {d['mentions']} mentions.")
    band = analytics.DIR_BAND
    if bull and bull[0]["overall_sentiment"] > band:
        insights.append(f"Strongest bullish sentiment: {bull[0]['name']} ({bull[0]['overall_sentiment']:+.2f}).")
    if bear and bear[0]["overall_sentiment"] < -band:
        insights.append(f"Strongest bearish sentiment: {bear[0]['name']} ({bear[0]['overall_sentiment']:+.2f}).")
    if not any(abs(s["overall_sentiment"]) > band for s in with_sent) and with_sent:
        insights.append(f"No asset's sentiment is outside the neutral band (+/-{band:.2f}).")
    if selected:
        beats = sum(1 for m in selected if (m["metrics"]["test"].get("mae_skill_vs_baseline") or 0) > 0)
        insights.append(f"Selected models beat the previous-close baseline on test MAE for {beats}/{len(selected)} "
                        "assets. Predictions are research estimates, not investment advice.")
    insights += [a["message"] for a in anomalies[:4]]

    def slim(s):
        return {k: s[k] for k in ("ticker", "name", "price", "change_pct", "mentions", "overall_sentiment",
                                  "engagement_weighted_sentiment", "news_sentiment", "direction", "divergence")}

    return {
        "exchange": exchange, "dataset": dataset, "generated_at": utcnow().isoformat(), "window_hours": hours,
        "insights": insights, "rankings": rankings,
        "top_bullish": [slim(s) for s in bull], "top_bearish": [slim(s) for s in bear],
        "most_discussed": [slim(s) for s in discussed],
        "divergence": [slim(s) for s in divergence],
        "heatmap": analytics.sentiment_heatmap(db, dataset, exchange),
        "model_summary": [{k: m[k] for k in ("ticker", "model", "selected", "metrics", "test")} for m in models],
        "anomalies": anomalies,
        "assets": [{**slim(s), "prediction": s["prediction"]} for s in snaps],
    }
