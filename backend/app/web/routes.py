"""Server-rendered UI (Russian). Pages read data server-side; interactive
actions (add material, chat, generate) call the JSON API from static/app.js."""
from pathlib import Path

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.auth import (COOKIE_NAME, check_password, ensure_default_user,
                      make_session_token, optional_user)
from app.config import settings
from app.db import get_db
from app.models import (ContentItem, JobStatus, ModelRun, ProcessingJob,
                        Report, Signal, StartupIdea, User, UserPreferences,
                        utcnow)
from app.providers.base import resolve_embedder_name, resolve_llm_name
from app.utils import fmt_timecode

templates = Jinja2Templates(directory=str(Path(__file__).parent.parent / "templates"))
router = APIRouter()

KIND_RU = {"video": "Видео", "article": "Статья", "note": "Заметка", "pdf": "Документ"}
STATUS_RU = {"pending": "в очереди", "processing": "обработка", "ready": "готово", "error": "ошибка"}


def _ctx(request: Request, user: User | None, **extra) -> dict:
    return {"request": request, "user": user, "app_name": settings.app_name,
            "mock_mode": resolve_llm_name() == "mock",
            "kind_ru": KIND_RU, "status_ru": STATUS_RU, **extra}


def _require(request: Request, user: User | None):
    if user is None:
        return RedirectResponse(f"/login?next={request.url.path}", status_code=302)
    return None


@router.get("/login", response_class=HTMLResponse)
def login_page(request: Request):
    return templates.TemplateResponse(request, "login.html", _ctx(request, None, error=None))


@router.post("/login")
def login(request: Request, password: str = Form(...), next: str = Form("/"),
          db: Session = Depends(get_db)):
    if not check_password(password):
        return templates.TemplateResponse(request, 
            "login.html", _ctx(request, None, error="Неверный пароль"), status_code=401)
    user = ensure_default_user(db)
    target = next if next.startswith("/") and not next.startswith("//") else "/"
    resp = RedirectResponse(target, status_code=302)
    resp.set_cookie(COOKIE_NAME, make_session_token(user.id), httponly=True,
                    samesite="lax", max_age=60 * 60 * 24 * 14)
    return resp


@router.get("/logout")
def logout():
    resp = RedirectResponse("/login", status_code=302)
    resp.delete_cookie(COOKIE_NAME)
    return resp


@router.get("/", response_class=HTMLResponse)
def dashboard(request: Request, db: Session = Depends(get_db),
              user: User | None = Depends(optional_user)):
    if (r := _require(request, user)):
        return r
    counts = dict(db.execute(
        select(ContentItem.kind, func.count()).where(ContentItem.user_id == user.id)
        .group_by(ContentItem.kind)).fetchall())
    recent = db.scalars(select(ContentItem).where(ContentItem.user_id == user.id)
                        .order_by(ContentItem.added_at.desc()).limit(8)).all()
    signals = db.scalars(select(Signal).where(Signal.user_id == user.id)
                         .order_by(Signal.last_seen.desc()).limit(6)).all()
    jobs = db.scalars(select(ProcessingJob)
                      .where(ProcessingJob.status.in_([JobStatus.QUEUED, JobStatus.RUNNING]))
                      .order_by(ProcessingJob.created_at.desc()).limit(10)).all()
    errors = db.scalars(select(ContentItem)
                        .where(ContentItem.user_id == user.id,
                               ContentItem.status == "error")
                        .order_by(ContentItem.added_at.desc()).limit(5)).all()
    from app.pipeline.ideas import top3
    month_start = utcnow().replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    month_cost = db.scalar(select(func.coalesce(func.sum(ModelRun.cost_usd), 0.0))
                           .where(ModelRun.user_id == user.id,
                                  ModelRun.created_at >= month_start)) or 0.0
    n_ideas = db.scalar(select(func.count()).select_from(StartupIdea)
                        .where(StartupIdea.user_id == user.id)) or 0
    return templates.TemplateResponse(request, "dashboard.html", _ctx(
        request, user, counts=counts, total=sum(counts.values()), recent=recent,
        signals=signals, jobs=jobs, errors=errors, top3=top3(db, user.id),
        month_cost=month_cost, n_ideas=n_ideas))


@router.get("/items", response_class=HTMLResponse)
def items_page(request: Request, kind: str | None = None,
               db: Session = Depends(get_db),
               user: User | None = Depends(optional_user)):
    if (r := _require(request, user)):
        return r
    q = select(ContentItem).where(ContentItem.user_id == user.id)
    if kind in KIND_RU:
        q = q.where(ContentItem.kind == kind)
    items = db.scalars(q.order_by(ContentItem.added_at.desc()).limit(200)).all()
    return templates.TemplateResponse(request, "items.html",
                                      _ctx(request, user, items=items, kind=kind))


