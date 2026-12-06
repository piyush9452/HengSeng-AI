# Data sources

| Source | Used for | Access | Exchange | Code |
|---|---|---|---|---|
| **Yahoo Finance** via `yfinance` (≥ 1.8) | Daily OHLCV, 3 years | No key; delayed data for research | HKEX (`0700.HK`), KRX (`005930.KS`) | `app/services/market_data.py` |
| **LIHKG** via Apify | Forum thread titles, author, likes, replies, timestamp | Thread-search JSON endpoint. **Off by default**: robots.txt disallows `/api_v2/` | HKEX | `app/services/apify_sources.py` |
| **Telegram** via Apify | Channel posts, views, subscriber count | Public `t.me/s/<channel>` web preview only | HKEX + KRX | ″ |
| **Naver Finance discussion boards** via Apify | Post titles, author, views, likes, timestamp (KST to UTC) | Per-stock board `finance.naver.com/item/board.naver?code=…`. **Off by default**: robots.txt disallows all crawlers | KRX | ″ |
| **Exa** | News search (`category=news`, published-date window), verbatim text, AI summary | API key | Both | `app/services/exa_client.py` |
| **Anthropic Claude** | Structured trading-intelligence extraction | API key (optional) | Both | `app/services/llm_client.py` |

## Apify execution

All three social sources run through Apify's official **Cheerio Scraper** actor (`apify~cheerio-scraper`) with a source-specific `pageFunction`, called via `run-sync-get-dataset-items`. Settings:

* `maxConcurrency: 2` and bounded `maxRequestsPerCrawl`, to respect the platforms;
* `maxRequestRetries: 2` on Apify's side, and exponential backoff on 429/5xx on ours (`tenacity`, 3 attempts);
* Apify Proxy enabled; no cookies, logins or private content.

The actor ID can be overridden (`APIFY_CHEERIO_ACTOR`) if you prefer a dedicated marketplace actor. Normalizers map common field names defensively.

**Telegram channels must be supplied** (`TELEGRAM_CHANNELS_HKEX`, `TELEGRAM_CHANNELS_KRX`). The channels used during verification were public broadcast channels that were active and mentioned the universe on 2026-12-06:

* HKEX: `hongkongstocks`, `StockIntelligence`, `StockIntelligenceNews`, `AOSummit`, `mingtak`
* KRX: `moneythemestock`, `stock_messenger`, `growthresearch`, `skitteam`, `eqmirae`, `FastStockNews`

The scraper pages back through `t.me/s/<channel>?before=<id>` until it passes the lookback cutoff (at most 30 pages per channel).

**Apify actor approval:** `apify~cheerio-scraper` asks for full account permissions. Approve it once in the Apify console; the API returns `full-permission-actor-not-approved` with the approval link until you do, and the Social stage reports that message.

> **Verification status (2026-12-06):** Telegram via Apify was verified end to end. 11 channels returned 1,932 posts over 10 days; after ticker matching, repost dedupe and market-list filtering, 203 posts were stored for 9 of 10 assets (HSBC had no mentions in these channels). Exa news was verified (95 articles across 10 assets). If a source returns nothing, the Social stage reports `empty` or `failed` for that source, and no data is substituted.

**Quality filters.** Posts from the same author with identical text count once (channels re-broadcast adverts under new message ids). A post naming more than 3 universe assets, or listing 5 or more distinct exchange codes, is treated as a market-wide list (for example an automated turnover ranking) and skipped.

### Compliance check (2026-12-06)

| Site | robots.txt | Decision |
|---|---|---|
| `t.me` | none (404); `t.me/s/` is Telegram's public web preview | **Used** |
| `lihkg.com` | `Disallow: /` except `/thread/`, `/category/` (JavaScript-only shells with no server-rendered content); `/api_v2/` disallowed | **Off** (`ENABLE_LIHKG=false`) |
| `finance.naver.com` | `User-agent: * Disallow: /` | **Off** (`ENABLE_NAVER=false`) |
| `m.stock.naver.com`, `stock.naver.com` | Disallowed for all except Naver's own crawler | Not used |
| `reddit.com` | `Disallow: /` | Not used |

Both disabled integrations remain in the code. Enable them only with the platform's permission (for example, a data agreement). With them off, each exchange has **one** working social source (Telegram) instead of the two the brief asks for; see the README for options.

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
