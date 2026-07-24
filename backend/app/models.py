"""SQLAlchemy models — MVP subset of the full schema (see ARCHITECTURE.md §Schema)."""
import uuid
from datetime import datetime, timezone

from sqlalchemy import (JSON, Boolean, DateTime, Float, ForeignKey, Index,
                        Integer, String, Text)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base, Embedding


def _id() -> str:
    return uuid.uuid4().hex


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


# ---------------------------------------------------------------- content kinds
class Kind:
    VIDEO = "video"
    ARTICLE = "article"
    NOTE = "note"
    PDF = "pdf"


class ItemStatus:
    PENDING = "pending"
    PROCESSING = "processing"
    READY = "ready"
    ERROR = "error"


class ClaimType:
    """Extraction object types (spec §6.1, condensed to one enum)."""
    FACT = "fact"
    CLAIM = "claim"
    HYPOTHESIS = "hypothesis"
    FORECAST = "forecast"
    OPINION = "opinion"
    PROBLEM = "problem"
    SOLUTION = "solution"
    TECHNOLOGY = "technology"
    COMPANY = "company"
    PRODUCT = "product"
    MARKET = "market"
    PERSON = "person"
    EVENT = "event"
    TREND = "trend"
    RISK = "risk"
    OPPORTUNITY = "opportunity"
    METRIC = "metric"
    STARTUP_SIGNAL = "startup_signal"
    OPEN_QUESTION = "open_question"

    ALL = {FACT, CLAIM, HYPOTHESIS, FORECAST, OPINION, PROBLEM, SOLUTION,
           TECHNOLOGY, COMPANY, PRODUCT, MARKET, PERSON, EVENT, TREND, RISK,
           OPPORTUNITY, METRIC, STARTUP_SIGNAL, OPEN_QUESTION}


class Stance:
    """Who asserts the statement (spec §6.3): never present model guesses as facts."""
    AUTHOR_CLAIM = "author_claim"
    ESTABLISHED_FACT = "established_fact"
    MODEL_INTERPRETATION = "model_interpretation"
    MODEL_ASSUMPTION = "model_assumption"
    MODEL_FORECAST = "model_forecast"


class Verification:
    UNVERIFIED = "unverified"
    PARTIALLY_VERIFIED = "partially_verified"
    VERIFIED = "verified"
    DISPUTED = "disputed"
    OUTDATED = "outdated"
    PREDICTION = "prediction"
    OPINION = "opinion"


class JobStatus:
    QUEUED = "queued"
    RUNNING = "running"
    DONE = "done"
    ERROR = "error"


