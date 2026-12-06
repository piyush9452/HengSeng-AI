from __future__ import annotations

import re

from datetime import timedelta

from pydantic import BaseModel
from sqlalchemy import select

from app.agents.base import AgentContext, AgentOutput, BaseAgent
from app.database.session import session_scope
from app.models.orm import RawDocument, SocialPost
from app.services import apify_sources as src
from app.services import demo_data
from app.services.apify_client import ApifyClient
from app.services.repository import asset_dicts, prices_frame
from app.services.ticker_matcher import TickerMatcher
from app.utils.text import clean_text, content_hash, detect_language
from app.utils.timeutils import utcnow

# Two social sources per exchange.
SOURCES_BY_EXCHANGE = {"HKEX": ["lihkg", "telegram"], "KRX": ["naver", "telegram"]}

# Checked 2026-12-06: these sites' robots.txt disallow automated access to the pages we would need,
# so they are off by default (ENABLE_LIHKG / ENABLE_NAVER) to respect platform terms.
# A post naming more than this many universe assets is a market-wide list (turnover rankings,
# sector tables), not an opinion about each asset, so it is skipped.
MAX_ASSETS_PER_POST = 3
# ...and so is any post listing this many distinct exchange codes (e.g. "00100.HK", "(110990)"),
# which catches automated ranking tables even when they name few universe assets.
MAX_CODES_PER_POST = 5
_CODE_RE = re.compile(r"\b\d{4,6}\.(?:HK|KS|KQ)\b|\(\d{4,6}\)", re.I)


def is_market_list(text: str) -> bool:
    return len(set(_CODE_RE.findall(text))) >= MAX_CODES_PER_POST

ROBOTS_DISABLED = {
    "lihkg": "Disabled: lihkg.com robots.txt disallows /api_v2/ (thread pages are JS-only). Set ENABLE_LIHKG=true only with permission.",
    "naver": "Disabled: finance.naver.com robots.txt disallows all crawlers. Set ENABLE_NAVER=true only with permission.",
}


class SocialInput(BaseModel):
    exchanges: list[str] = ["HKEX", "KRX"]
    lookback_days: int = 10


class SourceStatus(BaseModel):
    exchange: str
    platform: str
    status: str  # success | failed | not_configured | empty
    fetched: int = 0
    stored: int = 0
    duplicates: int = 0
    unmatched: int = 0
    market_lists: int = 0
    message: str = ""


class SocialOutput(AgentOutput):
    sources: list[SourceStatus] = []


