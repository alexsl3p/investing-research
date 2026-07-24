"""OpenAI provider (chat completions + embeddings + whisper) via plain HTTPS."""
import time

import httpx

from app.config import settings
from app.providers.base import BaseEmbedder, BaseLLM, EmbedResult, LLMResult


def _client() -> httpx.Client:
    return httpx.Client(
        base_url=settings.openai_base_url,
        headers={"Authorization": f"Bearer {settings.openai_api_key}"},
        timeout=httpx.Timeout(120.0, connect=15.0),
    )


class OpenAILLM(BaseLLM):
    name = "openai"

    def complete(self, *, system: str, prompt: str, model: str,
                 max_tokens: int = 2048, json_mode: bool = False) -> LLMResult:
        body = {
            "model": model,
            "max_tokens": max_tokens,
            "messages": [{"role": "system", "content": system},
                         {"role": "user", "content": prompt}],
        }
        if json_mode:
            body["response_format"] = {"type": "json_object"}
        t0 = time.monotonic()
        with _client() as c:
            r = c.post("/chat/completions", json=body)
            r.raise_for_status()
            data = r.json()
        usage = data.get("usage", {})
        return LLMResult(
            text=data["choices"][0]["message"]["content"] or "",
            provider=self.name, model=model,
            input_tokens=usage.get("prompt_tokens", 0),
            output_tokens=usage.get("completion_tokens", 0),
            duration_ms=int((time.monotonic() - t0) * 1000),
        )


class OpenAIEmbedder(BaseEmbedder):
    name = "openai"
    model = "text-embedding-3-small"

    def embed(self, texts: list[str]) -> EmbedResult:
        t0 = time.monotonic()
        vectors: list[list[float]] = []
        tokens = 0
        with _client() as c:
            for i in range(0, len(texts), 100):  # batch
                batch = [t[:8000] for t in texts[i:i + 100]]
                r = c.post("/embeddings", json={"model": self.model, "input": batch,
                                                "dimensions": settings.embed_dim})
                r.raise_for_status()
                data = r.json()
                vectors.extend(d["embedding"] for d in data["data"])
                tokens += data.get("usage", {}).get("prompt_tokens", 0)
        return EmbedResult(vectors=vectors, provider=self.name, model=self.model,
                           input_tokens=tokens,
                           duration_ms=int((time.monotonic() - t0) * 1000))


def transcribe_audio(file_path: str, language: str | None = None) -> str:
    """Whisper transcription of an audio file (video fallback when no captions)."""
    with _client() as c, open(file_path, "rb") as f:
        data = {"model": "whisper-1", "response_format": "verbose_json"}
        if language:
            data["language"] = language
        r = c.post("/audio/transcriptions", data=data,
                   files={"file": (file_path.rsplit("/", 1)[-1], f)})
        r.raise_for_status()
        payload = r.json()
    # build "[mm:ss] text" lines from segments so timecodes survive
    lines = []
    for seg in payload.get("segments", []):
        start = int(seg.get("start", 0))
        lines.append(f"[{start // 60:02d}:{start % 60:02d}] {seg.get('text', '').strip()}")
    return "\n".join(lines) if lines else payload.get("text", "")
