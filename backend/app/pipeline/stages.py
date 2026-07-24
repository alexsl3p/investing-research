"""Content-item processing pipeline: acquire_text -> segment -> summarize ->
extract -> embed -> signals (spec §16). Idempotent: rerunning an item clears
its derived data first; every stage records progress on the job row."""
import logging

from sqlalchemy import delete
from sqlalchemy.orm import Session

from app import ai
from app.ingest.article import FetchError, ingest_article
from app.ingest.note import normalize_text
from app.ingest.youtube import ingest_video
from app.models import (Claim, ClaimType, ContentItem, ItemStatus, ModelRun,
                        ProcessingJob, Segment, Stance, Transcript,
                        Verification, WebSnapshot, utcnow)
from app.pipeline.segment import segment_captions, segment_text
from app.pipeline.signals import update_signals_for_item
from app.providers.base import get_embedder
from app.utils import detect_language

log = logging.getLogger("pipeline")

STAGES = ["acquire_text", "segment", "summarize", "extract", "embed", "signals"]


def _clear_derived(db: Session, item: ContentItem) -> None:
    db.execute(delete(Claim).where(Claim.content_item_id == item.id))
    db.execute(delete(Segment).where(Segment.content_item_id == item.id))
    db.execute(delete(Transcript).where(Transcript.content_item_id == item.id))
    item.summary = None
    item.analysis = None
    db.commit()
    db.refresh(item)


def _mark_stage(db: Session, job: ProcessingJob | None, stage: str) -> None:
    if job is not None:
        job.stage = stage
        job.updated_at = utcnow()
        db.commit()


def stage_acquire_text(db: Session, item: ContentItem) -> Transcript:
    """The only source-type-specific stage; everything after is common."""
    if item.kind == "video":
        data = ingest_video(item.meta.get("video_id"), item.url or "")
        item.title = item.title or data.title
        item.source_name = data.channel
        item.published_at = item.published_at or data.published_at
        item.language = data.language or detect_language(data.text)
        item.meta = {**item.meta, "duration_sec": data.duration_sec,
                     "captions": data.segments, "transcript_kind": data.transcript_kind}
        tr = Transcript(content_item_id=item.id, kind=data.transcript_kind,
                        language=item.language, raw_text=data.text,
                        cleaned_text=data.text)
    elif item.kind == "article":
        data = ingest_article(item.url)
        item.title = item.title or data.title
        item.author = data.author
        item.source_name = data.site_name
        item.canonical_url = data.canonical_url
        item.published_at = item.published_at or data.published_at
        item.language = data.language
        db.add(WebSnapshot(content_item_id=item.id, html=data.html[:2_000_000],
                           markdown=data.markdown))
        item.meta = {**item.meta, "links": data.links[:30]}
        tr = Transcript(content_item_id=item.id, kind="extracted",
                        language=item.language, raw_text=data.markdown,
                        cleaned_text=data.text)
    elif item.kind in ("note", "pdf"):
        raw = item.meta.get("raw_text", "")
        if not raw:
            raise FetchError("Пустой текст заметки.")
        cleaned = normalize_text(raw)
        item.language = detect_language(cleaned)
        tr = Transcript(content_item_id=item.id, kind="raw_text",
                        language=item.language, raw_text=raw, cleaned_text=cleaned)
    else:
        raise FetchError(f"Неизвестный тип материала: {item.kind}")
    db.add(tr)
    db.commit()
    db.refresh(tr)
    return tr


def stage_segment(db: Session, item: ContentItem, transcript: Transcript) -> list[Segment]:
    if item.kind == "video" and item.meta.get("captions"):
        blocks = segment_captions(item.meta["captions"])
    else:
        blocks = segment_text(transcript.cleaned_text or transcript.raw_text)
    segments = [Segment(content_item_id=item.id, idx=b.idx, text=b.text,
                        start_sec=b.start_sec, end_sec=b.end_sec, anchor=b.anchor)
                for b in blocks]
    db.add_all(segments)
    db.commit()
    return segments


