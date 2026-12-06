"""Text hygiene for untrusted external content (social posts, news).

Scraped content is treated as untrusted data:
* control / zero-width characters are stripped,
* length is bounded,
* HTML is removed,
* before it reaches an LLM it is wrapped in delimiters and any text that
  imitates our delimiters or role markers is neutralised (see ``fence``).
"""
from __future__ import annotations

import hashlib
import html
import re
import unicodedata

_TAG_RE = re.compile(r"<[^>]+>")
_WS_RE = re.compile(r"\s+")
_ZERO_WIDTH = dict.fromkeys(map(ord, "​‌‍⁠﻿"), None)
_CJK_RE = re.compile(r"[぀-ヿ㐀-䶿一-鿿]")
_HANGUL_RE = re.compile(r"[가-힣]")


def clean_text(value: str | None, max_len: int = 4000) -> str:
    if not value:
        return ""
    s = html.unescape(_TAG_RE.sub(" ", str(value)))
    s = s.translate(_ZERO_WIDTH)
    s = "".join(ch for ch in s if unicodedata.category(ch)[0] != "C" or ch in "\n\t")
    s = _WS_RE.sub(" ", s).strip()
    return s[:max_len]


def detect_language(text: str) -> str:
    if _HANGUL_RE.search(text):
        return "ko"
    if _CJK_RE.search(text):
        return "zh"
    return "en"


def content_hash(*parts: str | None) -> str:
    norm = "|".join(_WS_RE.sub(" ", (p or "").lower()).strip() for p in parts)
    return hashlib.sha256(norm.encode("utf-8")).hexdigest()


_INJECTION_MARKERS = re.compile(
    r"(</?\s*untrusted[^>]*>|</?\s*system\s*>|\bignore (all|any|previous) (instructions|prompts)\b)",
    re.IGNORECASE,
)


def fence(doc_id: str, text: str) -> str:
    """Wrap untrusted text for inclusion in an LLM prompt."""
    safe = _INJECTION_MARKERS.sub("[removed]", text)
    return f'<untrusted_document id="{doc_id}">\n{safe}\n</untrusted_document>'


def safe_int(value, default: int = 0) -> int:
    if value is None:
        return default
    if isinstance(value, int | float):
        return int(value)
    s = str(value).strip().replace(",", "").lower()
    mult = 1
    for suf, m in (("k", 1_000), ("m", 1_000_000), ("b", 1_000_000_000), ("만", 10_000), ("萬", 10_000)):
        if s.endswith(suf):
            s, mult = s[: -len(suf)], m
            break
    try:
        return int(float(s) * mult)
    except ValueError:
        return default
