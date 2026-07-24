"""Report generation (spec §3.5, §12): deterministic markdown built from DB
data, optionally polished by the LLM. Works fully without an AI provider."""
from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app import ai
from app.models import ContentItem, Report, Signal, utcnow
from app.pipeline.ideas import top3

ROLE_RU = {"best_balance": "Лучший баланс", "fast_mvp": "Быстрый MVP",
           "asymmetric_bet": "Асимметричная ставка"}


def build_report(db: Session, user_id: str, kind: str = "on_demand",
                 days: int = 7) -> Report:
    since = utcnow() - timedelta(days=days)
    items = db.scalars(select(ContentItem)
                       .where(ContentItem.user_id == user_id,
                              ContentItem.added_at >= since)
                       .order_by(ContentItem.added_at.desc())).all()
    signals = db.scalars(select(Signal)
                         .where(Signal.user_id == user_id, Signal.last_seen >= since)
                         .order_by(Signal.confidence.desc()).limit(10)).all()
    top = top3(db, user_id)

    lines = [f"# Отчёт за последние {days} дн.", ""]
    lines.append(f"## Новые материалы ({len(items)})")
    for it in items[:15]:
        status = {"ready": "✓", "error": "✗", "processing": "…", "pending": "…"}.get(it.status, "")
        lines.append(f"- {status} **{it.title or '(без названия)'}** ({it.kind})"
                     + (f" — {it.summary[:160]}" if it.summary else ""))
    if not items:
        lines.append("- нет новых материалов")

    lines += ["", "## Активные сигналы"]
    for s in signals:
        lines.append(f"- **{s.title}** — источников: {s.source_count}, "
                     f"упоминаний: {s.evidence_count}, уверенность: {s.confidence:.2f}")
    if not signals:
        lines.append("- сигналов за период нет")

    lines += ["", "## Топ-3 проекта"]
    for i, t in enumerate(top, 1):
        delta = (f", изменение: {t['delta']:+.1f}" if t.get("delta") is not None else "")
        lines.append(f"### №{i} — {ROLE_RU.get(t['role'], t['role'])}: {t['name']}")
        lines.append(f"- {t['one_liner']}")
        lines.append(f"- Балл: **{t['total']}** (диапазон {t['range'][0]}–{t['range'][1]}, "
                     f"уверенность {t['confidence']:.2f}{delta})")
        lines.append(f"- Почему в топе: {t['why']}")
        if t.get("critical_hypothesis"):
            lines.append(f"- Критическая гипотеза: {t['critical_hypothesis']}")
        if t.get("cheapest_test"):
            lines.append(f"- Самый дешёвый тест: {t['cheapest_test']}")
        lines.append(f"- Решение: **{t.get('decision_ru') or '—'}**")
    if not top:
        lines.append("- идей пока нет — добавьте материалы и запустите генерацию")

    lines += ["", "## Следующие действия",
              "1. Просмотреть новые сигналы и отметить нерелевантные.",
              "2. Проверить критическую гипотезу проекта №1 самым дешёвым тестом.",
              "3. Добавить свежие материалы по интересующим темам."]

    data_md = "\n".join(lines)
    content = ai.polish_report(db, user_id=user_id, data_md=data_md)
    report = Report(user_id=user_id, kind=kind, content_md=content,
                    data={"top3": top, "n_items": len(items), "n_signals": len(signals)})
    db.add(report)
    db.commit()
    db.refresh(report)
    return report
