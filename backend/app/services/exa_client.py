"""Exa search client (https://docs.exa.ai/reference/search).

For each asset we query the ticker + company name, restricted to the news
category and a published-date window. Exa returns verbatim page text (stored
as ``excerpt``) and, on request, an AI-generated summary (stored separately as
``ai_summary`` and always labelled as AI-generated in the UI).
"""
from __future__ import annotations

from datetime import datetime, timedelta

import httpx
from tenacity import retry, retry_if_exception, stop_after_attempt, wait_exponential

from app.core.logging import get_logger
from app.utils.timeutils import utcnow

log = get_logger("exa")
EXA_URL = "https://api.exa.ai/search"


class ExaError(RuntimeError):
    pass


def _transient(exc: BaseException) -> bool:
    if isinstance(exc, httpx.TransportError):
        return True
    return isinstance(exc, httpx.HTTPStatusError) and exc.response.status_code in (429, 500, 502, 503, 504)


class ExaClient:
    def __init__(self, api_key: str, timeout_s: int = 45):
        self.api_key = api_key
        self.timeout_s = timeout_s

    @retry(
        retry=retry_if_exception(_transient),
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=1.5, min=2, max=20),
        reraise=True,
    )
    def search_news(self, query: str, days: int, num_results: int = 10,
                    summary_query: str | None = None) -> list[dict]:
        start = (utcnow() - timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%S.000Z")
        body = {
            "query": query,
            "type": "auto",
            "category": "news",
            "numResults": num_results,
            "startPublishedDate": start,
            "contents": {
                "text": {"maxCharacters": 2500},
                "summary": {"query": summary_query or f"What does this mean for {query} shareholders?"},
            },
        }
        headers = {"x-api-key": self.api_key, "content-type": "application/json"}
        with httpx.Client(timeout=self.timeout_s) as client:
            resp = client.post(EXA_URL, json=body, headers=headers)
        if resp.status_code in (401, 403):
            raise ExaError(f"Exa rejected the API key ({resp.status_code})")
        resp.raise_for_status()
        results = resp.json().get("results", [])
        log.info("exa '%s' -> %d results", query, len(results))
        return results


def parse_published(value: str | None) -> datetime | None:
    from app.utils.timeutils import to_utc_naive

    return to_utc_naive(value)