# --------------------------------------------------------------------- tables
class User(Base):
    __tablename__ = "users"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_id)
    email: Mapped[str] = mapped_column(String(255), unique=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class UserPreferences(Base):
    __tablename__ = "user_preferences"
    user_id: Mapped[str] = mapped_column(String(32), ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    mode: Mapped[str] = mapped_column(String(16), default="balanced")  # economy|balanced|deep
    interests: Mapped[dict] = mapped_column(JSON, default=dict)         # topics, markets
    skills: Mapped[dict] = mapped_column(JSON, default=dict)
    budget_usd: Mapped[float | None] = mapped_column(Float, nullable=True)
    region: Mapped[str | None] = mapped_column(String(64), nullable=True)
    monthly_cost_limit_usd: Mapped[float] = mapped_column(Float, default=50.0)


class ContentItem(Base):
    """Central entity: any ingested material (video / article / note / pdf)."""
    __tablename__ = "content_items"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_id)
    user_id: Mapped[str] = mapped_column(String(32), ForeignKey("users.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(16), index=True)  # Kind.*
    url: Mapped[str | None] = mapped_column(Text, nullable=True)
    canonical_url: Mapped[str | None] = mapped_column(Text, nullable=True, index=True)
    title: Mapped[str | None] = mapped_column(Text, nullable=True)
    author: Mapped[str | None] = mapped_column(Text, nullable=True)
    source_name: Mapped[str | None] = mapped_column(Text, nullable=True)   # channel / publication
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    added_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
    language: Mapped[str | None] = mapped_column(String(8), nullable=True)
    status: Mapped[str] = mapped_column(String(16), default=ItemStatus.PENDING, index=True)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    trust_level: Mapped[float] = mapped_column(Float, default=0.5)  # user notes default lower
    summary: Mapped[str | None] = mapped_column(Text, nullable=True)          # short conspect
    analysis: Mapped[str | None] = mapped_column(Text, nullable=True)         # extended analysis
    meta: Mapped[dict] = mapped_column(JSON, default=dict)

    transcripts = relationship("Transcript", back_populates="item", cascade="all, delete-orphan")
    segments = relationship("Segment", back_populates="item", cascade="all, delete-orphan",
                            order_by="Segment.idx")
    claims = relationship("Claim", back_populates="item", cascade="all, delete-orphan")


class WebSnapshot(Base):
    """Raw HTML + cleaned markdown snapshot of a fetched web page."""
    __tablename__ = "web_snapshots"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_id)
    content_item_id: Mapped[str] = mapped_column(String(32), ForeignKey("content_items.id", ondelete="CASCADE"), index=True)
    html: Mapped[str | None] = mapped_column(Text, nullable=True)
    markdown: Mapped[str | None] = mapped_column(Text, nullable=True)
    fetched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Transcript(Base):
    """Full text of a material: captions/whisper for video, extracted text for
    articles, normalized text for notes. Raw and cleaned are kept separately."""
    __tablename__ = "transcripts"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_id)
    content_item_id: Mapped[str] = mapped_column(String(32), ForeignKey("content_items.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(24))  # captions|auto_captions|whisper|extracted|raw_text
    language: Mapped[str | None] = mapped_column(String(8), nullable=True)
    raw_text: Mapped[str] = mapped_column(Text)
    cleaned_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    item = relationship("ContentItem", back_populates="transcripts")


class Segment(Base):
    """Semantic block. Position: start/end seconds for AV, anchor for text."""
    __tablename__ = "segments"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_id)
    content_item_id: Mapped[str] = mapped_column(String(32), ForeignKey("content_items.id", ondelete="CASCADE"), index=True)
    idx: Mapped[int] = mapped_column(Integer)
    title: Mapped[str | None] = mapped_column(Text, nullable=True)
    text: Mapped[str] = mapped_column(Text)
    summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    start_sec: Mapped[float | None] = mapped_column(Float, nullable=True)
    end_sec: Mapped[float | None] = mapped_column(Float, nullable=True)
    anchor: Mapped[str | None] = mapped_column(String(64), nullable=True)  # e.g. "p12" / char offset
    embedding: Mapped[list | None] = mapped_column(Embedding, nullable=True)

    item = relationship("ContentItem", back_populates="segments")

    __table_args__ = (Index("ix_segments_item_idx", "content_item_id", "idx"),)


class Claim(Base):
    """Extracted knowledge object (fact / problem / forecast / signal / ...)."""
    __tablename__ = "claims"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_id)
    content_item_id: Mapped[str] = mapped_column(String(32), ForeignKey("content_items.id", ondelete="CASCADE"), index=True)
    segment_id: Mapped[str | None] = mapped_column(String(32), ForeignKey("segments.id", ondelete="SET NULL"), nullable=True)
    type: Mapped[str] = mapped_column(String(24), index=True)         # ClaimType.*
    text: Mapped[str] = mapped_column(Text)
    normalized_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    topic: Mapped[str | None] = mapped_column(String(255), nullable=True, index=True)
    entities: Mapped[list] = mapped_column(JSON, default=list)
    stance: Mapped[str] = mapped_column(String(24), default=Stance.AUTHOR_CLAIM)
    confidence: Mapped[float] = mapped_column(Float, default=0.5)
    verification_status: Mapped[str] = mapped_column(String(24), default=Verification.UNVERIFIED)
    business_relevance: Mapped[str | None] = mapped_column(Text, nullable=True)
    embedding: Mapped[list | None] = mapped_column(Embedding, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    item = relationship("ContentItem", back_populates="claims")


class Signal(Base):
    """Aggregated market/technology signal built from claims across sources."""
    __tablename__ = "signals"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_id)
    user_id: Mapped[str] = mapped_column(String(32), ForeignKey("users.id", ondelete="CASCADE"), index=True)
    topic_slug: Mapped[str] = mapped_column(String(255), index=True)
    title: Mapped[str] = mapped_column(Text)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    type: Mapped[str] = mapped_column(String(32), default="recurring_problem")
    first_seen: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    last_seen: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    source_count: Mapped[int] = mapped_column(Integer, default=1)
    evidence_count: Mapped[int] = mapped_column(Integer, default=1)
    confidence: Mapped[float] = mapped_column(Float, default=0.3)
    related_markets: Mapped[list] = mapped_column(JSON, default=list)
    status: Mapped[str] = mapped_column(String(16), default="active")

    evidence = relationship("SignalEvidence", back_populates="signal", cascade="all, delete-orphan")


class SignalEvidence(Base):
    __tablename__ = "signal_evidence"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_id)
    signal_id: Mapped[str] = mapped_column(String(32), ForeignKey("signals.id", ondelete="CASCADE"), index=True)
    claim_id: Mapped[str] = mapped_column(String(32), ForeignKey("claims.id", ondelete="CASCADE"), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    signal = relationship("Signal", back_populates="evidence")
    claim = relationship("Claim")


class StartupIdea(Base):
    """Generated startup idea; the full spec-§10.1 structure lives in `data`."""
    __tablename__ = "startup_ideas"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_id)
    user_id: Mapped[str] = mapped_column(String(32), ForeignKey("users.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(Text)
    one_liner: Mapped[str] = mapped_column(Text)
    data: Mapped[dict] = mapped_column(JSON, default=dict)
    critique: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    status: Mapped[str] = mapped_column(String(16), default="candidate")  # candidate|build|test|watch|rejected
    decision: Mapped[str | None] = mapped_column(String(16), nullable=True)  # build|test|watch|reject
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)

    scores = relationship("StartupScore", back_populates="idea", cascade="all, delete-orphan",
                          order_by="StartupScore.created_at.desc()")


class StartupScore(Base):
    """One scoring run; history is the set of rows over time."""
    __tablename__ = "startup_scores"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_id)
    idea_id: Mapped[str] = mapped_column(String(32), ForeignKey("startup_ideas.id", ondelete="CASCADE"), index=True)
    total: Mapped[float] = mapped_column(Float)
    low: Mapped[float] = mapped_column(Float)    # uncertainty range
    high: Mapped[float] = mapped_column(Float)
    breakdown: Mapped[dict] = mapped_column(JSON, default=dict)   # criterion -> {sub, weighted, rationale}
    penalties: Mapped[list] = mapped_column(JSON, default=list)   # [{code, points, reason}]
    confidence: Mapped[float] = mapped_column(Float, default=0.5)
    explanation: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    idea = relationship("StartupIdea", back_populates="scores")


