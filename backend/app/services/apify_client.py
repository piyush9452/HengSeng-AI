"""Thin Apify REST client (https://docs.apify.com/api/v2).

Uses ``run-sync-get-dataset-items`` so a single HTTP call starts the actor,
waits for completion and returns dataset items. Transient errors (429/5xx,
network) are retried with exponential backoff.
"""
from __future__ import annotations

import httpx
from tenacity import retry, retry_if_exception, stop_after_attempt, wait_exponential

from app.core.logging import get_logger

log = get_logger("apify")
API = "https://api.apify.com/v2"


class ApifyError(RuntimeError):
    pass


def _transient(exc: BaseException) -> bool:
    if isinstance(exc, httpx.TransportError):
        return True
    return isinstance(exc, httpx.HTTPStatusError) and exc.response.status_code in (429, 500, 502, 503, 504)


class ApifyClient:
    def __init__(self, token: str, timeout_s: int = 240):
        self.token = token
        self.timeout_s = timeout_s

    @retry(
        retry=retry_if_exception(_transient),
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=2, min=2, max=30),
        reraise=True,
    )
    def run_actor(self, actor_id: str, run_input: dict, max_items: int = 500) -> list[dict]:
        url = f"{API}/acts/{actor_id}/run-sync-get-dataset-items"
        params = {"timeout": self.timeout_s, "limit": max_items, "clean": "true"}
        headers = {"Authorization": f"Bearer {self.token}"}
        with httpx.Client(timeout=self.timeout_s + 30) as client:
            resp = client.post(url, params=params, json=run_input, headers=headers)
        if resp.status_code in (401, 403):
            try:  # surface Apify's reason, e.g. an actor that needs its permissions approved in the console
                err = resp.json().get("error", {})
                detail = f"{err.get('type', '')}: {err.get('message', '')}".strip(": ")
            except ValueError:
                detail = ""
            raise ApifyError(f"Apify rejected credentials or actor permissions ({resp.status_code}) {detail}".strip())
        if resp.status_code == 404:
            raise ApifyError(f"Apify actor '{actor_id}' not found")
        resp.raise_for_status()
        data = resp.json()
        if not isinstance(data, list):
            raise ApifyError("Unexpected Apify response shape")
        log.info("actor %s returned %d items", actor_id, len(data))
        return data
