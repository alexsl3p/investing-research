"""JSON API (spec §22). All inputs/outputs are validated by app/schemas.py."""
from dataclasses import asdict

from fastapi import APIRouter, Depends, HTTPException, Query, UploadFile
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app import chatmem
from app.auth import require_user
from app.config import settings
from app.db import get_db
from app.ingest.article import FetchError
from app.ingest.files import extract_file_text
from app.models import (ContentItem, ModelRun, ProcessingJob,
                        Report, Signal, StartupIdea, User, UserPreferences,
                        utcnow)
from app.providers.base import resolve_embedder_name, resolve_llm_name
from app.schemas import (AddItemRequest, AddItemResponse, ChatRequest,
                         ChatResponse, ClaimOut, CostsOut, DetectionOut,
                         IdeaOut, ItemDetailOut, ItemOut, JobOut, ReportOut,
                         ScoreOut, SearchHitOut, SegmentOut, SettingsOut,
                         SettingsUpdate, SignalOut)
from app.search import hybrid_search
from app.services import InputError, create_file_item, create_item
from app.utils import fmt_timecode

router = APIRouter(prefix="/api", dependencies=[Depends(require_user)])


# ------------------------------------------------------------------ items
@router.post("/items", response_model=AddItemResponse)
def add_item(req: AddItemRequest, db: Session = Depends(get_db),
             user: User = Depends(require_user)):
    try:
        item, det, dup, job = create_item(db, user, raw_input=req.input,
                                          kind_override=req.kind, title=req.title,
                                          context=req.context)
    except InputError as e:
        raise HTTPException(status_code=422, detail=str(e))
    suggestions = det.embedded_urls if not req.process_embedded_links else []
    if req.process_embedded_links:
        for url in det.embedded_urls[:5]:
            try:
                create_item(db, user, raw_input=url)
            except InputError:
                continue
    return AddItemResponse(item=ItemOut.model_validate(item),
                           detection=DetectionOut(**asdict(det)),
                           duplicate=dup, job_id=job.id if job else None,
                           suggestions=suggestions)


@router.post("/items/upload", response_model=AddItemResponse)
def upload_item(file: UploadFile, db: Session = Depends(get_db),
                user: User = Depends(require_user)):
    content = file.file.read(settings.max_upload_mb * 1024 * 1024 + 1)
    if len(content) > settings.max_upload_mb * 1024 * 1024:
        raise HTTPException(status_code=413,
                            detail=f"Файл больше {settings.max_upload_mb} МБ.")
    try:
        text, file_kind = extract_file_text(file.filename or "file", content)
        item, job = create_file_item(db, user, filename=file.filename or "файл",
                                     text=text, file_kind=file_kind)
    except (FetchError, InputError) as e:
        raise HTTPException(status_code=422, detail=str(e))
    return AddItemResponse(item=ItemOut.model_validate(item),
                           detection=DetectionOut(kind=item.kind, reason="file upload"),
                           job_id=job.id)


@router.get("/items", response_model=list[ItemOut])
def list_items(kind: str | None = None, status: str | None = None,
               limit: int = Query(50, le=200), offset: int = 0,
               db: Session = Depends(get_db), user: User = Depends(require_user)):
    q = select(ContentItem).where(ContentItem.user_id == user.id)
    if kind:
        q = q.where(ContentItem.kind == kind)
    if status:
        q = q.where(ContentItem.status == status)
    items = db.scalars(q.order_by(ContentItem.added_at.desc())
                       .limit(limit).offset(offset)).all()
    return [ItemOut.model_validate(i) for i in items]


def _get_item(db: Session, user: User, item_id: str) -> ContentItem:
    item = db.get(ContentItem, item_id)
    if item is None or item.user_id != user.id:
        raise HTTPException(status_code=404, detail="Материал не найден")
    return item


@router.get("/items/{item_id}", response_model=ItemDetailOut)
def get_item(item_id: str, db: Session = Depends(get_db),
             user: User = Depends(require_user)):
    item = _get_item(db, user, item_id)
    out = ItemDetailOut.model_validate(item)
    if item.transcripts:
        tr = item.transcripts[-1]
        out.transcript_text = tr.cleaned_text or tr.raw_text
        out.transcript_kind = tr.kind
    out.segments = []
    for s in item.segments:
        so = SegmentOut.model_validate(s)
        so.locator = fmt_timecode(s.start_sec) if s.start_sec is not None else s.anchor
        out.segments.append(so)
    out.claims = [ClaimOut.model_validate(c) for c in item.claims]
    out.cost_usd = db.scalar(select(func.coalesce(func.sum(ModelRun.cost_usd), 0.0))
                             .where(ModelRun.content_item_id == item.id)) or 0.0
    return out


