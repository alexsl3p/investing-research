"""Startup idea generation -> critic -> scoring -> ranking (spec §10-§13)."""
import json

from sqlalchemy import select
from sqlalchemy.orm import Session

from app import ai
from app.models import (Claim, ClaimType, ContentItem, Signal, StartupIdea,
                        StartupScore, UserPreferences)
from app.scoring import DECISION_RU, compute_score, decision_for


def _profile(db: Session, user_id: str) -> str:
    prefs = db.get(UserPreferences, user_id)
    if not prefs:
        return "профиль не заполнен"
    parts = []
    if prefs.interests:
        parts.append(f"интересы: {json.dumps(prefs.interests, ensure_ascii=False)}")
    if prefs.skills:
        parts.append(f"навыки: {json.dumps(prefs.skills, ensure_ascii=False)}")
    if prefs.budget_usd:
        parts.append(f"бюджет: ${prefs.budget_usd:.0f}")
    if prefs.region:
        parts.append(f"регион: {prefs.region}")
    return "; ".join(parts) or "профиль не заполнен"


def generate_and_rank(db: Session, user_id: str, n: int = 5) -> list[StartupIdea]:
    signals = db.scalars(
        select(Signal).where(Signal.user_id == user_id, Signal.status == "active")
        .order_by(Signal.confidence.desc(), Signal.source_count.desc()).limit(12)).all()
    problems = db.scalars(
        select(Claim.text).join(ContentItem, ContentItem.id == Claim.content_item_id)
        .where(ContentItem.user_id == user_id, Claim.type == ClaimType.PROBLEM)
        .order_by(Claim.created_at.desc()).limit(40)).all()

    signal_rows = [{"topic_slug": s.topic_slug, "title": s.title,
                    "source_count": s.source_count, "confidence": s.confidence}
                   for s in signals]
    profile = _profile(db, user_id)
    result = ai.generate_ideas(db, user_id=user_id, profile=profile,
                               signal_rows=signal_rows,
                               problem_texts=list(problems), n=n)
    ideas: list[StartupIdea] = []
    for spec in result.ideas[:n]:
        idea = StartupIdea(user_id=user_id, name=spec.name, one_liner=spec.one_liner,
                           data=spec.model_dump())
        db.add(idea)
        db.flush()
        rescore_idea(db, idea, profile=profile)
        ideas.append(idea)
    db.commit()
    return ideas


def rescore_idea(db: Session, idea: StartupIdea, profile: str | None = None) -> StartupScore:
    """Critic pass then scoring; the critique happens BEFORE the score so the
    rating already reflects it (spec §13)."""
    profile = profile or _profile(db, idea.user_id)
    critique = ai.critique_idea(db, user_id=idea.user_id, idea=idea.data)
    idea.critique = critique.model_dump()
    sub = ai.score_idea(db, user_id=idea.user_id, idea=idea.data,
                        critique=idea.critique, profile=profile)
    computed = compute_score(sub)
    if critique.verdict == "kill":
        computed["total"] = round(min(computed["total"], 35.0), 1)
        computed["low"] = min(computed["low"], computed["total"])
        computed["penalties"].append({"code": "critic_kill",
                                      "label": "Критик считает идею нежизнеспособной",
                                      "points": 0, "reason": "; ".join(critique.problems[:3])})
    score = StartupScore(idea_id=idea.id, total=computed["total"], low=computed["low"],
                         high=computed["high"], breakdown=computed["breakdown"],
                         penalties=computed["penalties"],
                         confidence=computed["confidence"],
                         explanation=critique.notes or None)
    idea.decision = decision_for(computed["total"])
    db.add(score)
    db.flush()
    return score


def top3(db: Session, user_id: str) -> list[dict]:
    """№1 best balance (max total), №2 fastest MVP, №3 asymmetric bet (max upside)."""
    ideas = db.scalars(select(StartupIdea)
                       .where(StartupIdea.user_id == user_id,
                              StartupIdea.status != "rejected")).all()
    latest: list[tuple[StartupIdea, StartupScore]] = []
    for idea in ideas:
        if idea.scores:
            latest.append((idea, idea.scores[0]))
    if not latest:
        return []

    def entry(idea: StartupIdea, score: StartupScore, role: str, why: str) -> dict:
        prev = idea.scores[1] if len(idea.scores) > 1 else None
        return {
            "role": role, "idea_id": idea.id, "name": idea.name,
            "one_liner": idea.one_liner, "total": score.total,
            "range": [score.low, score.high], "confidence": score.confidence,
            "why": why, "decision": idea.decision,
            "decision_ru": DECISION_RU.get(idea.decision or "", idea.decision),
            "delta": round(score.total - prev.total, 1) if prev else None,
            "critical_hypothesis": (idea.critique or {}).get("what_must_be_true", [None])[0],
            "cheapest_test": (idea.data or {}).get("next_actions", [None])[0],
        }

    remaining = sorted(latest, key=lambda t: t[1].total, reverse=True)
    out = []
    best = remaining.pop(0)
    out.append(entry(*best, "best_balance", "Максимальный суммарный балл — лучший баланс риска и реализуемости"))

    if remaining:
        def mvp_speed(t):
            b = t[1].breakdown
            return (b.get("mvp_speed", {}).get("sub", 0) + b.get("launch_cost", {}).get("sub", 0))
        fast = max(remaining, key=mvp_speed)
        remaining.remove(fast)
        out.append(entry(*fast, "fast_mvp", "Максимальная скорость и дешевизна проверки MVP"))

    if remaining:
        bet = max(remaining, key=lambda t: t[1].high)
        out.append(entry(*bet, "asymmetric_bet", "Наибольший потенциальный выигрыш (верхняя граница оценки)"))
    return out
