"""Small shared helpers: sentence split, slugs, language detection, URLs."""
import re
import unicodedata
from urllib.parse import parse_qs, urlparse, urlunparse

_SENT_RE = re.compile(r"(?<=[.!?…])\s+(?=[A-ZА-ЯЁ0-9«\"'(])")
_STOPWORDS = {
    "и", "в", "на", "не", "что", "это", "с", "как", "а", "по", "но", "из", "у",
    "за", "для", "от", "к", "же", "или", "то", "так", "его", "их", "она", "он",
    "the", "a", "an", "of", "in", "on", "to", "is", "are", "and", "or", "for",
    "that", "this", "it", "with", "as", "at", "by", "be", "was", "were",
}


def split_sentences(text: str) -> list[str]:
    parts = _SENT_RE.split(text.replace("\n", " ").strip())
    return [p.strip() for p in parts if p.strip()]


def slugify(text: str, max_words: int = 6) -> str:
    text = unicodedata.normalize("NFKC", text.lower())
    words = re.findall(r"[a-zа-яё0-9]+", text)
    words = [w for w in words if w not in _STOPWORDS][:max_words]
    return "-".join(words) or "misc"


def topic_slug(topic: str) -> str:
    return slugify(topic, max_words=5)


def detect_language(text: str) -> str:
    """Cheap heuristic: cyrillic share -> ru, else en. Good enough for routing."""
    sample = text[:2000]
    letters = [c for c in sample if c.isalpha()]
    if not letters:
        return "en"
    cyr = sum(1 for c in letters if "Ѐ" <= c <= "ӿ")
    return "ru" if cyr / len(letters) > 0.3 else "en"


def canonicalize_url(url: str) -> str:
    """Normalize a URL for dedup: strip fragments, utm/tracking params, trailing slash."""
    p = urlparse(url.strip())
    query = "&".join(
        f"{k}={v[0]}" for k, v in sorted(parse_qs(p.query).items())
        if not k.lower().startswith(("utm_", "fbclid", "gclid", "ref", "yclid"))
    )
    path = p.path.rstrip("/") or "/"
    netloc = p.netloc.lower().removeprefix("www.").removeprefix("m.").removeprefix("amp.")
    return urlunparse((p.scheme.lower() or "https", netloc, path, "", query, ""))


def extract_urls(text: str) -> list[str]:
    return re.findall(r"https?://[^\s<>\"')\]]+", text)


def truncate(text: str, limit: int) -> str:
    return text if len(text) <= limit else text[:limit] + "…"


def approx_tokens(text: str) -> int:
    return max(1, len(text) // 4)


def fmt_timecode(seconds: float | None) -> str | None:
    if seconds is None:
        return None
    s = int(seconds)
    if s >= 3600:
        return f"{s // 3600}:{(s % 3600) // 60:02d}:{s % 60:02d}"
    return f"{s // 60:02d}:{s % 60:02d}"
