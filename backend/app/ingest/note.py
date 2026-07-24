"""Raw pasted text / user note ingestion (spec §3.2b, §5.4)."""
import re
from dataclasses import dataclass

from app.utils import detect_language


@dataclass
class NoteData:
    text: str
    title: str | None
    language: str
    context: str | None = None   # user-supplied "what is this / where from"


def normalize_text(raw: str) -> str:
    """Remove formatting junk while preserving content and paragraph structure."""
    text = raw.replace("\r\n", "\n").replace("\r", "\n")
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def ingest_note(raw: str, context: str | None = None, title: str | None = None) -> NoteData:
    text = normalize_text(raw)
    if not title:
        first_line = text.split("\n", 1)[0]
        title = (first_line[:80] + "…") if len(first_line) > 80 else first_line or "Заметка"
    return NoteData(text=text, title=title, language=detect_language(text), context=context)
