"""Deterministic scoring model 0..100 (spec §11). The LLM supplies 0..10
subscores + penalties; the total is computed here and is fully explainable."""
from app.aischemas import CRITERIA, PENALTY_CODES, SubScores

MAX_TOTAL_PENALTY = 30.0
MAX_SPREAD = 18.0  # widest ± uncertainty band at evidence_quality=0


def compute_score(sub: SubScores) -> dict:
    breakdown = {}
    total = 0.0
    for key, (weight, label) in CRITERIA.items():
        raw = sub.scores.get(key, 5.0)
        weighted = round(weight * raw / 10.0, 2)
        total += weighted
        breakdown[key] = {"label": label, "weight": weight, "sub": raw,
                          "weighted": weighted,
                          "rationale": sub.rationales.get(key, "")}

    penalties = []
    penalty_total = 0.0
    for p in sub.penalties:
        pts = min(15.0, max(0.0, p.points))
        penalty_total += pts
        penalties.append({"code": p.code,
                          "label": PENALTY_CODES.get(p.code, p.code),
                          "points": pts, "reason": p.reason})
    penalty_total = min(MAX_TOTAL_PENALTY, penalty_total)

    total = max(0.0, min(100.0, total - penalty_total))
    eq = min(1.0, max(0.0, sub.evidence_quality))
    spread = round((1.0 - eq) * MAX_SPREAD, 1)
    return {
        "total": round(total, 1),
        "low": round(max(0.0, total - spread), 1),
        "high": round(min(100.0, total + spread), 1),
        "breakdown": breakdown,
        "penalties": penalties,
        "penalty_total": round(penalty_total, 1),
        "confidence": round(eq, 2),
    }


def decision_for(total: float) -> str:
    if total >= 75:
        return "build"
    if total >= 55:
        return "test"
    if total >= 40:
        return "watch"
    return "reject"


DECISION_RU = {"build": "строить", "test": "проверить", "watch": "наблюдать", "reject": "отклонить"}
