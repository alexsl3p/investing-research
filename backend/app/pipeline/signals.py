"""Signal detector (spec §9): aggregate claims into signals across sources.

MVP clustering: canonical topic slug (the extract prompt asks the LLM to emit a
canonical topic per claim) + exact normalized-text match. A signal grows in
confidence with the number of independent source items. Embedding-similarity
clustering is a roadmap item (see ROADMAP.md)."""
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import (Claim, ClaimType, ContentItem, Signal, SignalEvidence,
                        utcnow)
from app.utils import topic_slug

SIGNAL_CLAIM_TYPES = {ClaimType.PROBLEM, ClaimType.TREND, ClaimType.STARTUP_SIGNAL,
                      ClaimType.OPPORTUNITY, ClaimType.RISK}

TYPE_MAP = {
    ClaimType.PROBLEM: "recurring_problem",
    ClaimType.TREND: "trend",
    ClaimType.STARTUP_SIGNAL: "startup_signal",
    ClaimType.OPPORTUNITY: "opportunity",
    ClaimType.RISK: "risk",
}


def _confidence(source_count: int, evidence_count: int) -> float:
    return round(min(0.95, 0.25 + 0.2 * max(0, source_count - 1)
                     + 0.05 * min(evidence_count, 5)), 2)


def update_signals_for_item(db: Session, item: ContentItem) -> int:
    """Attach this item's signal-bearing claims to signals (create as needed)."""
    claims = [c for c in item.claims if c.type in SIGNAL_CLAIM_TYPES]
    touched: set[str] = set()
    for claim in claims:
        slug = topic_slug(claim.topic or claim.normalized_text or claim.text)
        signal = db.scalar(select(Signal).where(Signal.user_id == item.user_id,
                                                Signal.topic_slug == slug))
        if signal is None:
            signal = Signal(user_id=item.user_id, topic_slug=slug,
                            title=claim.topic or claim.text[:120],
                            description=claim.text[:500],
                            type=TYPE_MAP.get(claim.type, "signal"))
            db.add(signal)
            db.flush()
        exists = db.scalar(select(SignalEvidence).where(
            SignalEvidence.signal_id == signal.id,
            SignalEvidence.claim_id == claim.id))
        if not exists:
            db.add(SignalEvidence(signal_id=signal.id, claim_id=claim.id))
        signal.last_seen = utcnow()
        touched.add(signal.id)
    db.flush()
    for sid in touched:
        recompute_signal_stats(db, sid)
    db.commit()
    return len(touched)


def recompute_signal_stats(db: Session, signal_id: str) -> None:
    signal = db.get(Signal, signal_id)
    if not signal:
        return
    rows = db.execute(
        select(Claim.content_item_id).join(SignalEvidence, SignalEvidence.claim_id == Claim.id)
        .where(SignalEvidence.signal_id == signal_id)).fetchall()
    items = {r[0] for r in rows}
    signal.evidence_count = len(rows)
    signal.source_count = len(items)
    signal.confidence = _confidence(signal.source_count, signal.evidence_count)
    db.flush()
