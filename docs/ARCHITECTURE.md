# Architecture

```
                         ┌──────────────────────── Orchestrator (app/agents/orchestrator.py) ───────────────────────┐
 POST /api/ingestion/run │                                                                                          │
 APScheduler (optional)  │  1 MarketDataAgent ─► 2 SocialCollectionAgent ─► 3 NewsResearchAgent ─► 4 SentimentAgent │
 CLI                     │        │ yfinance          │ Apify actors            │ Exa                 │ FinBERT/lexicon │
                         │        ▼                   ▼                         ▼                     ▼                 │
                         │  5 FinancialIntelligenceAgent ─► 6 QuantitativePredictionAgent ─► 7 ReportingAgent        │
                         │        │ Claude / rules            │ RF · XGBoost · baseline         │ rankings/anomalies    │
                         └────────┼───────────────────────────┼────────────────────────────────┼───────────────────────┘
                                  ▼                           ▼                                ▼
                            PostgreSQL / SQLite  (raw_documents → processed tables → signals/models/predictions/reports)
                                  ▲
                         FastAPI read API (app/api)  ◄──── Next.js 15 dashboard (frontend/)
```

## Agents

Every agent subclasses `BaseAgent` (`app/agents/base.py`) and declares a `responsibility`, a Pydantic `Input` and `Output`, and `execute()`. `BaseAgent.run()` adds:

* input validation;
* one `ingestion_logs` row per invocation (status, message, item count, full input/output JSON);
* bounded retries;
* conversion of any uncaught exception into a `failed` output, so one failing stage degrades the run instead of aborting it.

| # | Agent | Responsibility | External I/O | Failure behaviour |
|---|---|---|---|---|
| 1 | `MarketDataAgent` | Daily OHLCV, replace series per asset | Yahoo Finance | per-asset status; assets without prices are skipped downstream |
| 2 | `SocialCollectionAgent` | Run Apify actors for two sources per exchange, normalize, ticker-match, dedupe | Apify | per-source status: `success / empty / failed / not_configured` |
| 3 | `NewsResearchAgent` | Exa search per asset, relevance filter, URL+title dedupe, event tagging | Exa | `skipped` without key; per-asset errors |
| 4 | `SentimentAnalysisAgent` | Score unscored content, attach engagement weight and relevance | FinBERT (local) | lexicon fallback, model recorded per row |
| 5 | `FinancialIntelligenceAgent` | Direction, arguments, positions, support/resistance with citations | Claude (optional) | falls back to the rule extractor per asset; validator always applied |
| 6 | `QuantitativePredictionAgent` | Features, tuning, walk-forward evaluation, forecast, evaluation of matured forecasts | – | per-asset failures isolated |
| 7 | `ReportingAgent` | Exchange rankings, anomalies, insights; persisted to `reports` | – | – |

Concurrency: a process-wide lock means only one pipeline runs at a time. The API returns `409 pipeline_busy` otherwise.

## Untrusted content and prompt injection

Scraped text is data, never instructions:

1. Sanitized at ingestion (HTML, control and zero-width characters removed, length bounded).
2. Sent to the LLM only inside `<untrusted_document id="…">` fences. Anything imitating our delimiters, or common override phrases, is neutralised (`fence()`, unit-tested).
3. The system prompt tells the model to treat fenced content as data and to output only what it supports.
4. Structured output (JSON schema) plus Pydantic validation: the model cannot return free-form actions.
5. **Post-hoc evidence validation** (`app/services/intelligence.validate`). Every support/resistance level, position target and stop must (a) cite an existing document, (b) quote text that actually occurs in it, (c) be a number literally present in that document, and (d) fall within ±35% of the last close. Anything that fails is dropped and counted. The model can never introduce a price.
6. The frontend renders scraped text as text (React escaping), opens links with `rel="noopener noreferrer nofollow"`, and labels AI-generated summaries.

## Database

| Table | Purpose | Key constraints / indexes |
|---|---|---|
| `exchanges` | HKEX, KRX metadata incl. close time (UTC) | unique `code` |
| `assets` | Universe (5 per exchange), aliases | unique `ticker`, FK exchange |
| `raw_documents` | Untouched provider payloads | indexes on `dataset`, `source`, `ingestion_run_id` |
| `social_posts` | Normalized posts | unique `(dataset, content_hash, asset_id)`, index `(asset_id, posted_at)` |
| `news_articles` | Normalized articles; `excerpt` (verbatim) vs `ai_summary` | unique `(dataset, url_hash, asset_id)` |
| `sentiment_results` | Per-document scores + model + weights | unique `(content_type, content_id)` |
| `market_prices` | Daily OHLCV | unique `(dataset, asset_id, date)` |
| `extracted_signals` | Directions, levels, positions, arguments + evidence JSON | indexes on `asset_id`, `signal_type` |
| `model_runs` | One row per model per asset per training batch: params, splits, metrics, importances | index `batch_id` |
| `predictions` | `backtest` (test block) and `forecast` rows | index `(asset_id, target_date)` |
| `prediction_evaluations` | Actual outcome, error, direction hit | unique `prediction_id` |
| `ingestion_logs` | Orchestrator and agent run log | index `run_id`, `started_at` |
| `reports` | Persisted exchange reports | indexes on `dataset`, `exchange_id`, `generated_at` |

All data tables carry `dataset ∈ {live, demo}`, and every API response states which dataset it came from (`meta.dataset`, `meta.is_sample_data`). Tables are created with `create_all` at startup. For a long-lived deployment, add Alembic migrations.
