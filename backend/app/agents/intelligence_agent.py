from __future__ import annotations

from datetime import timedelta

from pydantic import BaseModel
from sqlalchemy import delete, select

from app.agents.base import AgentContext, AgentOutput, BaseAgent
from app.database.session import session_scope
from app.models.orm import ExtractedSignal, MarketPrice, NewsArticle, SentimentResult, SocialPost
from app.services.intelligence import EvidenceDoc, Intelligence, Level, LLMExtractor, RuleExtractor, validate
from app.services.llm_client import LLMClient, LLMUnavailable
from app.services.repository import asset_dicts
from app.utils.timeutils import utcnow

MAX_SOCIAL_DOCS = 40
MAX_NEWS_DOCS = 12


class IntelInput(BaseModel):
    exchanges: list[str] = ["HKEX", "KRX"]
    lookback_days: int = 10


class IntelOutput(AgentOutput):
    per_asset: dict[str, dict] = {}
    extractor: str = "rules"


def cluster_levels(levels: list[Level], tol: float = 0.006) -> list[tuple[float, list[Level]]]:
    """Group near-identical levels (within ``tol`` relative distance)."""
    clusters: list[tuple[float, list[Level]]] = []
    for lv in sorted(levels, key=lambda x: x.price):
        if clusters and abs(lv.price - clusters[-1][0]) / clusters[-1][0] <= tol:
            clusters[-1][1].append(lv)
        else:
            clusters.append((lv.price, [lv]))
    return sorted(clusters, key=lambda c: -len(c[1]))


