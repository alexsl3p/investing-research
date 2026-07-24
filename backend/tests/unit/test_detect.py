"""Input auto-detection (spec §3.0): YouTube / article URL / raw text."""
from app.ingest.detect import detect_input, parse_youtube


def test_youtube_watch_url():
    d = detect_input("https://www.youtube.com/watch?v=dQw4w9WgXcQ")
    assert d.kind == "video"
    assert d.video_id == "dQw4w9WgXcQ"


def test_youtube_short_link():
    d = detect_input("https://youtu.be/dQw4w9WgXcQ")
    assert d.kind == "video"
    assert d.video_id == "dQw4w9WgXcQ"


def test_youtube_shorts_and_live():
    assert detect_input("https://youtube.com/shorts/abcdefghijk").kind == "video"
    assert detect_input("https://www.youtube.com/live/abcdefghijk").kind == "video"


def test_youtube_mobile():
    d = detect_input("https://m.youtube.com/watch?v=dQw4w9WgXcQ&t=120")
    assert d.kind == "video"
    assert d.video_id == "dQw4w9WgXcQ"


def test_youtube_channel():
    assert detect_input("https://www.youtube.com/@somechannel").kind == "youtube_channel"
    assert detect_input("https://youtube.com/channel/UCabc123").kind == "youtube_channel"
    assert detect_input("https://www.youtube.com/playlist?list=PLx").kind == "youtube_channel"


def test_article_url():
    d = detect_input("https://example.com/news/some-article?utm_source=x")
    assert d.kind == "article"
    assert d.url.startswith("https://example.com")


def test_url_with_trailing_punctuation():
    d = detect_input("https://example.com/post.")
    assert d.kind == "article"
    assert d.url == "https://example.com/post"


def test_raw_text():
    d = detect_input("Просто мысль: рынок меняется быстрее, чем кажется.")
    assert d.kind == "note"
    assert d.embedded_urls == []


def test_text_with_embedded_urls():
    d = detect_input("Интересный пост.\nСсылки: https://a.example.com/1 и https://b.example.com/2")
    assert d.kind == "note"
    assert len(d.embedded_urls) == 2


def test_parse_youtube_rejects_other_hosts():
    assert parse_youtube("https://example.com/watch?v=dQw4w9WgXcQ") == (None, None)
