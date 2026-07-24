from app.utils import (canonicalize_url, detect_language, fmt_timecode,
                       slugify, split_sentences)


def test_canonicalize_strips_tracking_and_www():
    assert canonicalize_url("https://www.example.com/a/?utm_source=tw&x=1") == \
        canonicalize_url("https://example.com/a?x=1&utm_campaign=z")


def test_canonicalize_amp_and_mobile():
    assert canonicalize_url("https://m.example.com/news/1") == \
        canonicalize_url("https://amp.example.com/news/1/")


def test_canonicalize_same_news_different_params_differ():
    assert canonicalize_url("https://example.com/a?id=1") != \
        canonicalize_url("https://example.com/a?id=2")


def test_detect_language():
    assert detect_language("Это русский текст про технологии и рынок.") == "ru"
    assert detect_language("This is an English text about markets.") == "en"


def test_slugify():
    assert slugify("Проблема с данными для обучения") == "проблема-данными-обучения"
    assert slugify("The Growing Market!") == "growing-market"


def test_fmt_timecode():
    assert fmt_timecode(75) == "01:15"
    assert fmt_timecode(3725) == "1:02:05"
    assert fmt_timecode(None) is None


def test_split_sentences():
    s = split_sentences("Первое предложение. Второе! Третье? Четвёртое…")
    assert len(s) == 4