class Conversation(Base):
    __tablename__ = "conversations"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_id)
    user_id: Mapped[str] = mapped_column(String(32), ForeignKey("users.id", ondelete="CASCADE"), index=True)
    title: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    messages = relationship("Message", back_populates="conversation", cascade="all, delete-orphan",
                            order_by="Message.created_at")


class Message(Base):
    __tablename__ = "messages"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_id)
    conversation_id: Mapped[str] = mapped_column(String(32), ForeignKey("conversations.id", ondelete="CASCADE"), index=True)
    role: Mapped[str] = mapped_column(String(16))  # user|assistant
    content: Mapped[str] = mapped_column(Text)
    citations: Mapped[list] = mapped_column(JSON, default=list)  # [{item_id, title, locator, quote}]
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    conversation = relationship("Conversation", back_populates="messages")


class ProcessingJob(Base):
    __tablename__ = "processing_jobs"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_id)
    kind: Mapped[str] = mapped_column(String(32), index=True)  # process_item|generate_ideas|generate_report
    content_item_id: Mapped[str | None] = mapped_column(String(32), ForeignKey("content_items.id", ondelete="CASCADE"),
                                                        nullable=True, index=True)
    user_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    status: Mapped[str] = mapped_column(String(16), default=JobStatus.QUEUED, index=True)
    stage: Mapped[str | None] = mapped_column(String(32), nullable=True)  # last completed stage
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    payload: Mapped[dict] = mapped_column(JSON, default=dict)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class ModelRun(Base):
    """Every AI call: provider, model, tokens, cost — observability + cost control."""
    __tablename__ = "model_runs"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_id)
    content_item_id: Mapped[str | None] = mapped_column(String(32), nullable=True, index=True)
    user_id: Mapped[str | None] = mapped_column(String(32), nullable=True, index=True)
    provider: Mapped[str] = mapped_column(String(32))
    model: Mapped[str] = mapped_column(String(64))
    stage: Mapped[str] = mapped_column(String(32))
    prompt_name: Mapped[str | None] = mapped_column(String(64), nullable=True)
    prompt_version: Mapped[str | None] = mapped_column(String(16), nullable=True)
    input_tokens: Mapped[int] = mapped_column(Integer, default=0)
    output_tokens: Mapped[int] = mapped_column(Integer, default=0)
    cost_usd: Mapped[float] = mapped_column(Float, default=0.0)
    duration_ms: Mapped[int] = mapped_column(Integer, default=0)
    ok: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)


class Report(Base):
    __tablename__ = "reports"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_id)
    user_id: Mapped[str] = mapped_column(String(32), ForeignKey("users.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(16), default="on_demand")  # daily|weekly|on_demand
    content_md: Mapped[str] = mapped_column(Text)
    data: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
