"""Deterministic scoring model (spec §11): weights, penalties, ranges."""
from app.aischemas import CRITERIA, PenaltyItem, SubScores
from app.scoring import compute_score, decision_for


def test_weights_sum_to_100():
    assert sum(w for w, _ in CRITERIA.values()) == 100


def test_perfect_scores_give_100():
    sub = SubScores(scores={k: 10.0 for k in CRITERIA}, evidence_quality=1.0)
    result = compute_score(sub)
    assert result["total"] == 100.0
    assert result["low"] == 100.0 and result["high"] == 100.0


def test_all_fives_give_50():
    sub = SubScores(scores={k: 5.0 for k in CRITERIA}, evidence_quality=1.0)
    assert compute_score(sub)["total"] == 50.0


def test_penalties_subtract_and_cap():
    sub = SubScores(scores={k: 10.0 for k in CRITERIA},
                    penalties=[PenaltyItem(code="capital_intensive", points=10, reason="x"),
                               PenaltyItem(code="strong_incumbents", points=15, reason="y"),
                               PenaltyItem(code="long_sales_cycle", points=15, reason="z")],
                    evidence_quality=1.0)
    result = compute_score(sub)
    # 40 points of penalties capped at 30
    assert result["penalty_total"] == 30.0
    assert result["total"] == 70.0


def test_low_evidence_widens_range():
    sub = SubScores(scores={k: 5.0 for k in CRITERIA}, evidence_quality=0.0)
    result = compute_score(sub)
    assert result["low"] < result["total"] < result["high"]
    assert result["high"] - result["low"] == 36.0  # 2 * MAX_SPREAD


def test_total_clamped_to_zero():
    sub = SubScores(scores={k: 0.0 for k in CRITERIA},
                    penalties=[PenaltyItem(code="no_data_access", points=15, reason="")],
                    evidence_quality=1.0)
    assert compute_score(sub)["total"] == 0.0


def test_missing_criteria_default_to_middle():
    sub = SubScores(scores={}, evidence_quality=0.5)
    result = compute_score(sub)
    assert result["total"] == 50.0
    assert set(result["breakdown"].keys()) == set(CRITERIA.keys())


def test_decisions():
    assert decision_for(80) == "build"
    assert decision_for(60) == "test"
    assert decision_for(45) == "watch"
    assert decision_for(20) == "reject"
