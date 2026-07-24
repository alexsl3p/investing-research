"""Item creation service shared by API and UI: detection, dedup, job enqueue."""
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import settings
from app.ingest.detect import Detection, detect_input
from app.models import (ContentItem, ItemStatus, Kind, ModelRun, ProcessingJob,
                        User, utcnow)
from app.utils import canonicalize_url


class InputError(Exception):
    pass


def check_cost_limit(db: Session, user: User) -> None:
    from app.models import UserPreferences
    prefs = db.get(UserPreferences, user.id)
    limit = prefs.monthly_cost_limit_usd if prefs else settings.monthly_cost_limit_usd
    month_start = utcnow().replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    spent = db.scalar(select(func.coalesce(func.sum(ModelRun.cost_usd), 0.0))
                      .where(ModelRun.user_id == user.id,
                             ModelRun.created_at >= month_start)) or 0.0
    if spent >= limit:
        raise InputError(
            f"Достигнут месячный лимит расходов (${spent:.2f} из ${limit:.2f}). "
            "Поднимите лимит в настройках, чтобы продолжить обработку.")


def find_duplicate(db: Session, user_id: str, canonical_url: str | None) -> ContentItem | None:
    if not canonical_url:
        return None
    return db.scalar(select(ContentItem).where(
        ContentItem.user_id == user_id,
        ContentItem.canonical_url == canonical_url,
        ContentItem.status != ItemStatus.ERROR))


def create_item(db: Session, user: User, *, raw_input: str,
                kind_override: str | None = None, title: str | None = None,
                context: str | None = None) -> tuple[ContentItem, Detection, bool, ProcessingJob | None]:
    """Returns (item, detection, is_duplicate, job)."""
    check_cost_limit(db, user)
    det = detect_input(raw_input)
    if kind_override in (Kind.VIDEO, Kind.ARTICLE, Kind.NOTE):
        # user override (spec §3.0): e.g. "это цитата, не обрабатывай ссылку"
        if kind_override == Kind.NOTE:
            det = Detection(kind=Kind.NOTE, embedded_urls=det.embedded_urls,
                            reason="user override: note")
        elif det.url is None:
            raise InputError("Для типа video/article нужен URL.")
        else:
            det.kind = kind_override

    if det.kind == "youtube_channel":
        raise InputError(
            "Это ссылка на канал/плейлист. Пакетная загрузка каналов — в роадмапе "
            "(Этап 6); пока добавляйте отдельные видео.")

    if det.kind == Kind.VIDEO:
        canonical = f"https://youtube.com/watch?v={det.video_id}"
        dup = find_duplicate(db, user.id, canonical)
        if dup:
            return dup, det, True, None
        item = ContentItem(user_id=user.id, kind=Kind.VIDEO, url=det.url,
                           canonical_url=canonical, title=title, trust_level=0.7,
                           meta={"video_id": det.video_id})
    elif det.kind == Kind.ARTICLE:
        canonical = canonicalize_url(det.url)
        dup = find_duplicate(db, user.id, canonical)
        if dup:
            return dup, det, True, None
        item = ContentItem(user_id=user.id, kind=Kind.ARTICLE, url=det.url,
                           canonical_url=canonical, title=title, trust_level=0.6)
    else:
        text = raw_input.strip()
        if len(text) > settings.max_text_chars:
            raise InputError(f"Текст слишком длинный (> {settings.max_text_chars} символов).")
        # pasted text is a retelling by default -> lower trust (spec §3.2b)
        item = ContentItem(user_id=user.id, kind=Kind.NOTE,
                           title=title or (text.split("\n", 1)[0][:80] or "Заметка"),
                           trust_level=0.4,
                           meta={"raw_text": text, "context": context,
                                 "source_label": "user_note",
                                 "date_note": "дата неизвестна — использована дата добавления"})
    db.add(item)
    db.flush()
    job = ProcessingJob(kind="process_item", content_item_id=item.id, user_id=user.id)
    db.add(job)
    db.commit()
    db.refresh(item)
    return item, det, False, job


def create_file_item(db: Session, user: User, *, filename: str,
                     text: str, file_kind: str) -> tuple[ContentItem, ProcessingJob]:
    check_cost_limit(db, user)
    item = ContentItem(user_id=user.id, kind=Kind.PDF if file_kind == "pdf" else Kind.NOTE,
                       title=filename, trust_level=0.5,
                       meta={"raw_text": text, "source_label": "uploaded_file",
                             "filename": filename})
    db.add(item)
    db.flush()
    job = ProcessingJob(kind="process_item", content_item_id=item.id, user_id=user.id)
    db.add(job)
    db.commit()
    db.refresh(item)
    return item, job
