"""Anthropic provider (Messages API) via plain HTTPS."""
import time

import httpx

from app.config import settings
from app.providers.base import BaseLLM, LLMResult


class AnthropicLLM(BaseLLM):
    name = "anthropic"

    def complete(self, *, system: str, prompt: str, model: str,
                 max_tokens: int = 2048, json_mode: bool = False) -> LLMResult:
        if json_mode:
            system = system + "\nОтвечай строго одним валидным JSON-объектом без пояснений и без markdown."
        t0 = time.monotonic()
        with httpx.Client(
            base_url=settings.anthropic_base_url,
            headers={"x-api-key": settings.anthropic_api_key,
                     "anthropic-version": "2023-06-01"},
            timeout=httpx.Timeout(120.0, connect=15.0),
        ) as c:
            r = c.post("/v1/messages", json={
                "model": model, "max_tokens": max_tokens, "system": system,
                "messages": [{"role": "user", "content": prompt}],
            })
            r.raise_for_status()
            data = r.json()
        text = "".join(b.get("text", "") for b in data.get("content", []))
        usage = data.get("usage", {})
        return LLMResult(
            text=text, provider=self.name, model=model,
            input_tokens=usage.get("input_tokens", 0),
            output_tokens=usage.get("output_tokens", 0),
            duration_ms=int((time.monotonic() - t0) * 1000),
        )