@router.get("/items/{item_id}", response_class=HTMLResponse)
def item_page(request: Request, item_id: str, db: Session = Depends(get_db),
              user: User | None = Depends(optional_user)):
    if (r := _require(request, user)):
        return r
    item = db.get(ContentItem, item_id)
    if item is None or item.user_id != user.id:
        return HTMLResponse("Материал не найден", status_code=404)
    cost = db.scalar(select(func.coalesce(func.sum(ModelRun.cost_usd), 0.0))
                     .where(ModelRun.content_item_id == item.id)) or 0.0
    transcript = item.transcripts[-1] if item.transcripts else None
    segments = [{"idx": s.idx, "title": s.title, "text": s.text,
                 "locator": fmt_timecode(s.start_sec) if s.start_sec is not None else s.anchor}
                for s in item.segments]
    return templates.TemplateResponse(request, "item_detail.html", _ctx(
        request, user, item=item, transcript=transcript, segments=segments,
        claims=item.claims, cost=cost))


@router.get("/signals", response_class=HTMLResponse)
def signals_page(request: Request, db: Session = Depends(get_db),
                 user: User | None = Depends(optional_user)):
    if (r := _require(request, user)):
        return r
    signals = db.scalars(select(Signal).where(Signal.user_id == user.id)
                         .order_by(Signal.confidence.desc(),
                                   Signal.source_count.desc()).limit(100)).all()
    return templates.TemplateResponse(request, "signals.html", _ctx(request, user, signals=signals))


@router.get("/ideas", response_class=HTMLResponse)
def ideas_page(request: Request, db: Session = Depends(get_db),
               user: User | None = Depends(optional_user)):
    if (r := _require(request, user)):
        return r
    ideas = db.scalars(select(StartupIdea).where(StartupIdea.user_id == user.id)
                       .order_by(StartupIdea.created_at.desc()).limit(100)).all()
    ranked = sorted(ideas, key=lambda i: i.scores[0].total if i.scores else 0,
                    reverse=True)
    from app.pipeline.ideas import top3
    return templates.TemplateResponse(request, "ideas.html", _ctx(
        request, user, ideas=ranked, top3=top3(db, user.id)))


@router.get("/ideas/{idea_id}", response_class=HTMLResponse)
def idea_page(request: Request, idea_id: str, db: Session = Depends(get_db),
              user: User | None = Depends(optional_user)):
    if (r := _require(request, user)):
        return r
    idea = db.get(StartupIdea, idea_id)
    if idea is None or idea.user_id != user.id:
        return HTMLResponse("Идея не найдена", status_code=404)
    return templates.TemplateResponse(request, "idea_detail.html", _ctx(
        request, user, idea=idea,
        score=idea.scores[0] if idea.scores else None,
        history=idea.scores))


@router.get("/chat", response_class=HTMLResponse)
def chat_page(request: Request, user: User | None = Depends(optional_user)):
    if (r := _require(request, user)):
        return r
    return templates.TemplateResponse(request, "chat.html", _ctx(request, user))


@router.get("/reports", response_class=HTMLResponse)
def reports_page(request: Request, db: Session = Depends(get_db),
                 user: User | None = Depends(optional_user)):
    if (r := _require(request, user)):
        return r
    reports = db.scalars(select(Report).where(Report.user_id == user.id)
                         .order_by(Report.created_at.desc()).limit(30)).all()
    return templates.TemplateResponse(request, "reports.html", _ctx(request, user, reports=reports))


@router.get("/settings", response_class=HTMLResponse)
def settings_page(request: Request, db: Session = Depends(get_db),
                  user: User | None = Depends(optional_user)):
    if (r := _require(request, user)):
        return r
    prefs = db.get(UserPreferences, user.id)
    month_start = utcnow().replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    day_start = utcnow().replace(hour=0, minute=0, second=0, microsecond=0)
    month_cost = db.scalar(select(func.coalesce(func.sum(ModelRun.cost_usd), 0.0))
                           .where(ModelRun.user_id == user.id,
                                  ModelRun.created_at >= month_start)) or 0.0
    day_cost = db.scalar(select(func.coalesce(func.sum(ModelRun.cost_usd), 0.0))
                         .where(ModelRun.user_id == user.id,
                                ModelRun.created_at >= day_start)) or 0.0
    by_stage = db.execute(
        select(ModelRun.stage, func.sum(ModelRun.cost_usd), func.count())
        .where(ModelRun.user_id == user.id, ModelRun.created_at >= month_start)
        .group_by(ModelRun.stage)).fetchall()
    return templates.TemplateResponse(request, "settings.html", _ctx(
        request, user, prefs=prefs, month_cost=month_cost, day_cost=day_cost,
        by_stage=by_stage, provider=resolve_llm_name(),
        embedding_provider=resolve_embedder_name()))