class SocialCollectionAgent(BaseAgent[SocialInput, SocialOutput]):
    name = "social_collection"
    responsibility = "Run Apify actors for configured social sources, normalize, match tickers, dedupe, store."
    Input = SocialInput
    Output = SocialOutput

    def execute(self, ctx: AgentContext, inp: SocialInput) -> SocialOutput:
        s = ctx.settings
        statuses: list[SourceStatus] = []
        client = ApifyClient(s.apify_token, s.apify_timeout_s) if s.apify_token else None
        for exch in inp.exchanges:
            with session_scope() as db:
                assets = asset_dicts(db, [exch])
            matcher = TickerMatcher(assets)
            for platform in SOURCES_BY_EXCHANGE.get(exch, []):
                st = SourceStatus(exchange=exch, platform=platform, status="success")
                try:
                    posts = self._collect(ctx, client, exch, platform, assets, inp.lookback_days, st)
                    if posts is not None:
                        self._store(ctx, posts, assets, matcher, inp.lookback_days, platform, st)
                except Exception as exc:  # noqa: BLE001 - one failing scraper must not stop the others
                    st.status, st.message = "failed", f"{type(exc).__name__}: {str(exc)[:300]}"
                    self.log.warning("%s/%s failed: %s", exch, platform, exc)
                statuses.append(st)

        stored = sum(x.stored for x in statuses)
        # Sources switched off on purpose (no key, or disabled for robots.txt) do not degrade the run.
        configured = [x for x in statuses if x.status != "not_configured"]
        ok = [x for x in configured if x.status in ("success", "empty")]
        if not configured:
            status = "skipped"
        else:
            status = "success" if len(ok) == len(configured) else "partial" if ok or stored else "failed"
        off = len(statuses) - len(configured)
        return SocialOutput(status=status, items=stored, sources=statuses,
                            message=f"{stored} new posts from {len(ok)}/{len(configured)} configured sources"
                                    + (f" ({off} disabled)" if off else ""))

    # ------------------------------------------------------------------
    def _collect(self, ctx, client, exch, platform, assets, days, st) -> list[src.NormalizedPost] | None:
        s = ctx.settings
        if ctx.dataset == "demo":
            out = []
            with session_scope() as db:
                for a in assets:
                    for p in demo_data.demo_social_posts(a, prices_frame(db, a["id"], "demo"), [platform], days):
                        out.append(src.NormalizedPost(**p, raw={"demo": True, **{k: str(v) for k, v in p.items()}}))
            st.fetched = len(out)
            return out
        if client is None:
            st.status, st.message = "not_configured", "APIFY_TOKEN not set"
            return None
        max_items = s.apify_max_items_per_source * len(assets)
        if platform == "lihkg":
            if not s.enable_lihkg:
                st.status, st.message = "not_configured", ROBOTS_DISABLED["lihkg"]
                return None
            run_input = src.lihkg_input(assets)
        elif platform == "naver":
            if not s.enable_naver:
                st.status, st.message = "not_configured", ROBOTS_DISABLED["naver"]
                return None
            run_input = src.naver_input(assets)
        elif platform == "telegram":
            raw_channels = s.telegram_channels_hkex if exch == "HKEX" else s.telegram_channels_krx
            channels = [c.strip().lstrip("@") for c in raw_channels.split(",") if c.strip()]
            if not channels:
                st.status, st.message = "not_configured", f"TELEGRAM_CHANNELS_{exch} not set"
                return None
            cutoff = (utcnow() - timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%S+00:00")
            run_input = src.telegram_input(channels, cutoff)
            max_items = max(max_items, 600 * len(channels))
        else:
            raise ValueError(platform)
        items = client.run_actor(s.apify_cheerio_actor, run_input, max_items)
        st.fetched = len(items)
        normalizer = src.NORMALIZERS[platform]
        posts = [p for p in (normalizer(i) for i in items if isinstance(i, dict)) if p is not None]
        if not posts:
            st.status, st.message = "empty", "Actor ran but returned no parseable posts"
        return posts

    def _store(self, ctx, posts, assets, matcher: TickerMatcher, days, platform, st: SourceStatus) -> None:
        cutoff = utcnow() - timedelta(days=days)
        by_ticker = {a["ticker"]: a for a in assets}
        with session_scope() as db:
            existing = set(db.execute(
                select(SocialPost.asset_id, SocialPost.content_hash).where(
                    SocialPost.dataset == ctx.dataset, SocialPost.source_platform == platform)
            ).all())
            for p in posts:
                if p.posted_at < cutoff or p.posted_at > utcnow() + timedelta(minutes=5):
                    continue
                text = clean_text(p.text)
                if len(text) < 2:
                    continue
                if p.hinted_ticker and p.hinted_ticker in by_ticker:
                    targets = [(by_ticker[p.hinted_ticker]["id"], "source")]
                else:
                    targets = [(m.asset_id, "alias") for m in matcher.match(text)]
                    if len(targets) > MAX_ASSETS_PER_POST or is_market_list(text):
                        st.market_lists += 1
                        continue
                if not targets:
                    st.unmatched += 1
                    continue
                # Same author + same text = one post (channels re-broadcast adverts and notes under new ids);
                # identical text from different authors stays separate.
                h = content_hash(platform, (p.author or "").strip().lower(), text)
                raw = RawDocument(dataset=ctx.dataset, source=f"apify:{platform}" if ctx.dataset == "live"
                                  else f"demo:{platform}", external_id=p.external_id,
                                  ingestion_run_id=ctx.run_id, payload=p.raw)
                db.add(raw)
                db.flush()
                for asset_id, method in targets:
                    if (asset_id, h) in existing:
                        st.duplicates += 1
                        continue
                    existing.add((asset_id, h))
                    db.add(SocialPost(
                        dataset=ctx.dataset, asset_id=asset_id, raw_document_id=raw.id, source_platform=platform,
                        external_id=p.external_id, author=clean_text(p.author, 200) or None, text=text,
                        url=p.url, language=detect_language(text), posted_at=p.posted_at, likes=p.likes,
                        reposts=p.reposts, replies=p.replies, views=p.views, follower_count=p.follower_count,
                        match_method=method, content_hash=h,
                    ))
                    st.stored += 1
