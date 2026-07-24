"""Hybrid search over segments and claims: vector + full-text, merged with
reciprocal rank fusion (spec §15 Search). PostgreSQL uses pgvector + GIN FTS;
SQLite (tests/dev) falls back to in-Python cosine + substring match."""
import math
from dataclasses import dataclass

from sqlalchemy import select, text as sqltext
from sqlalchemy.orm import Session

from app.db import is_postgres
from app.models import Claim, ContentItem, ModelRun, Segment
from app.providers.base import get_embedder
from app.utils import fmt_timecode

RRF_K = 60


@dataclass
class Hit:
    kind: str          # segment | claim
    obj_id: str
    item_id: str
    item_title: str
    item_kind: str
    text: str
    locator: str | None    # "12:34" | "p3" | None
    published_at: str | None
    score: float = 0.0


def _locator(seg: Segment | None) -> str | None:
    if seg is None:
        return None
    if seg.start_sec is not None:
        return fmt_timecode(seg.start_sec)
    return seg.anchor


def _cosine(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a)) or 1.0
    nb = math.sqrt(sum(x * x for x in b)) or 1.0
    return dot / (na * nb)


def _vector_rank_pg(db: Session, user_id: str, qvec: list[float], limit: int) -> list[tuple[str, str]]:
    """[(kind, id)] ranked by pgvector cosine distance (`<=>` operator)."""
    qstr = "[" + ",".join(f"{x:.6f}" for x in qvec) + "]"
    out = []
    for table, kind in (("segments", "segment"), ("claims", "claim")):
        rows = db.execute(sqltext(
            f"SELECT t.id FROM {table} t "
            "JOIN content_items ci ON ci.id = t.content_item_id "
            "WHERE ci.user_id = :uid AND t.embedding IS NOT NULL "
            "ORDER BY t.embedding <=> CAST(:q AS vector) LIMIT :lim"),
            {"uid": user_id, "q": qstr, "lim": limit}).fetchall()
        out.extend([(kind, r[0]) for r in rows])
    return out


def _vector_rank_py(db: Session, user_id: str, qvec: list[float], limit: int) -> list[tuple[str, str]]:
    scored = []
    for model, kind in ((Segment, "segment"), (Claim, "claim")):
        rows = db.execute(
            select(model.id, model.embedding)
            .join(ContentItem, ContentItem.id == model.content_item_id)
            .where(ContentItem.user_id == user_id, model.embedding.isnot(None))).fetchall()
        for oid, vec in rows:
            if vec:
                scored.append((_cosine(qvec, vec), kind, oid))
    scored.sort(reverse=True)
    return [(k, o) for _, k, o in scored[:limit * 2]]


def _fts_rank(db: Session, user_id: str, query: str, limit: int) -> list[tuple[str, str]]:
    out = []
    if is_postgres():
        for table, kind in (("segments", "segment"), ("claims", "claim")):
            rows = db.execute(sqltext(
                f"SELECT t.id FROM {table} t JOIN content_items ci ON ci.id = t.content_item_id "
                "WHERE ci.user_id = :uid AND to_tsvector('simple', t.text) @@ plainto_tsquery('simple', :q) "
                "ORDER BY ts_rank(to_tsvector('simple', t.text), plainto_tsquery('simple', :q)) DESC "
                "LIMIT :lim"), {"uid": user_id, "q": query, "lim": limit}).fetchall()
            out.extend([(kind, r[0]) for r in rows])
    else:
        words = [w for w in query.lower().split() if len(w) > 2][:5]
        for model, kind in ((Segment, "segment"), (Claim, "claim")):
            rows = db.execute(
                select(model.id, model.text)
                .join(ContentItem, ContentItem.id == model.content_item_id)
                .where(ContentItem.user_id == user_id)).fetchall()
            scored = []
            for oid, t in rows:
                tl = t.lower()
                n = sum(1 for w in words if w in tl)
                if n:
                    scored.append((n, kind, oid))
            scored.sort(reverse=True)
            out.extend([(k, o) for _, k, o in scored[:limit]])
    return out


def hybrid_search(db: Session, user_id: str, query: str, limit: int = 8,
                  kind_filter: str | None = None) -> list[Hit]:
    embedder = get_embedder()
    eres = embedder.embed([query])
    db.add(ModelRun(user_id=user_id, provider=eres.provider, model=eres.model,
                    stage="search", input_tokens=eres.input_tokens,
                    cost_usd=eres.cost_usd, duration_ms=eres.duration_ms))
    db.commit()
    qvec = eres.vectors[0]

    vec_ranked = (_vector_rank_pg if is_postgres() else _vector_rank_py)(db, user_id, qvec, limit * 2)
    fts_ranked = _fts_rank(db, user_id, query, limit * 2)

    # reciprocal rank fusion
    fused: dict[tuple[str, str], float] = {}
    for ranked in (vec_ranked, fts_ranked):
        for pos, key in enumerate(ranked):
            fused[key] = fused.get(key, 0.0) + 1.0 / (RRF_K + pos + 1)
    ordered = sorted(fused.items(), key=lambda kv: kv[1], reverse=True)

    hits: list[Hit] = []
    for (kind, oid), score in ordered:
        if len(hits) >= limit:
            break
        if kind == "segment":
            seg = db.get(Segment, oid)
            if not seg:
                continue
            item = db.get(ContentItem, seg.content_item_id)
            hits.append(Hit(kind=kind, obj_id=oid, item_id=item.id,
                            item_title=item.title or "(без названия)",
                            item_kind=item.kind, text=seg.text,
                            locator=_locator(seg),
                            published_at=item.published_at.isoformat() if item.published_at else None,
                            score=round(score, 5)))
        else:
            claim = db.get(Claim, oid)
            if not claim:
                continue
            item = db.get(ContentItem, claim.content_item_id)
            seg = db.get(Segment, claim.segment_id) if claim.segment_id else None
            hits.append(Hit(kind=kind, obj_id=oid, item_id=item.id,
                            item_title=item.title or "(без названия)",
                            item_kind=item.kind, text=claim.text,
                            locator=_locator(seg),
                            published_at=item.published_at.isoformat() if item.published_at else None,
                            score=round(score, 5)))
    if kind_filter:
        hits = [h for h in hits if h.item_kind == kind_filter]
    return hits
