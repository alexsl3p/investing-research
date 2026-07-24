"""Signal aggregation: the same problem in two independent sources becomes one
signal with source_count=2 and higher confidence (spec §9)."""
from sqlalchemy import select

from app.models import Signal
from app.services import create_item
from app.worker import run_pending_once

SHARED_PROBLEM = "Компаниям сложно находить качественные данные для обучения специализированных моделей."

NOTE_A = f"""Заметка с конференции.

{SHARED_PROBLEM} Об этом говорили сразу три докладчика.

Прогноз: рынок синтетических данных вырастет к 2027 году."""

NOTE_B = f"""Выжимка из подкаста.

{SHARED_PROBLEM} CTO описал это как главный блокер их AI-инициатив."""


def test_same_problem_two_sources_one_signal(db, user):
    for i, text in enumerate((NOTE_A, NOTE_B)):
        item, det, dup, job = create_item(db, user, raw_input=text, title=f"note{i}")
        assert det.kind == "note" and not dup and job is not None
    n = run_pending_once(db)
    assert n == 2

    signals = db.scalars(select(Signal).where(Signal.user_id == user.id)).all()
    assert signals, "no signals created"
    multi = [s for s in signals if s.source_count >= 2]
    assert multi, f"expected a cross-source signal, got: {[(s.title, s.source_count) for s in signals]}"
    top = multi[0]
    assert top.evidence_count >= 2
    single = [s for s in signals if s.source_count == 1]
    if single:
        assert top.confidence > single[0].confidence
