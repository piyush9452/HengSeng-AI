# HengSeng AI: Sentiment & Price Prediction Intelligence

A multi-agent research platform that collects social-media discussion and financial news about **HKEX** and **KRX** equities, scores financial sentiment, extracts evidence-backed trading intelligence, and forecasts the **next session's close** with walk-forward-validated models. Results appear in an institutional-style dashboard.

> Research output only. Sentiment scores and price predictions are statistical estimates, not investment advice. No profitability claim is made: see [Results](#results-honest-version).

![Executive dashboard](docs/screenshots/01-executive-dashboard.png)

## What it does

| | |
|---|---|
| **7 agents** | Market data · Social collection (Apify) · News research (Exa) · Sentiment (FinBERT / multilingual lexicon) · Financial intelligence (Claude, with a rules fallback) · Quantitative prediction · Reporting, coordinated by one orchestrator |
| **Universe** | 5 large caps per exchange (Tencent, Alibaba, HSBC, AIA, Meituan · Samsung, SK Hynix, NAVER, Hyundai, Kakao), configurable in `backend/app/core/universe.py` |
| **Social sources** | **Telegram** public channels for both exchanges (via Apify). LIHKG and Naver integrations exist but are off by default because their robots.txt disallows crawling ([details](docs/DATA_SOURCES.md#compliance-check-2026-12-06)) |
| **Models** | Previous-close baseline vs Random Forest vs XGBoost, chronological 70/15/15 split, walk-forward validation, model chosen on validation only |
| **Dashboard** | Executive overview · Asset explorer · Asset dossier (TradingView chart with S/R, backtest, forecast, sentiment pane) · Social · News · Predictions · Reports with CSV/PDF export |
| **Integrity** | Evidence validator rejects any price level not literally present in a cited source · prompt-injection fencing · look-ahead-bias tests · demo data clearly segregated and labelled |

## Quick start

### Option A: local (SQLite, no keys needed)

Requires Python 3.12+ and Node 20+. On macOS, XGBoost needs OpenMP: `brew install libomp`.

```bash
# Backend
cd backend
python3.12 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt            # optional FinBERT: pip install -r requirements-nlp.txt
cp ../.env.example ../.env                 # edit DATA_MODE / keys as desired
python -m app.pipelines.ingestion          # run all 7 agents once (~1-2 min, mostly model training)
uvicorn app.main:app --port 8000           # API + docs at http://localhost:8000/docs

# Frontend (new terminal)
cd frontend
npm install
npm run dev                                 # http://localhost:3000
```

### Option B: Docker (PostgreSQL)

```bash
cp .env.example .env          # set DATA_MODE and any keys
docker compose up --build     # db + backend + frontend; the pipeline bootstraps on first start
```

Open http://localhost:3000. Use **Refresh data** in the header to re-run the pipeline at any time.

## Modes

| `DATA_MODE` | Prices | Social / news | LLM |
|---|---|---|---|
| `demo` (default) | Synthetic | Synthetic multilingual posts and articles | Rule extractor |
| `live` | **Yahoo Finance (real, no key)** | Apify / Exa if keys are set; otherwise reported as **not configured** with empty states, never filled with fake data | Claude if `ANTHROPIC_API_KEY` is set, else rules |

Demo rows are stored with `dataset='demo'` and never mix with live rows. Every API response carries `meta.dataset` and `meta.is_sample_data`. The UI shows a permanent **SAMPLE DATA** banner, and links to synthetic sources are tagged `sample`.

**Verified live (2026-12-06):** Yahoo Finance prices, Telegram via Apify (203 matched posts over 10 days, 9 of 10 assets), Exa news (95 articles across 10 assets), FinBERT, and the Docker + PostgreSQL stack end to end. Apify's `cheerio-scraper` needs a one-time permission approval in the Apify console before its first run.

Keys (all optional, see `.env.example`): `APIFY_TOKEN`, `TELEGRAM_CHANNELS_HKEX`, `TELEGRAM_CHANNELS_KRX`, `EXA_API_KEY`, `ANTHROPIC_API_KEY`. The LLM extractor uses `claude-opus-5-5` with structured JSON output and server-side refusal fallback enabled.

## Pipeline

1. Configurable universe (5 assets/exchange)
2. Social posts, last 10 days (Apify `cheerio-scraper` with source-specific page functions)
3. News, last 10 days (Exa, `category=news`)
4. 3 years of daily OHLCV (Yahoo Finance)
5. All timestamps normalized to UTC (Naver KST, Telegram offsets, LIHKG epochs)
6. Deduplication (content hash; URL and title hash for news)
7. Ticker matching (source-specific boards plus multilingual alias matching)
8. Sentiment (FinBERT for English, lexicon for zh/ko), engagement weights
9. Aggregation to trading days via each exchange's **close time**, so nothing published after a close leaks into that day
10. Join with prices, lagged correctly
11. Train and evaluate (walk-forward)
12. Persist predictions, evaluations and reports

Run it from the CLI (`python -m app.pipelines.ingestion --stages prediction,reporting --exchanges HKEX`), from the dashboard, through `POST /api/ingestion/run`, or on a schedule (`REFRESH_INTERVAL_MINUTES`).

## Results (honest version)

On **real** Yahoo Finance data (live mode, sessions to 2026‑12‑04), validation selected the previous-close baseline for **8 of 10** assets. Random Forest beat the baseline's test MAE on 2/10 assets and XGBoost on 1/10, by at most ~1.6%. Directional accuracy across models and assets was 43–57%. This matches the near-random-walk behaviour of daily large-cap returns, and the dashboard reports it rather than hiding it.

**Sample-size caveat:** ten days of social data cover at most ~7 of ~735 sessions per asset, so the incremental value of sentiment **cannot be established statistically** from this run. The price models train on the long history, and the sentiment features are wired in, leakage-safe and flagged by `has_sentiment`. Running the scheduler over weeks accumulates the history needed for a proper test. Details: [docs/METHODOLOGY.md](docs/METHODOLOGY.md).

## Tests

```bash
cd backend && python -m pytest -q      # 25 tests, ~10 s
cd frontend && npm run typecheck && npm run lint && npm run build
```

Coverage includes: features unchanged when future prices are rewritten; after-close posts roll to the next session; walk-forward refits see only past rows; the evidence validator drops invented, misquoted or implausible levels; prompt-injection fencing; multilingual sentiment; UTC normalization of Naver and Telegram timestamps; an end-to-end pipeline run plus every major API endpoint (pagination, CSV/PDF export, standardized errors); and live mode without keys storing **zero** fabricated rows.

## Repository layout

```
backend/
  app/
    agents/      orchestrator + 7 agents (base class: schemas, logging, retries)
    api/         FastAPI routers
    core/        settings, logging, errors, asset universe
    database/    engine/session
    ml/          sentiment engine, features, models, walk-forward
    models/      SQLAlchemy ORM (13 tables)
    pipelines/   background/scheduled/CLI runs
    schemas/     Pydantic API schemas
    services/    Apify, Exa, Yahoo, Claude clients; analytics; reporting; PDF; demo data
    utils/       time and text hygiene
  tests/
frontend/        Next.js 15 · TypeScript · Tailwind 4 · Recharts · Lightweight Charts · Framer Motion · Radix
docs/            ARCHITECTURE · METHODOLOGY · DATA_SOURCES · API · screenshots/
```

## Documentation

* [Architecture, agents, DB schema, prompt-injection defences](docs/ARCHITECTURE.md)
* [Model and sentiment methodology, limitations](docs/METHODOLOGY.md)
* [Data sources, normalization, scraping policy](docs/DATA_SOURCES.md)
* [REST API reference](docs/API.md) (plus live OpenAPI at `/docs`)

## Responsible use

* Only public pages are collected; no logins, private groups or access-controlled content. Request concurrency is kept low. Users are responsible for complying with each platform's terms and the Apify actor permissions.
* API keys live only in backend environment variables. The frontend never sees them, and `.env` is git-ignored.
* Social posts and news are untrusted input: sanitized, fenced from LLM instructions, and rendered as plain text.
* Extracted claims carry citations and source URLs. AI-generated summaries are labelled separately from original text.

## Screenshots

| | |
|---|---|
| ![Asset explorer](docs/screenshots/02-asset-explorer.png) | ![Asset detail](docs/screenshots/03-asset-detail.png) |
| ![Social](docs/screenshots/04-social-intelligence.png) | ![News](docs/screenshots/05-news-intelligence.png) |
| ![Predictions](docs/screenshots/06-predictions.png) | ![Reports](docs/screenshots/07-reports.png) |

Screenshots are taken in **live** mode on 2026-12-06 (Yahoo prices, Exa news, Telegram via Apify). Hong Kong social coverage is thin in that window (10 posts), and the dashboard shows that rather than padding it.
