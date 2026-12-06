# REST API

Interactive OpenAPI docs: **http://localhost:8000/docs** (Swagger) and `/redoc`.

Every response has a `meta` envelope:

```json
{ "meta": { "dataset": "live", "is_sample_data": false, "generated_at": "…", "disclaimer": "Research output only…" },
  "data": … }
```

Paginated endpoints add `page`, `page_size`, `total`. Errors are standardized:

```json
{ "error": { "code": "not_found", "message": "Asset 'NOPE' not found", "details": {} } }
```

Codes: `not_found` (404), `validation_error` (422, with field details), `pipeline_busy` (409), `internal_error` (500). Common query parameters are `exchange=HKEX|KRX` and `range=24h|3d|7d|10d`.

| Method | Path | Description |
|---|---|---|
| GET | `/api/health` | Liveness + DB check |
| GET | `/api/status` | Integration status, pipeline state, data freshness, last run |
| GET | `/api/dashboard/overview` | KPIs, timeline, distributions, exchange overview, asset snapshots |
| GET | `/api/exchanges` | Exchanges with asset counts |
| GET | `/api/assets` | Asset table. Filters: `direction`, `prediction`, `min_mentions`, `q`; `sort`, `order` |
| GET | `/api/assets/{ticker}` | Snapshot + extracted signals (levels, positions, arguments, summary) with evidence |
| GET | `/api/assets/{ticker}/sentiment` | Sentiment timeline, by-source breakdown, models used |
| GET | `/api/assets/{ticker}/news` | Paginated articles for the asset |
| GET | `/api/assets/{ticker}/prices` | Daily OHLCV (`days`) |
| GET | `/api/assets/{ticker}/predictions` | Selected model, latest forecast, per-model forecasts, backtest, forecast history, model runs |
| GET | `/api/assets/{ticker}/signals` | Raw extracted signals |
| GET | `/api/social/posts` | Paginated posts. Filters: `ticker`, `platform`, `sentiment`; `sort=recent|engagement` |
| GET | `/api/social/summary` | Mention ranking, trending, most bullish/bearish, source comparison, source timeline |
| GET | `/api/news` | Paginated news feed; `sort=recent|influence`, `sentiment` |
| GET | `/api/news/summary` | Distribution, detected events, per-asset news sentiment, divergence |
| GET | `/api/reports/{exchange}` | Full exchange report (rankings, heatmap, top lists, anomalies, model summary) |
| GET | `/api/reports/{exchange}/export.csv` | CSV export |
| GET | `/api/reports/{exchange}/export.pdf` | PDF export |
| GET | `/api/models/performance` | Model comparison + per-asset runs + methodology |
| GET | `/api/predictions/history` | Paginated predictions + evaluations; `kind=forecast|backtest`, `selected_only` |
| POST | `/api/ingestion/run` | Start the pipeline in the background. Body: `{"stages": [...], "exchanges": [...]}`, both optional. Returns 202 + `run_id` |
| GET | `/api/ingestion/runs` | Recent runs with per-agent steps and outputs |
| POST | `/api/predictions/train` | Retrain models + regenerate reports (background, 202) |
