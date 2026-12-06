"""Claude client for structured financial-intelligence extraction.

* Structured output via ``output_config.format`` (JSON schema), then validated
  again with Pydantic on our side.
* Server-side refusal fallback is enabled (``fallbacks="default"``); a final
  ``stop_reason == "refusal"`` is treated as "no extraction", never retried
  with a weaker prompt.
* Scraped content is passed only inside ``<untrusted_document>`` fences and the
  system prompt instructs the model to treat it as data.
"""
from __future__ import annotations

import json

from app.core.logging import get_logger

log = get_logger("llm")


class LLMUnavailable(RuntimeError):
    pass


class LLMClient:
    def __init__(self, api_key: str | None, model: str):
        if not api_key:
            raise LLMUnavailable("ANTHROPIC_API_KEY not set")
        import anthropic

        self._anthropic = anthropic
        self.client = anthropic.Anthropic(api_key=api_key, max_retries=3, timeout=180)
        self.model = model

    def extract_json(self, system: str, user: str, schema: dict, max_tokens: int = 16000) -> dict:
        a = self._anthropic
        try:
            resp = self.client.beta.messages.create(
                model=self.model,
                max_tokens=max_tokens,
                system=system,
                messages=[{"role": "user", "content": user}],
                thinking={"type": "adaptive"},
                output_config={"effort": "medium", "format": {"type": "json_schema", "schema": schema}},
                betas=["server-side-fallback-2026-07-01"],
                fallbacks="default",
            )
        except a.AuthenticationError as exc:
            raise LLMUnavailable("Anthropic rejected the API key") from exc
        except a.RateLimitError as exc:
            raise LLMUnavailable("Anthropic rate limit exceeded after retries") from exc
        except a.APIStatusError as exc:
            raise LLMUnavailable(f"Anthropic API error {exc.status_code}: {exc.message}") from exc
        except a.APIConnectionError as exc:
            raise LLMUnavailable("Could not reach the Anthropic API") from exc

        if resp.stop_reason == "refusal":
            raise LLMUnavailable("Model declined the request")
        if resp.stop_reason == "max_tokens":
            raise LLMUnavailable("Model output truncated (max_tokens)")
        text = next((b.text for b in resp.content if b.type == "text"), None)
        if not text:
            raise LLMUnavailable("Empty model response")
        return json.loads(text)
