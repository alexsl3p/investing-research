"""Dedup: the same video / article added twice collapses to one item."""
from app.services import create_item


def test_video_dedup_by_canonical(db, user):
    url1 = "https://www.youtube.com/watch?v=dQw4w9WgXcQ"
    url2 = "https://youtu.be/dQw4w9WgXcQ?t=42"
    item1, _, dup1, _ = create_item(db, user, raw_input=url1)
    item2, _, dup2, job2 = create_item(db, user, raw_input=url2)
    assert not dup1
    assert dup2 and item2.id == item1.id and job2 is None


def test_article_dedup_with_tracking_params(db, user):
    u1 = "https://example.com/news/story?utm_source=telegram"
    u2 = "https://www.example.com/news/story/"
    item1, _, dup1, _ = create_item(db, user, raw_input=u1)
    item2, _, dup2, _ = create_item(db, user, raw_input=u2)
    assert not dup1
    assert dup2 and item2.id == item1.id


def test_different_articles_not_deduped(db, user):
    item1, _, _, _ = create_item(db, user, raw_input="https://example.com/news/a")
    item2, _, dup2, _ = create_item(db, user, raw_input="https://example.com/news/b")
    assert not dup2 and item1.id != item2.id


def test_channel_url_rejected_honestly(db, user):
    import pytest

    from app.services import InputError
    with pytest.raises(InputError):
        create_item(db, user, raw_input="https://www.youtube.com/@somechannel")
