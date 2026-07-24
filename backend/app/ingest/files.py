"""Uploaded file ingestion: PDF / .txt / .md / .docx (spec §5.4)."""
from app.ingest.article import FetchError


def extract_file_text(filename: str, content: bytes) -> tuple[str, str]:
    """Return (text, file_kind). Raises FetchError with an honest message."""
    name = filename.lower()
    if name.endswith((".txt", ".md", ".markdown")):
        try:
            return content.decode("utf-8"), "text"
        except UnicodeDecodeError:
            return content.decode("utf-8", errors="replace"), "text"
    if name.endswith(".pdf"):
        import io

        from pypdf import PdfReader
        try:
            reader = PdfReader(io.BytesIO(content))
            pages = [(p.extract_text() or "") for p in reader.pages]
        except Exception as e:
            raise FetchError(f"Не удалось прочитать PDF: {e}") from e
        text = "\n\n".join(t.strip() for t in pages if t.strip())
        if len(text) < 100:
            raise FetchError(
                "PDF почти не содержит извлекаемого текста — вероятно, это скан. "
                "OCR пока не поддерживается (в роадмапе); вставьте текст вручную.")
        return text, "pdf"
    if name.endswith(".docx"):
        import io

        import docx
        try:
            d = docx.Document(io.BytesIO(content))
        except Exception as e:
            raise FetchError(f"Не удалось прочитать DOCX: {e}") from e
        return "\n\n".join(p.text for p in d.paragraphs if p.text.strip()), "docx"
    raise FetchError("Поддерживаются файлы: PDF, .txt, .md, .docx.")
