"""Maps free text to universe assets using aliases.

ASCII aliases are matched on word boundaries (so "AIA" does not match
"MALAIASIA"); CJK / Hangul aliases are matched as substrings because those
scripts do not use spaces between words.
"""
from __future__ import annotations

import re
from dataclasses import dataclass


@dataclass(frozen=True)
class Match:
    asset_id: int
    ticker: str
    hits: int
    relevance: float


class TickerMatcher:
    def __init__(self, assets: list[dict]):
        """``assets``: dicts with id, ticker, aliases."""
        self._patterns: list[tuple[int, str, re.Pattern]] = []
        for a in assets:
            parts = []
            for alias in sorted(set(a["aliases"] + [a["ticker"]]), key=len, reverse=True):
                if alias.isascii():
                    parts.append(rf"(?<![A-Za-z0-9]){re.escape(alias)}(?![A-Za-z0-9])")
                else:
                    parts.append(re.escape(alias))
            self._patterns.append((a["id"], a["ticker"], re.compile("|".join(parts), re.IGNORECASE)))

    def match(self, text: str) -> list[Match]:
        out = []
        for asset_id, ticker, pat in self._patterns:
            hits = len(pat.findall(text))
            if hits:
                # Saturating relevance: one mention 0.6, three or more ~1.0
                out.append(Match(asset_id, ticker, hits, min(1.0, 0.4 + 0.2 * hits)))
        return out
