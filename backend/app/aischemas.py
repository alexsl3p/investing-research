"""Pydantic schemas for all structured AI outputs. Every LLM response is
validated against these; parse errors trigger a bounded retry."""
from typing import Literal

from pydantic import BaseModel, Field, field_validator

ClaimTypeLit = Literal[
    "fact", "claim", "hypothesis", "forecast", "opinion", "problem", "solution",
    "technology", "company", "product", "market", "person", "event", "trend",
    "risk", "opportunity", "metric", "startup_signal", "open_question"]

StanceLit = Literal["author_claim", "established_fact", "model_interpretation",
                    "model_assumption", "model_forecast"]


class ExtractedClaim(BaseModel):
    type: ClaimTypeLit
    text: str
    normalized_text: str = ""
    topic: str = ""            # short canonical noun phrase, lowercase
    entities: list[str] = Field(default_factory=list)
    stance: StanceLit = "author_claim"
    confidence: float = 0.5
    business_relevance: str | None = None
    segment_idx: int | None = None

    @field_validator("confidence")
    @classmethod
    def _clamp(cls, v: float) -> float:
        return min(1.0, max(0.0, v))


class ExtractionResult(BaseModel):
    claims: list[ExtractedClaim] = Field(default_factory=list)


class SummaryResult(BaseModel):
    summary: str
    analysis: str = ""
    segment_titles: list[str] = Field(default_factory=list)


class IdeaSpec(BaseModel):
    """Concrete startup idea (spec §10.1, condensed but complete)."""
    name: str
    one_liner: str
    target_customer: str
    problem: str
    current_solution: str = ""
    why_current_bad: str = ""
    proposed_solution: str
    main_scenario: str = ""
    why_now: str = ""
    market: str = ""
    competitors: list[str] = Field(default_factory=list)
    moat: str = ""
    revenue_model: str = ""
    first_customers: str = ""
    mvp: str = ""
    integrations: list[str] = Field(default_factory=list)
    tech_complexity: str = ""
    legal_risks: str = ""
    launch_cost_usd: str = ""
    time_to_prototype: str = ""
    time_to_revenue: str = ""
    failure_probability: str = ""
    stop_criteria: str = ""
    next_actions: list[str] = Field(default_factory=list)
    source_signals: list[str] = Field(default_factory=list)
    project_type: str = "micro-saas"


class IdeasResult(BaseModel):
    ideas: list[IdeaSpec] = Field(default_factory=list)


class CritiqueResult(BaseModel):
    verdict: Literal["kill", "weaken", "survive"] = "weaken"
    problems: list[str] = Field(default_factory=list)
    what_must_be_true: list[str] = Field(default_factory=list)
    notes: str = ""


# scoring criteria: key -> (weight, ru label); weights sum to 100 (spec §11)
CRITERIA: dict[str, tuple[int, str]] = {
    "problem_strength": (15, "Сила и достоверность проблемы"),
    "urgency": (8, "Срочность проблемы"),
    "willingness_to_pay": (10, "Платёжеспособность клиента"),
    "market_growth": (8, "Рост рынка"),
    "why_now": (8, "Почему именно сейчас"),
    "competition": (7, "Конкуренция"),
    "defensibility": (7, "Защитимость решения"),
    "access_to_customers": (8, "Доступ к первым клиентам"),
    "mvp_speed": (8, "Скорость создания MVP"),
    "launch_cost": (5, "Стоимость запуска"),
    "founder_fit": (8, "Соответствие навыкам пользователя"),
    "revenue_probability": (8, "Вероятность первой выручки"),
}

PENALTY_CODES: dict[str, str] = {
    "legal_uncertainty": "Высокая юридическая неопределённость",
    "single_api_dependency": "Зависимость от одного внешнего API",
    "no_data_access": "Отсутствие доступа к данным",
    "long_sales_cycle": "Слишком длинный цикл продаж",
    "capital_intensive": "Необходимость большого капитала",
    "unverified_forecast": "Идея построена на одном непроверенном прогнозе",
    "strong_incumbents": "Сильный incumbency",
    "low_switching_readiness": "Низкая готовность клиента менять процесс",
}


class PenaltyItem(BaseModel):
    code: str
    points: float = Field(ge=0, le=15)
    reason: str = ""


class SubScores(BaseModel):
    """Per-criterion 0..10 subscores; the weighted 0..100 total is computed in
    scoring.py (deterministic, unit-tested) — the LLM never invents the total."""
    scores: dict[str, float]
    rationales: dict[str, str] = Field(default_factory=dict)
    penalties: list[PenaltyItem] = Field(default_factory=list)
    evidence_quality: float = 0.5   # 0..1, drives the uncertainty range

    @field_validator("scores")
    @classmethod
    def _check(cls, v: dict[str, float]) -> dict[str, float]:
        out = {}
        for key in CRITERIA:
            out[key] = min(10.0, max(0.0, float(v.get(key, 5.0))))
        return out


class ChatAnswer(BaseModel):
    answer: str
    used_refs: list[int] = Field(default_factory=list)  # indexes into passed passages
