"""Seed / demo script: creates the default user and processes two sample notes
through the full pipeline (works offline with the mock provider).
Run: python seed.py"""
from app.auth import ensure_default_user
from app.db import SessionLocal, engine
from app.providers.base import resolve_llm_name
from app.services import create_item
from app.worker import run_pending_once
from migrations.runner import run as run_migrations

NOTE_1 = """Заметка с конференции по AI-инфраструктуре.

Компаниям сложно находить качественные данные для обучения специализированных моделей. Об этом независимо говорили сразу несколько выступающих: публичные датасеты выжаты, а корпоративные данные заперты юридическими ограничениями.

Прозвучал прогноз, что к 2027 году рынок синтетических данных вырастет в несколько раз. Стоимость генерации синтетических данных при этом падает.

Отдельная боль — валидация качества синтетики: все жалуются, что нет стандартного инструмента проверки, приходится писать свои скрипты."""

NOTE_2 = """Выжимка из подкаста с CTO ритейл-компании.

Компаниям сложно находить качественные данные для обучения специализированных моделей. Свои данные грязные, разметка дорогая, а купить готовые датасеты почти невозможно.

Тренд: всё больше команд переходят на дообучение небольших открытых моделей вместо API больших провайдеров. Это дешевле, но требует данных и инфраструктуры.

Возможность: спрос на инструменты подготовки и очистки данных для fine-tuning растёт быстрее, чем предложение."""


def main() -> None:
    run_migrations(engine)
    db = SessionLocal()
    try:
        user = ensure_default_user(db)
        print(f"Пользователь: {user.email} (провайдер AI: {resolve_llm_name()})")
        for title, text in (("Заметка: AI-инфраструктура", NOTE_1),
                            ("Заметка: подкаст CTO", NOTE_2)):
            item, det, dup, _ = create_item(db, user, raw_input=text, title=title)
            print(f"  + {title}: {'дубликат' if dup else 'добавлено, kind=' + det.kind}")
        n = run_pending_once(db)
        print(f"Обработано задач: {n}")
        from app.models import Claim, ContentItem, Signal
        from sqlalchemy import func, select
        items = db.scalar(select(func.count()).select_from(ContentItem))
        claims = db.scalar(select(func.count()).select_from(Claim))
        signals = db.scalars(select(Signal)).all()
        print(f"Материалов: {items}, знаний: {claims}, сигналов: {len(signals)}")
        for s in signals:
            print(f"  сигнал: {s.title!r} — источников {s.source_count}, уверенность {s.confidence}")
        print("\nГотово. Запустите сервер и откройте http://localhost:8000")
    finally:
        db.close()


if __name__ == "__main__":
    main()
