"""Grounded chat over accumulated memory: hybrid search -> LLM answer with
citations (spec §3.3). Every answer carries source + timecode/anchor."""
from sqlalchemy.orm import Session

from app import ai
from app.models import Conversation, Message
from app.search import hybrid_search


def ask(db: Session, user_id: str, question: str,
        conversation_id: str | None = None) -> Message:
    conv = db.get(Conversation, conversation_id) if conversation_id else None
    if conv is None or conv.user_id != user_id:
        conv = Conversation(user_id=user_id, title=question[:80])
        db.add(conv)
        db.flush()

    db.add(Message(conversation_id=conv.id, role="user", content=question))

    hits = hybrid_search(db, user_id, question, limit=8)
    passages = []
    for h in hits:
        loc = f", {h.locator}" if h.locator else ""
        date = f", {h.published_at[:10]}" if h.published_at else ""
        passages.append(f"«{h.item_title}» ({h.item_kind}{date}{loc}): {h.text}")

    result = ai.chat_answer(db, user_id=user_id, question=question, passages=passages)
    citations = []
    for ref in (result.used_refs or range(len(hits))):
        if 0 <= ref < len(hits):
            h = hits[ref]
            citations.append({"item_id": h.item_id, "title": h.item_title,
                              "kind": h.item_kind, "locator": h.locator,
                              "quote": h.text[:200]})
    msg = Message(conversation_id=conv.id, role="assistant",
                  content=result.answer, citations=citations)
    db.add(msg)
    db.commit()
    db.refresh(msg)
    return msg