def stage_summarize(db: Session, item: ContentItem, transcript: Transcript,
                    segments: list[Segment]) -> None:
    result = ai.summarize(db, item_id=item.id, user_id=item.user_id, kind=item.kind,
                          language=item.language or "unknown",
                          text=transcript.cleaned_text or transcript.raw_text,
                          segment_texts=[s.text for s in segments])
    item.summary = result.summary
    item.analysis = result.analysis
    for seg, title in zip(segments, result.segment_titles):
        seg.title = title
    db.commit()


def stage_extract(db: Session, item: ContentItem, segments: list[Segment]) -> list[Claim]:
    result = ai.extract(db, item_id=item.id, user_id=item.user_id,
                        segment_texts=[s.text for s in segments])
    claims = []
    for ec in result.claims:
        seg = segments[ec.segment_idx] if (ec.segment_idx is not None
                                           and 0 <= ec.segment_idx < len(segments)) else None
        verification = Verification.UNVERIFIED
        if ec.type == ClaimType.FORECAST:
            verification = Verification.PREDICTION
        elif ec.type == ClaimType.OPINION:
            verification = Verification.OPINION
        stance = ec.stance
        # honesty guard: model-produced interpretations can never be "facts"
        if stance in (Stance.MODEL_INTERPRETATION, Stance.MODEL_ASSUMPTION,
                      Stance.MODEL_FORECAST) and ec.type == ClaimType.FACT:
            stance = Stance.MODEL_INTERPRETATION
        claims.append(Claim(
            content_item_id=item.id, segment_id=seg.id if seg else None,
            type=ec.type, text=ec.text, normalized_text=ec.normalized_text or None,
            topic=(ec.topic or None), entities=ec.entities, stance=stance,
            confidence=ec.confidence, verification_status=verification,
            business_relevance=ec.business_relevance))
    db.add_all(claims)
    db.commit()
    return claims


def stage_embed(db: Session, item: ContentItem, segments: list[Segment],
                claims: list[Claim]) -> None:
    embedder = get_embedder()
    texts = [s.text[:4000] for s in segments] + [c.text[:1000] for c in claims]
    if not texts:
        return
    result = embedder.embed(texts)
    for obj, vec in zip(list(segments) + list(claims), result.vectors):
        obj.embedding = vec
    db.add(ModelRun(content_item_id=item.id, user_id=item.user_id,
                    provider=result.provider, model=result.model, stage="embed",
                    input_tokens=result.input_tokens, cost_usd=result.cost_usd,
                    duration_ms=result.duration_ms))
    db.commit()


def process_item(db: Session, item_id: str, job: ProcessingJob | None = None) -> ContentItem:
    """Run the full pipeline for one content item. Safe to re-run."""
    item = db.get(ContentItem, item_id)
    if item is None:
        raise ValueError(f"content item {item_id} not found")
    item.status = ItemStatus.PROCESSING
    item.error = None
    db.commit()
    try:
        _clear_derived(db, item)
        transcript = stage_acquire_text(db, item)
        _mark_stage(db, job, "acquire_text")
        segments = stage_segment(db, item, transcript)
        _mark_stage(db, job, "segment")
        stage_summarize(db, item, transcript, segments)
        _mark_stage(db, job, "summarize")
        claims = stage_extract(db, item, segments)
        _mark_stage(db, job, "extract")
        stage_embed(db, item, segments, claims)
        _mark_stage(db, job, "embed")
        update_signals_for_item(db, item)
        _mark_stage(db, job, "signals")
        item.status = ItemStatus.READY
        db.commit()
    except FetchError as e:
        db.rollback()
        item.status = ItemStatus.ERROR
        item.error = str(e)
        db.commit()
        raise
    except Exception as e:
        db.rollback()
        item.status = ItemStatus.ERROR
        item.error = f"Внутренняя ошибка обработки: {e.__class__.__name__}: {e}"
        db.commit()
        raise
    return item
