"""Full pipeline on PostgreSQL + pgvector: real vector search path, FTS, RRF
fusion, cross-source signals, chat grounding, ideas and top-3."""
from sqlalchemy import select, text

from app import chatmem
from app.db import engine
from app.models import Claim, Segment, Signal
from app.pipeline.ideas import generate_and_rank, top3
from app.search import hybrid_search
from app.services import create_item
from app.worker import run_pending_once

NOTE_1 = """Заметка с конференции по AI-инфраструктуре.

Компаниям сложно находить качественные данные для обучения специализированных моделей. Об этом говорили три докладчика.

Прогноз: к 2027 году рынок синтетических данных вырастет в несколько раз."""

NOTE_2 = """Выжимка из подкаста.

Компаниям сложно находить качественные данные для обучения специализированных моделей. Свои данные грязные, разметка дорогая.

Тренд: всё больше команд переходят на дообучение открытых моделей."""


def _seed(db, user):
    for i, note in enumerate((NOTE_1, NOTE_2)):
        create_item(db, user, raw_input=note, title=f"note{i}")
    assert run_pending_once(db) == 2


def test_pipeline_and_vector_search_on_pg(db, user):
    _seed(db, user)

    # embeddings stored as real pgvector values
    seg = db.scalars(select(Segment)).first()
    assert seg.embedding is not None and len(seg.embedding) == 64

    with engine.connect() as conn:
        n = conn.execute(text("SELECT count(*) FROM segments WHERE embedding IS NOT NULL")).scalar()
        assert n >= 2

    # hybrid search (pgvector cosine + FTS + RRF)
    hits = hybrid_search(db, user.id, "качественные данные для обучения моделей", limit=5)
    assert hits
    assert any(h.locator for h in hits)
    assert any("данные" in h.text.lower() for h in hits)


def test_signals_across_sources_pg(db, user):
    _seed(db, user)
    signals = db.scalars(select(Signal).where(Signal.user_id == user.id)).all()
    assert any(s.source_count >= 2 for s in signals)


def test_chat_grounded_pg(db, user):
    _seed(db, user)
    msg = chatmem.ask(db, user.id, "Какие проблемы повторяются в источниках?")
    assert msg.content
    assert msg.citations, "grounded chat must include citations"
    assert msg.citations[0]["item_id"]


def test_ideas_and_top3_pg(db, user):
    _seed(db, user)
    ideas = generate_and_rank(db, user.id, n=5)
    assert ideas
    for idea in ideas:
        assert idea.scores and 0 <= idea.scores[0].total <= 100
    top = top3(db, user.id)
    assert top and top[0]["role"] == "best_balance"


def test_claims_reference_segments_pg(db, user):
    _seed(db, user)
    claims = db.scalars(select(Claim)).all()
    assert claims
    linked = [c for c in claims if c.segment_id]
    assert linked, "claims should link back to their segments"
