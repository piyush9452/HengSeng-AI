# Data sources

| Source | Used for | Access | Exchange | Code |
|---|---|---|---|---|
| **Yahoo Finance** via `yfinance` (≥ 1.8) | Daily OHLCV, 3 years | No key; delayed data for research | HKEX (`0700.HK`), KRX (`005930.KS`) | `app/services/market_data.py` |
| **LIHKG** via Apify | Forum thread titles, author, likes, replies, timestamp | Public thread-search JSON endpoint | HKEX | `app/services/apify_sources.py` |
| **Telegram** via Apify | Channel posts, views, subscriber count | Public `t.me/s/<channel>` web preview only | HKEX + KRX | ″ |
| **Naver Finance discussion boards** via Apify | Post titles, author, views, likes, timestamp (KST to UTC) | Public per-stock board `finance.naver.com/item/board.naver?code=…` | KRX | ″ |
| **Exa** | News search (`category=news`, published-date window), verbatim text, AI summary | API key | Both | `app/services/exa_client.py` |
| **Anthropic Claude** | Structured trading-intelligence extraction | API key (optional) | Both | `app/services/llm_client.py` |

## Apify execution

All three social sources run through Apify's official **Cheerio Scraper** actor (`apify~cheerio-scraper`) with a source-specific `pageFunction`, called via `run-sync-get-dataset-items`. Settings:

* `maxConcurrency: 2` and bounded `maxRequestsPerCrawl`, to respect the platforms;
* `maxRequestRetries: 2` on Apify's side, and exponential backoff on 429/5xx on ours (`tenacity`, 3 attempts);
* Apify Proxy enabled; no cookies, logins or private content.

The actor ID can be overridden (`APIFY_CHEERIO_ACTOR`) if you prefer a dedicated marketplace actor. Normalizers map common field names defensively.

**Telegram channels must be supplied** (`TELEGRAM_CHANNELS_HKEX`, `TELEGRAM_CHANNELS_KRX`). No defaults are shipped: pick public channels you are permitted to collect from.

> **Live-scraper status:** the integrations are implemented against each site's public page or endpoint structure, but they have **not** been exercised against live Apify runs in this repository (no token was available during development). Site markup and endpoint shapes change. If a source returns nothing, the Social stage reports `empty` or `failed` for that source, and no data is substituted.

## Normalization

* **Timestamps**: everything is stored as naive UTC. Naver's `YYYY.MM.DD HH:MM` is parsed as Asia/Seoul. Telegram and Exa ISO strings are converted with their offsets. LIHKG epochs are UTC by definition.
* **Counts**: `1.2K`, `3.4M`, `1,234` and `만`/`萬` are parsed by `safe_int`.
* **Text**: HTML stripped, zero-width and control characters removed, length bounded (`app/utils/text.py`).

## Ticker matching and deduplication

* Ticker-specific sources (a Naver board for a code, a LIHKG query for a company) carry a hinted ticker: `match_method=source`, relevance 1.0.
* Channel-wide sources (Telegram) are matched by aliases (`app/core/universe.py`). ASCII aliases match on word boundaries; CJK and Hangul aliases match as substrings. A post can map to several assets.
* Social dedupe: SHA-256 of (platform, external id, normalized text), unique per asset and dataset.
* News dedupe: URL hash *and* title hash per asset, which also catches syndicated copies. Articles that never name the company are dropped as irrelevant.

## Raw vs processed

Every fetched payload is stored untouched in `raw_documents`. Processed rows (`social_posts`, `news_articles`, `market_prices`) reference it through `raw_document_id`, so each record can be traced back to its source.

## Demo data

`DATA_MODE=demo` generates synthetic prices (a fat-tailed random walk with volatility clustering), multilingual posts and news (`app/services/demo_data.py`). These are stored with `dataset='demo'`, their URLs use the reserved `.invalid` TLD, and the UI shows a permanent SAMPLE DATA banner plus `sample` tags on links. Synthetic post sentiment depends only on **past** synthetic returns, so no artificial predictive edge is planted.
