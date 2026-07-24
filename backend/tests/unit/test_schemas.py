"""AI output schema validation and lenient JSON parsing (spec §23)."""
import pytest
from pydantic import ValidationError

from app.aischemas import ExtractionResult, SubScores
from app.providers.structured import parse_json_lenient


def test_parse_plain_json():
    assert parse_json_lenient('{"a": 1}') == {"a": 1}


def test_parse_fenced_json():
    assert parse_json_lenient('```json\n{"a": 1}\n```') == {"a": 1}


def test_parse_json_with_prose():
    assert parse_json_lenient('Вот результат:\n{"a": {"b": 2}} готово') == {"a": {"b": 2}}


def test_extraction_rejects_unknown_type():
    with pytest.raises(ValidationError):
        ExtractionResult.model_validate(
            {"claims": [{"type": "nonsense", "text": "x", "normalized_text": "x"}]})


def test_extraction_clamps_confidence():
    r = ExtractionResult.model_validate(
        {"claims": [{"type": "fact", "text": "x", "confidence": 5.0}]})
    assert r.claims[0].confidence == 1.0


def test_subscores_fill_missing_and_clamp():
    s = SubScores.model_validate({"scores": {"problem_strength": 25}})
    assert s.scores["problem_strength"] == 10.0   # clamped
    assert s.scores["urgency"] == 5.0             # defaulted


def test_cost_calculation():
    from app.providers.base import cost_usd
    assert cost_usd("gpt-4o-mini", 1_000_000, 0) == 0.15
    assert cost_usd("gpt-4o-mini", 0, 1_000_000) == 0.60
    assert cost_usd("mock", 10_000, 10_000) == 0.0


def test_model_tiers_by_mode():
    from app.providers.base import MODEL_TIERS, STAGE_TIER
    assert STAGE_TIER["economy"]["ideas"] == "cheap"
    assert STAGE_TIER["balanced"]["ideas"] == "smart"
    assert STAGE_TIER["deep"]["summarize"] == "smart"
    for provider in ("openai", "anthropic", "mock"):
        assert {"cheap", "smart"} <= set(MODEL_TIERS[provider].keys())