@router.post("/items/{item_id}/reprocess", response_model=JobOut)
def reprocess_item(item_id: str, db: Session = Depends(get_db),
                   user: User = Depends(require_user)):
    item = _get_item(db, user, item_id)
    job = ProcessingJob(kind="process_item", content_item_id=item.id, user_id=user.id)
    item.status = "pending"
    db.add(job)
    db.commit()
    db.refresh(job)
    return JobOut.model_validate(job)


@router.get("/items/{item_id}/transcript")
def get_transcript(item_id: str, db: Session = Depends(get_db),
                   user: User = Depends(require_user)):
    item = _get_item(db, user, item_id)
    if not item.transcripts:
        raise HTTPException(status_code=404, detail="Транскрипт ещё не получен")
    tr = item.transcripts[-1]
    return {"kind": tr.kind, "language": tr.language,
            "raw_text": tr.raw_text, "cleaned_text": tr.cleaned_text}


# ------------------------------------------------------------------ search & chat
@router.get("/search", response_model=list[SearchHitOut])
def search(q: str = Query(min_length=2), kind: str | None = None,
           limit: int = Query(10, le=50),
           db: Session = Depends(get_db), user: User = Depends(require_user)):
    hits = hybrid_search(db, user.id, q, limit=limit, kind_filter=kind)
    return [SearchHitOut(**asdict(h)) for h in hits]


@router.post("/chat", response_model=ChatResponse)
def chat(req: ChatRequest, db: Session = Depends(get_db),
         user: User = Depends(require_user)):
    msg = chatmem.ask(db, user.id, req.question, req.conversation_id)
    return ChatResponse(conversation_id=msg.conversation_id, answer=msg.content,
                        citations=msg.citations)


# ------------------------------------------------------------------ signals / ideas
@router.get("/signals", response_model=list[SignalOut])
def list_signals(limit: int = Query(50, le=200), db: Session = Depends(get_db),
                 user: User = Depends(require_user)):
    signals = db.scalars(select(Signal).where(Signal.user_id == user.id)
                         .order_by(Signal.confidence.desc(),
                                   Signal.source_count.desc()).limit(limit)).all()
    return [SignalOut.model_validate(s) for s in signals]


def _idea_out(idea: StartupIdea, with_history: bool = False) -> IdeaOut:
    out = IdeaOut(id=idea.id, name=idea.name, one_liner=idea.one_liner,
                  data=idea.data, critique=idea.critique, status=idea.status,
                  decision=idea.decision, created_at=idea.created_at)
    if idea.scores:
        out.score = ScoreOut.model_validate(idea.scores[0])
        if with_history:
            out.score_history = [ScoreOut.model_validate(s) for s in idea.scores]
    return out


@router.post("/ideas/generate", response_model=JobOut)
def generate_ideas(n: int = Query(5, ge=1, le=10), db: Session = Depends(get_db),
                   user: User = Depends(require_user)):
    job = ProcessingJob(kind="generate_ideas", user_id=user.id, payload={"n": n})
    db.add(job)
    db.commit()
    db.refresh(job)
    return JobOut.model_validate(job)


@router.get("/ideas", response_model=list[IdeaOut])
def list_ideas(db: Session = Depends(get_db), user: User = Depends(require_user)):
    ideas = db.scalars(select(StartupIdea).where(StartupIdea.user_id == user.id)
                       .order_by(StartupIdea.created_at.desc())).all()
    out = [_idea_out(i) for i in ideas]
    out.sort(key=lambda i: i.score.total if i.score else 0, reverse=True)
    return out


@router.get("/ideas/{idea_id}", response_model=IdeaOut)
def get_idea(idea_id: str, db: Session = Depends(get_db),
             user: User = Depends(require_user)):
    idea = db.get(StartupIdea, idea_id)
    if idea is None or idea.user_id != user.id:
        raise HTTPException(status_code=404, detail="Идея не найдена")
    return _idea_out(idea, with_history=True)


@router.post("/ideas/{idea_id}/rescore", response_model=IdeaOut)
def rescore(idea_id: str, db: Session = Depends(get_db),
            user: User = Depends(require_user)):
    from app.pipeline.ideas import rescore_idea
    idea = db.get(StartupIdea, idea_id)
    if idea is None or idea.user_id != user.id:
        raise HTTPException(status_code=404, detail="Идея не найдена")
    rescore_idea(db, idea)
    db.commit()
    db.refresh(idea)
    return _idea_out(idea, with_history=True)


@router.get("/top3")
def get_top3(db: Session = Depends(get_db), user: User = Depends(require_user)):
    from app.pipeline.ideas import top3
    return top3(db, user.id)


# ------------------------------------------------------------------ reports / jobs / costs
@router.post("/reports/generate", response_model=ReportOut)
def generate_report(days: int = Query(7, ge=1, le=90), db: Session = Depends(get_db),
                    user: User = Depends(require_user)):
    from app.pipeline.report import build_report
    report = build_report(db, user.id, days=days)
    return ReportOut.model_validate(report)


