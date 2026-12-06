from __future__ import annotations

import re
from urllib.parse import urlparse

from pydantic import BaseModel
from sqlalchemy import select

from app.agents.base import AgentContext, AgentOutput, BaseAgent
from app.database.session import session_scope
from app.models.orm import NewsArticle, RawDocument
from app.services import demo_data
from app.services.exa_client import ExaClient, parse_published
from app.services.repository import asset_dicts
from app.services.ticker_matcher import TickerMatcher
from app.utils.text import clean_text, content_hash

EVENT_PATTERNS = {
    "earnings": r"\b(earnings|results|revenue|profit|quarter(ly)?|Q[1-4])\b",
    "guidance": r"\b(guidance|outlook|forecast|warns?)\b",
    "buyback": r"\b(buy ?back|repurchase)\b",
    "dividend": r"\bdividend",
    "regulation": r"\b(regulat\w*|probe|investigation|antitrust|fine[ds]?|sanction\w*)\b",
    "m&a": r"\b(acqui\w+|merger|takeover|stake|divest\w*)\b",
    "rating_change": r"\b(upgrade[sd]?|downgrade[sd]?|price target|rating)\b",
    "management": r"\b(CEO|CFO|chief executive|appoint\w*|resign\w*)\b",
    "legal": r"\b(lawsuit|litigation|court|settle\w*)\b",
    "product": r"\b(launch\w*|unveil\w*|chip|model|product)\b",
}
_EVENT_RE = {k: re.compile(v, re.I) for k, v in EVENT_PATTERNS.items()}


def detect_events(text: str) -> list[str]:
    return [k for k, pat in _EVENT_RE.items() if pat.search(text)]



def title_key(title: str) -> str:
    """Hash of a title with aggregator decoration removed, so the same story filed under
    different prefixes ("SK HYNIX | ...", "GOLDMAN SACHS GROUP | ...") or publisher suffixes
    ("... | Site", "... - Site") dedupes to one article."""
    t = title.strip()
    t = re.sub(r"^[A-Z0-9 &.,'()-]{2,60}\s*\|\s*", "", t)   # upper-case ticker/company prefix
    t = re.sub(r"\s+[|\-–—]\s+[^|\-–—]{2,40}$", "", t)      # trailing " | Publisher"
    return content_hash(re.sub(r"\W+", " ", t).strip().lower())

class NewsInput(BaseModel):
    exchanges: list[str] = ["HKEX", "KRX"]
    lookback_days: int = 10
    per_asset: int = 10


class NewsOutput(AgentOutput):
    per_asset: dict[str, dict] = {}
    configured: bool = True


class NewsResearchAgent(BaseAgent[NewsInput, NewsOutput]):
    name = "news_research"
    responsibility = "Discover asset-specific financial news with Exa; filter irrelevant items; dedupe; store."
    Input = NewsInput
    Output = NewsOutput

    def execute(self, ctx: AgentContext, inp: NewsInput) -> NewsOutput:
        if ctx.dataset == "live" and not ctx.settings.exa_api_key:
            return NewsOutput(status="skipped", configured=False, message="EXA_API_KEY not set")
        client = ExaClient(ctx.settings.exa_api_key) if ctx.dataset == "live" else None
        with session_scope() as db:
            assets = asset_dicts(db, inp.exchanges)
        per_asset, stored_total, failures = {}, 0, 0
        for a in assets:
            stats = {"fetched": 0, "stored": 0, "duplicates": 0, "irrelevant": 0}
            try:
                if client is None:
                    results = demo_data.demo_news(a, inp.lookback_days)
                else:
                    query = f"{a['name']} ({a['ticker']}) stock news"
                    results = client.search_news(query, inp.lookback_days, inp.per_asset,
                                                 summary_query=f"What is the impact on {a['name']} shares?")
                stats["fetched"] = len(results)
                self._store(ctx, a, results, stats)
                stats["status"] = "success"
            except Exception as exc:  # noqa: BLE001
                failures += 1
                stats.update(status="failed", error=f"{type(exc).__name__}: {str(exc)[:200]}")
            per_asset[a["ticker"]] = stats
            stored_total += stats["stored"]
        status = "success" if not failures else ("failed" if failures == len(assets) else "partial")
        return NewsOutput(status=status, items=stored_total, per_asset=per_asset,
                          message=f"{stored_total} new articles; {failures} asset queries failed")

    def _store(self, ctx: AgentContext, a: dict, results: list[dict], stats: dict) -> None:
        matcher = TickerMatcher([a])
        with session_scope() as db:
            seen_urls = set(db.scalars(select(NewsArticle.url_hash).where(
                NewsArticle.dataset == ctx.dataset, NewsArticle.asset_id == a["id"])))
            seen_titles = set(title_key(t) for t in db.scalars(select(NewsArticle.title).where(
                NewsArticle.dataset == ctx.dataset, NewsArticle.asset_id == a["id"])))
            for r in results:
                url = (r.get("url") or "").strip()
                title = clean_text(r.get("title"), 1000)
                published = parse_published(r.get("publishedDate"))
                if not url.startswith(("http://", "https://")) or not title or not published:
                    stats["irrelevant"] += 1
                    continue
                excerpt = clean_text(r.get("text"), 2500)
                summary = clean_text(r.get("summary"), 1500) or None
                # Relevance filter: the company must be named in title or body text.
                matches = matcher.match(f"{title} {excerpt}")
                if not matches:
                    stats["irrelevant"] += 1
                    continue
                uh, th = content_hash(url), title_key(title)
                if uh in seen_urls or th in seen_titles:  # syndicated copies share titles
                    stats["duplicates"] += 1
                    continue
                seen_urls.add(uh)
                seen_titles.add(th)
                raw = RawDocument(dataset=ctx.dataset, source="exa" if ctx.dataset == "live" else "demo:news",
                                  external_id=r.get("id") or url, ingestion_run_id=ctx.run_id, payload=r)
                db.add(raw)
                db.flush()
                db.add(NewsArticle(
                    dataset=ctx.dataset, asset_id=a["id"], raw_document_id=raw.id, url=url, url_hash=uh,
                    title=title, source_domain=urlparse(url).netloc.removeprefix("www."),
                    author=clean_text(r.get("author"), 200) or None, published_at=published,
                    excerpt=excerpt or None, ai_summary=summary, relevance=matches[0].relevance,
                    events=detect_events(f"{title} {excerpt[:600]}"),
                ))
                stats["stored"] += 1
