"""Web article ingestion: fetch page, extract main text + metadata, keep an
HTML snapshot (spec §3.2a, §5.3). Paywalls / JS-only pages fail honestly with
a suggestion to paste the text manually."""
from dataclasses import dataclass, field
from datetime import datetime

import httpx
import trafilatura

from app.config import settings
from app.utils import canonicalize_url, detect_language

UA = ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) "
      "Chrome/124.0 Safari/537.36 ai-research-agent/0.1")


class FetchError(Exception):
    """User-facing ingestion error (honest message, no hidden failure)."""


@dataclass
class ArticleData:
    url: str
    canonical_url: str
    title: str | None = None
    author: str | None = None
    site_name: str | None = None
    published_at: datetime | None = None
    language: str | None = None
    text: str = ""
    markdown: str = ""
    html: str = ""
    links: list[str] = field(default_factory=list)


def fetch_html(url: str) -> str:
    try:
        with httpx.Client(headers={"User-Agent": UA, "Accept-Language": "ru,en;q=0.8"},
                          follow_redirects=True,
                          timeout=settings.request_timeout_seconds) as c:
            r = c.get(url)
    except httpx.HTTPError as e:
        raise FetchError(f"Не удалось загрузить страницу: {e.__class__.__name__}: {e}") from e
    if r.status_code in (401, 402, 403):
        raise FetchError(
            f"Страница вернула {r.status_code} — вероятно, paywall или требуется вход. "
            "Вставьте текст статьи вручную через поле добавления.")
    if r.status_code == 404:
        raise FetchError("Страница не найдена (404). Проверьте ссылку.")
    if r.status_code == 429:
        raise FetchError("Источник ограничил частоту запросов (429). Попробуйте позже.")
    if r.status_code >= 400:
        raise FetchError(f"Ошибка загрузки страницы: HTTP {r.status_code}.")
    ctype = r.headers.get("content-type", "")
    if "html" not in ctype and "xml" not in ctype and ctype:
        raise FetchError(f"По ссылке не HTML-страница (content-type: {ctype}).")
    return r.text


def _parse_date(value) -> datetime | None:
    if not value:
        return None
    for fmt in ("%Y-%m-%d", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%dT%H:%M:%S%z"):
        try:
            return datetime.strptime(str(value)[:len(fmt) + 6], fmt)
        except ValueError:
            continue
    return None


def extract_article(url: str, html: str) -> ArticleData:
    """Extract main text + metadata from HTML (works offline for tests)."""
    text = trafilatura.extract(html, url=url, include_comments=False,
                               include_tables=True, favor_precision=True)
    md = trafilatura.extract(html, url=url, include_comments=False,
                             include_tables=True, output_format="markdown") or (text or "")
    meta = trafilatura.extract_metadata(html, default_url=url)
    if not text or len(text) < 200:
        raise FetchError(
            "Не удалось извлечь основной текст статьи — возможно, контент рендерится "
            "JavaScript'ом или закрыт paywall'ом. Вставьте текст вручную.")
    canonical = (getattr(meta, "url", None) or url) if meta else url
    links = []
    try:
        import re as _re
        links = list(dict.fromkeys(
            _re.findall(r'href=["\'](https?://[^"\']+)["\']', html)))[:50]
    except Exception:
        pass
    return ArticleData(
        url=url,
        canonical_url=canonicalize_url(canonical),
        title=(getattr(meta, "title", None) if meta else None),
        author=(getattr(meta, "author", None) if meta else None),
        site_name=(getattr(meta, "sitename", None) if meta else None),
        published_at=_parse_date(getattr(meta, "date", None) if meta else None),
        language=detect_language(text),
        text=text, markdown=md, html=html, links=links)


def ingest_article(url: str) -> ArticleData:
    return extract_article(url, fetch_html(url))