@router.get("/reports", response_model=list[ReportOut])
def list_reports(limit: int = Query(20, le=100), db: Session = Depends(get_db),
                 user: User = Depends(require_user)):
    reports = db.scalars(select(Report).where(Report.user_id == user.id)
                         .order_by(Report.created_at.desc()).limit(limit)).all()
    return [ReportOut.model_validate(r) for r in reports]


@router.get("/jobs", response_model=list[JobOut])
def list_jobs(status: str | None = None, limit: int = Query(50, le=200),
              db: Session = Depends(get_db), user: User = Depends(require_user)):
    q = select(ProcessingJob).order_by(ProcessingJob.created_at.desc())
    if status:
        q = q.where(ProcessingJob.status == status)
    return [JobOut.model_validate(j) for j in db.scalars(q.limit(limit)).all()]


@router.get("/jobs/{job_id}", response_model=JobOut)
def get_job(job_id: str, db: Session = Depends(get_db)):
    job = db.get(ProcessingJob, job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Задача не найдена")
    return JobOut.model_validate(job)


@router.get("/costs", response_model=CostsOut)
def get_costs(db: Session = Depends(get_db), user: User = Depends(require_user)):
    now = utcnow()
    day_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    month_start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    today = db.scalar(select(func.coalesce(func.sum(ModelRun.cost_usd), 0.0))
                      .where(ModelRun.user_id == user.id,
                             ModelRun.created_at >= day_start)) or 0.0
    month = db.scalar(select(func.coalesce(func.sum(ModelRun.cost_usd), 0.0))
                      .where(ModelRun.user_id == user.id,
                             ModelRun.created_at >= month_start)) or 0.0
    by_stage_rows = db.execute(
        select(ModelRun.stage, func.sum(ModelRun.cost_usd))
        .where(ModelRun.user_id == user.id, ModelRun.created_at >= month_start)
        .group_by(ModelRun.stage)).fetchall()
    by_item_rows = db.execute(
        select(ModelRun.content_item_id, func.sum(ModelRun.cost_usd))
        .where(ModelRun.user_id == user.id, ModelRun.content_item_id.isnot(None))
        .group_by(ModelRun.content_item_id)
        .order_by(func.sum(ModelRun.cost_usd).desc()).limit(20)).fetchall()
    by_item = []
    for item_id, cost in by_item_rows:
        item = db.get(ContentItem, item_id)
        by_item.append({"item_id": item_id, "title": item.title if item else "?",
                        "kind": item.kind if item else "?", "cost_usd": round(cost or 0, 4)})
    prefs = db.get(UserPreferences, user.id)
    return CostsOut(today_usd=round(today, 4), month_usd=round(month, 4),
                    by_stage={s: round(c or 0, 4) for s, c in by_stage_rows},
                    by_item=by_item,
                    monthly_limit_usd=prefs.monthly_cost_limit_usd if prefs else settings.monthly_cost_limit_usd,
                    provider=resolve_llm_name(), embedding_provider=resolve_embedder_name())


# ------------------------------------------------------------------ settings
@router.get("/settings", response_model=SettingsOut)
def get_user_settings(db: Session = Depends(get_db), user: User = Depends(require_user)):
    prefs = db.get(UserPreferences, user.id)
    return SettingsOut(mode=prefs.mode, interests=prefs.interests or {},
                       skills=prefs.skills or {}, budget_usd=prefs.budget_usd,
                       region=prefs.region,
                       monthly_cost_limit_usd=prefs.monthly_cost_limit_usd,
                       ai_provider=resolve_llm_name(),
                       embedding_provider=resolve_embedder_name(),
                       mock_mode=resolve_llm_name() == "mock")


@router.put("/settings", response_model=SettingsOut)
def update_user_settings(req: SettingsUpdate, db: Session = Depends(get_db),
                         user: User = Depends(require_user)):
    prefs = db.get(UserPreferences, user.id)
    for field in ("mode", "interests", "skills", "budget_usd", "region",
                  "monthly_cost_limit_usd"):
        value = getattr(req, field)
        if value is not None:
            setattr(prefs, field, value)
    db.commit()
    return get_user_settings(db, user)


# ------------------------------------------------------------------ roadmap stubs (honest 501)
@router.post("/channels")
def add_channel():
    raise HTTPException(status_code=501, detail=(
        "Подписка на YouTube-каналы — Этап 6 роадмапа (см. ROADMAP.md). "
        "Пока добавляйте отдельные видео через POST /api/items."))


@router.post("/subscriptions")
def add_subscription():
    raise HTTPException(status_code=501, detail=(
        "RSS/новостные подписки — Этап 6 роадмапа (см. ROADMAP.md)."))