class FinancialIntelligenceAgent(BaseAgent[IntelInput, IntelOutput]):
    name = "financial_intelligence"
    responsibility = ("Extract evidence-backed directions, arguments, positions and support/resistance "
                      "levels; reject any level not literally present in a cited source.")
    Input = IntelInput
    Output = IntelOutput

    def execute(self, ctx: AgentContext, inp: IntelInput) -> IntelOutput:
        extractor = RuleExtractor()
        llm_note = ""
        if ctx.dataset == "live" and ctx.settings.anthropic_api_key:
            try:
                extractor = LLMExtractor(LLMClient(ctx.settings.anthropic_api_key, ctx.settings.llm_model))
            except LLMUnavailable as exc:
                llm_note = f"LLM unavailable ({exc}); rules used"
        out = IntelOutput(extractor=extractor.name)
        with session_scope() as db:
            assets = asset_dicts(db, inp.exchanges)
        for a in assets:
            docs, refs, last_close = self._evidence(ctx, a, inp.lookback_days)
            if not docs:
                out.per_asset[a["ticker"]] = {"status": "empty", "docs": 0}
                continue
            used = extractor.name
            try:
                intel = extractor.extract(a["name"], docs, last_close)
            except Exception as exc:  # noqa: BLE001 - fall back to deterministic rules
                self.log.warning("%s: %s failed (%s); falling back to rules", a["ticker"], extractor.name, exc)
                intel, used = RuleExtractor().extract(a["name"], docs, last_close), "rules(fallback)"
            intel = validate(intel, {d.doc_id: d for d in docs}, last_close)
            n = self._persist(ctx, a, intel, refs, last_close)
            out.per_asset[a["ticker"]] = {"status": "success", "docs": len(docs), "signals": n,
                                          "extractor": used, "dropped": intel.dropped}
            out.items += n
        out.message = f"{out.items} signals for {len(out.per_asset)} assets. {llm_note}".strip()
        return out

    def _evidence(self, ctx, a, days):
        since = utcnow() - timedelta(days=days)
        with session_scope() as db:
            last = db.scalars(select(MarketPrice).where(MarketPrice.asset_id == a["id"],
                                                        MarketPrice.dataset == ctx.dataset)
                              .order_by(MarketPrice.date.desc()).limit(1)).first()
            sent = {(r.content_type, r.content_id): r for r in db.scalars(
                select(SentimentResult).where(SentimentResult.asset_id == a["id"],
                                              SentimentResult.dataset == ctx.dataset))}
            posts = db.scalars(select(SocialPost).where(SocialPost.asset_id == a["id"],
                                                        SocialPost.dataset == ctx.dataset,
                                                        SocialPost.posted_at >= since)).all()
            news = db.scalars(select(NewsArticle).where(NewsArticle.asset_id == a["id"],
                                                        NewsArticle.dataset == ctx.dataset,
                                                        NewsArticle.published_at >= since)
                              .order_by(NewsArticle.published_at.desc()).limit(MAX_NEWS_DOCS)).all()
        docs, refs = [], {}
        scored = []
        for p in posts:
            r = sent.get(("social", p.id))
            scored.append((r.engagement_weight if r else 1.0, r.score if r else 0.0, p))
        # Most-engaged posts first, plus every post that mentions a number (potential levels)
        scored.sort(key=lambda t: -t[0])
        chosen = scored[:MAX_SOCIAL_DOCS] + [t for t in scored[MAX_SOCIAL_DOCS:]
                                             if any(ch.isdigit() for ch in t[2].text)][:40]
        for w, s, p in chosen:
            did = f"S{p.id}"
            docs.append(EvidenceDoc(did, "social", p.text, p.url, w, s))
            refs[did] = {"type": "social", "id": p.id, "url": p.url, "platform": p.source_platform,
                         "author": p.author, "posted_at": p.posted_at.isoformat()}
        for n in news:
            r = sent.get(("news", n.id))
            did = f"N{n.id}"
            docs.append(EvidenceDoc(did, "news", f"{n.title}. {(n.excerpt or '')[:800]}", n.url, 2.0,
                                    r.score if r else 0.0))
            refs[did] = {"type": "news", "id": n.id, "url": n.url, "title": n.title,
                         "posted_at": n.published_at.isoformat()}
        return docs, refs, (last.close if last else None)

    def _persist(self, ctx, a, intel: Intelligence, refs: dict, last_close: float | None) -> int:
        def ev(doc_id: str, quote: str | None = None) -> dict:
            return {**refs.get(doc_id, {"type": "unknown"}), "doc_id": doc_id, "quote": quote}

        rows: list[ExtractedSignal] = []
        base = {"dataset": ctx.dataset, "asset_id": a["id"], "ingestion_run_id": ctx.run_id,
                "extractor": intel.extractor}
        rows.append(ExtractedSignal(signal_type="direction", text=intel.suggested_direction, **base))
        rows.append(ExtractedSignal(signal_type="summary", text=intel.summary, **base))
        for kind, levels in (("support", intel.support_levels), ("resistance", intel.resistance_levels)):
            for price, members in cluster_levels(levels)[:6]:
                # Classify relative to the last close: a "support" above price is really overhead.
                rel = "below" if last_close and price < last_close else "above"
                rows.append(ExtractedSignal(
                    signal_type=kind, value=price, text=f"{kind} {price:g}",
                    attributes={"mentions": len(members), "relative_to_last_close": rel,
                                "distance_pct": round((price / last_close - 1) * 100, 2) if last_close else None},
                    evidence=[ev(m.evidence_id, m.quote) for m in members[:5]], **base))
        for p in intel.positions[:15]:
            rows.append(ExtractedSignal(
                signal_type="position", text=p.stance, value=p.target,
                attributes={"entry": p.entry, "target": p.target, "stop": p.stop},
                evidence=[ev(p.evidence_id, p.quote)], **base))
        for kind, args in (("bullish_argument", intel.bullish_arguments),
                           ("bearish_argument", intel.bearish_arguments), ("key_event", intel.key_events)):
            for arg in args[:8]:
                rows.append(ExtractedSignal(signal_type=kind, text=arg.text,
                                            evidence=[ev(i) for i in arg.evidence_ids[:5]], **base))
        with session_scope() as db:
            db.execute(delete(ExtractedSignal).where(ExtractedSignal.asset_id == a["id"],
                                                     ExtractedSignal.dataset == ctx.dataset))
            db.add_all(rows)
        return len(rows)
