"""Financial sentiment scoring.

* English text -> FinBERT (ProsusAI/finbert) when ``transformers`` + ``torch``
  are installed (requirements-nlp.txt).
* Chinese / Korean text, or when FinBERT is unavailable -> a transparent
  financial lexicon model covering English, Cantonese/Traditional Chinese and
  Korean trading vocabulary.

FinBERT was trained on English financial news; applying it to Cantonese forum
slang or Korean board posts would be invalid, so language routing is explicit
and each stored result records which model produced it.

Output: probabilities (positive, negative, neutral) and score = p_pos - p_neg.
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass
from functools import lru_cache

from app.core.logging import get_logger
from app.utils.text import detect_language

log = get_logger("sentiment")


@dataclass(frozen=True)
class SentimentScore:
    label: str
    score: float
    p_positive: float
    p_negative: float
    p_neutral: float
    model: str


_LEXICON: dict[str, dict[str, float]] = {
    "en": {
        # positive
        "beat": 1.0, "beats": 1.0, "surge": 1.2, "surges": 1.2, "rally": 1.0, "gain": 0.7, "gains": 0.7,
        "upgrade": 1.0, "raises": 0.8, "raise": 0.6, "record": 0.6, "strong": 0.7, "growth": 0.6,
        "buyback": 0.9, "outperform": 1.0, "bullish": 1.2, "buy": 0.6, "profit": 0.5, "partnership": 0.5,
        "breakout": 0.9, "rebound": 0.8, "upside": 0.8, "exceeds": 0.9, "expands": 0.5, "secures": 0.5,
        # negative
        "miss": -1.0, "misses": -1.0, "slide": -1.0, "slides": -1.0, "plunge": -1.3, "falls": -0.8,
        "drop": -0.8, "downgrade": -1.1, "cut": -0.8, "cuts": -0.8, "warns": -1.0, "weak": -0.8,
        "weaker": -0.8, "lawsuit": -0.9, "probe": -0.9, "review": -0.3, "regulators": -0.4,
        "bearish": -1.2, "sell": -0.6, "loss": -0.8, "losses": -0.8, "pressure": -0.6, "slowing": -0.6,
        "risk": -0.4, "decline": -0.8, "fine": -0.5, "short": -0.4, "default": -1.2,
    },
    "zh": {
        "睇好": 1.0, "看好": 1.0, "勁": 0.7, "升": 0.6, "突破": 0.9, "起飛": 1.1, "吸": 0.6, "加倉": 0.9,
        "企穩": 0.7, "回購": 0.9, "好友": 0.8, "低估": 0.8, "偏低": 0.6, "利好": 1.0, "買入": 0.8, "反彈": 0.7,
        "長線": 0.3, "創新高": 1.0, "跑贏": 0.8,
        "跌": -0.7, "跌穿": -1.1, "止蝕": -0.9, "沽": -0.8, "減持": -0.9, "淡友": -0.9, "看淡": -1.0,
        "盈利預警": -1.3, "監管": -0.5, "風險": -0.5, "萎縮": -0.6, "阻力太大": -0.7, "利淡": -1.0,
        "賣出": -0.8, "插水": -1.2, "爆煲": -1.3, "唔掂": -0.8,
    },
    "ko": {
        "매수": 0.8, "상승": 0.8, "급등": 1.2, "돌파": 0.9, "저평가": 0.8, "순매수": 0.8, "기대": 0.5,
        "호재": 1.0, "좋다": 0.6, "목표가": 0.4, "반등": 0.7, "신고가": 1.0, "추가 매수": 0.9,
        "매도": -0.8, "하락": -0.8, "손절": -0.9, "우려": -0.7, "고점": -0.5, "공매도": -0.7,
        "악재": -1.0, "폭락": -1.3, "밀림": -0.6, "조심": -0.4, "깨지면": -0.6, "못 뚫고": -0.6,
    },
}
_NEGATORS = {"en": re.compile(r"\b(not|no|never|without)\s+$", re.I), "zh": re.compile(r"(唔|不|冇|未)$"),
             "ko": re.compile(r"(안|못)\s*$")}


def lexicon_score(text: str, lang: str | None = None) -> SentimentScore:
    lang = lang or detect_language(text)
    lex = _LEXICON.get(lang, _LEXICON["en"])
    lowered = text.lower()
    total, hits = 0.0, 0
    for term, w in lex.items():
        if lang == "en":
            pattern = re.compile(rf"\b{re.escape(term)}\b")
        else:
            pattern = re.compile(re.escape(term))
        for m in pattern.finditer(lowered):
            prefix = lowered[max(0, m.start() - 8): m.start()]
            sign = -1.0 if _NEGATORS[lang].search(prefix) else 1.0
            total += sign * w
            hits += 1
    # Map raw polarity to probabilities with a temperature; more evidence -> less neutral.
    polarity = math.tanh(total / 1.5)
    strength = 1 - math.exp(-hits / 1.5)
    p_pos = max(0.0, polarity) * strength
    p_neg = max(0.0, -polarity) * strength
    p_neu = 1.0 - p_pos - p_neg
    return _finalize(p_pos, p_neg, p_neu, f"lexicon-{lang}")


def _finalize(p_pos: float, p_neg: float, p_neu: float, model: str) -> SentimentScore:
    probs = {"positive": p_pos, "negative": p_neg, "neutral": p_neu}
    label = max(probs, key=probs.get)
    score = round(p_pos - p_neg, 4)
    # Small differences are not informative -> neutral
    if label != "neutral" and abs(score) < 0.15:
        label = "neutral"
    return SentimentScore(label, score, round(p_pos, 4), round(p_neg, 4), round(p_neu, 4), model)


class SentimentEngine:
    def __init__(self, use_finbert: bool = True, finbert_model: str = "ProsusAI/finbert"):
        self.finbert_model = finbert_model
        self._pipe = _load_finbert(finbert_model) if use_finbert else None

    @property
    def finbert_available(self) -> bool:
        return self._pipe is not None

    def score_many(self, texts: list[str]) -> list[SentimentScore]:
        langs = [detect_language(t) for t in texts]
        results: list[SentimentScore | None] = [None] * len(texts)
        en_idx = [i for i, lang in enumerate(langs) if lang == "en"]
        if self._pipe is not None and en_idx:
            outputs = self._pipe([texts[i][:2000] for i in en_idx], batch_size=16, truncation=True, top_k=None)
            for i, out in zip(en_idx, outputs, strict=True):
                p = {d["label"].lower(): float(d["score"]) for d in out}
                results[i] = _finalize(p.get("positive", 0), p.get("negative", 0), p.get("neutral", 0),
                                       "finbert")
        for i, r in enumerate(results):
            if r is None:
                results[i] = lexicon_score(texts[i], langs[i])
        return results  # type: ignore[return-value]


@lru_cache(maxsize=1)
def _load_finbert(model_name: str):
    try:
        from transformers import pipeline  # type: ignore
    except ImportError:
        log.info("transformers not installed; FinBERT disabled (lexicon fallback in use)")
        return None
    try:
        return pipeline("text-classification", model=model_name, tokenizer=model_name)
    except Exception as exc:  # model download / torch issues
        log.warning("FinBERT unavailable (%s); lexicon fallback in use", exc)
        return None


def engagement_weight(likes: int, reposts: int, replies: int, views: int, followers: int | None) -> float:
    """Engagement weight with dampened reach.

    w = (1 + ln(1 + likes + 2*reposts + replies + views/100))
        * (1 + 0.5 * min(log10(1 + followers), 6) / 6)

    Logs make influence grow sub-linearly, the follower term is capped at
    1e6 followers (max x1.5), and the final weight is clipped to [1, 10] so a
    single viral account cannot dominate an asset's aggregate.
    """
    interactions = max(0, likes) + 2 * max(0, reposts) + max(0, replies) + max(0, views) / 100.0
    base = 1.0 + math.log1p(interactions)
    reach = 1.0 + 0.5 * min(math.log10(1 + max(0, followers or 0)), 6.0) / 6.0
    return round(min(10.0, max(1.0, base * reach)), 4)
