"""Strict Pydantic schemas for the HTTP API (spec §22)."""
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class AddItemRequest(BaseModel):
    input: str = Field(min_length=1, max_length=800_000,
                       description="URL (YouTube/статья) или сырой текст")
    kind: str | None = Field(default=None,
                             description="Переопределение автоопределения: video|article|note")
    title: str | None = None
    context: str | None = Field(default=None, description="Что это и откуда (для заметок)")
    process_embedded_links: bool = False


class DetectionOut(BaseModel):
    kind: str
    url: str | None = None
    video_id: str | None = None
    embedded_urls: list[str] = []
    reason: str = ""


class ItemOut(BaseModel):
    id: str
    kind: str
    url: str | None
    canonical_url: str | None
    title: str | None
    author: str | None
    source_name: str | None
    published_at: datetime | None
    added_at: datetime
    language: str | None
    status: str
    error: str | None
    trust_level: float
    summary: str | None
    analysis: str | None

    model_config = ConfigDict(from_attributes=True)


class AddItemResponse(BaseModel):
    item: ItemOut
    detection: DetectionOut
    duplicate: bool = False
    job_id: str | None = None
    suggestions: list[str] = []   # embedded links worth adding separately


class SegmentOut(BaseModel):
    id: str
    idx: int
    title: str | None
    text: str
    start_sec: float | None
    end_sec: float | None
    anchor: str | None
    locator: str | None = None

    model_config = ConfigDict(from_attributes=True)


class ClaimOut(BaseModel):
    id: str
    type: str
    text: str
    normalized_text: str | None
    topic: str | None
    entities: list
    stance: str
    confidence: float
    verification_status: str
    business_relevance: str | None
    segment_id: str | None

    model_config = ConfigDict(from_attributes=True)


class ItemDetailOut(ItemOut):
    transcript_text: str | None = None
    transcript_kind: str | None = None
    segments: list[SegmentOut] = []
    claims: list[ClaimOut] = []
    cost_usd: float = 0.0


class SearchHitOut(BaseModel):
    kind: str
    obj_id: str
    item_id: str
    item_title: str
    item_kind: str
    text: str
    locator: str | None
    published_at: str | None
    score: float


class ChatRequest(BaseModel):
    question: str = Field(min_length=1, max_length=4000)
    conversation_id: str | None = None


class CitationOut(BaseModel):
    item_id: str
    title: str
    kind: str
    locator: str | None = None
    quote: str = ""


class ChatResponse(BaseModel):
    conversation_id: str
    answer: str
    citations: list[CitationOut] = []


class SignalOut(BaseModel):
    id: str
    topic_slug: str
    title: str
    description: str | None
    type: str
    first_seen: datetime
    last_seen: datetime
    source_count: int
    evidence_count: int
    confidence: float
    status: str

    model_config = ConfigDict(from_attributes=True)


class ScoreOut(BaseModel):
    total: float
    low: float
    high: float
    breakdown: dict
    penalties: list
    confidence: float
    explanation: str | None
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class IdeaOut(BaseModel):
    id: str
    name: str
    one_liner: str
    data: dict
    critique: dict | None
    status: str
    decision: str | None
    created_at: datetime
    score: ScoreOut | None = None
    score_history: list[ScoreOut] = []


class JobOut(BaseModel):
    id: str
    kind: str
    content_item_id: str | None
    status: str
    stage: str | None
    attempts: int
    error: str | None
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class ReportOut(BaseModel):
    id: str
    kind: str
    content_md: str
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class CostsOut(BaseModel):
    today_usd: float
    month_usd: float
    by_stage: dict[str, float]
    by_item: list[dict]
    monthly_limit_usd: float
    provider: str
    embedding_provider: str


class SettingsOut(BaseModel):
    mode: str
    interests: dict
    skills: dict
    budget_usd: float | None
    region: str | None
    monthly_cost_limit_usd: float
    ai_provider: str
    embedding_provider: str
    mock_mode: bool


class SettingsUpdate(BaseModel):
    mode: str | None = Field(default=None, pattern="^(economy|balanced|deep)$")
    interests: dict | None = None
    skills: dict | None = None
    budget_usd: float | None = None
    region: str | None = None
    monthly_cost_limit_usd: float | None = None
