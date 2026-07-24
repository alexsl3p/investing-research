"""Provider abstraction: the system is not tied to a single AI vendor.

`get_llm()` / `get_embedder()` pick a concrete provider from settings:
auto -> openai if key set, else anthropic, else mock (tests / offline demo).
"""
from dataclasses import dataclass, field

from app.config import settings

# USD per 1M tokens (kept in sync with COST_MODEL.md)
PRICES = {
    "gpt-4o-mini": (0.15, 0.60),
    "gpt-4o": (2.50, 10.00),
    "claude-haiku-4-5-20251001": (1.00, 5.00),
    "claude-sonnet-5": (3.00, 15.00),
    "text-embedding-3-small": (0.02, 0.0),
    "mock": (0.0, 0.0),
    "mock-embed": (0.0, 0.0),
}

# stage tier -> model per provider and mode (economy | balanced | deep)
MODEL_TIERS = {
    "openai": {"cheap": "gpt-4o-mini", "smart": "gpt-4o"},
    "anthropic": {"cheap": "claude-haiku-4-5-20251001", "smart": "claude-sonnet-5"},
    "mock": {"cheap": "mock", "smart": "mock"},
}
# which tier each pipeline stage uses, per mode (cost control, spec §18)
STAGE_TIER = {
    "economy": {"summarize": "cheap", "extract": "cheap", "chat": "cheap",
                "ideas": "cheap", "critique": "cheap", "score": "cheap", "report": "cheap"},
    "balanced": {"summarize": "cheap", "extract": "cheap", "chat": "smart",
                 "ideas": "smart", "critique": "smart", "score": "smart", "report": "cheap"},
    "deep": {"summarize": "smart", "extract": "smart", "chat": "smart",
             "ideas": "smart", "critique": "smart", "score": "smart", "report": "smart"},
}


def cost_usd(model: str, input_tokens: int, output_tokens: int) -> float:
    pin, pout = PRICES.get(model, (0.0, 0.0))
    return round((input_tokens * pin + output_tokens * pout) / 1_000_000, 6)


@dataclass
class LLMResult:
    text: str
    provider: str
    model: str
    input_tokens: int = 0
    output_tokens: int = 0
    duration_ms: int = 0

    @property
    def cost_usd(self) -> float:
        return cost_usd(self.model, self.input_tokens, self.output_tokens)


@dataclass
class EmbedResult:
    vectors: list = field(default_factory=list)
    provider: str = ""
    model: str = ""
    input_tokens: int = 0
    duration_ms: int = 0

    @property
    def cost_usd(self) -> float:
        return cost_usd(self.model, self.input_tokens, 0)


class BaseLLM:
    name: str = "base"

    def model_for(self, stage: str, mode: str | None = None) -> str:
        mode = mode or settings.mode
        tier = STAGE_TIER.get(mode, STAGE_TIER["balanced"]).get(stage, "cheap")
        return MODEL_TIERS[self.name][tier]

    def complete(self, *, system: str, prompt: str, model: str,
                 max_tokens: int = 2048, json_mode: bool = False) -> LLMResult:
        raise NotImplementedError


class BaseEmbedder:
    name: str = "base"
    model: str = "base"

    def embed(self, texts: list[str]) -> EmbedResult:
        raise NotImplementedError


def resolve_llm_name() -> str:
    if settings.ai_provider != "auto":
        return settings.ai_provider
    if settings.openai_api_key:
        return "openai"
    if settings.anthropic_api_key:
        return "anthropic"
    return "mock"


def resolve_embedder_name() -> str:
    if settings.embedding_provider != "auto":
        return settings.embedding_provider
    if settings.openai_api_key:
        return "openai"
    return "mock"


def get_llm() -> BaseLLM:
    name = resolve_llm_name()
    if name == "openai":
        from app.providers.openai import OpenAILLM
        return OpenAILLM()
    if name == "anthropic":
        from app.providers.anthropic import AnthropicLLM
        return AnthropicLLM()
    from app.providers.mock import MockLLM
    return MockLLM()


def get_embedder() -> BaseEmbedder:
    name = resolve_embedder_name()
    if name == "openai":
        from app.providers.openai import OpenAIEmbedder
        return OpenAIEmbedder()
    from app.providers.mock import MockEmbedder
    return MockEmbedder()
