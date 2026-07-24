"""Article main-text extraction on fixture pages (spec §24 unit tests)."""
from pathlib import Path

import pytest

from app.ingest.article import FetchError, extract_article

FIXTURES = Path(__file__).parent.parent / "fixtures"


def test_extracts_main_text_without_boilerplate():
    html = (FIXTURES / "article_clean.html").read_text()
    data = extract_article("https://techwire.example.com/2026/05/synthetic-data-market", html)
    assert "synthetic training data" in data.text.lower()
    assert "triple by 2027" in data.text
    # boilerplate must be gone
    assert "Subscribe now" not in data.text
    assert "ADVERTISEMENT" not in data.text
    assert "First! Great article" not in data.text


def test_extracts_metadata():
    html = (FIXTURES / "article_clean.html").read_text()
    data = extract_article("https://techwire.example.com/2026/05/synthetic-data-market", html)
    assert data.title and "Synthetic data" in data.title
    assert data.author == "Jane Doe"
    assert data.published_at is not None and data.published_at.year == 2026
    assert data.language == "en"
    assert "techwire.example.com" in data.canonical_url


def test_paywall_stub_raises_honest_error():
    html = (FIXTURES / "article_paywall_stub.html").read_text()
    with pytest.raises(FetchError):
        extract_article("https://example.com/premium", html)
