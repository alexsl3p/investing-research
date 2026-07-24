from app.pipeline.segment import segment_captions, segment_text


def test_segment_captions_preserves_timecodes():
    captions = [{"start": float(i * 10), "duration": 9.0,
                 "text": f"Предложение номер {i} про рынок и технологии."}
                for i in range(100)]
    blocks = segment_captions(captions)
    assert len(blocks) > 1
    assert blocks[0].start_sec == 0.0
    assert blocks[0].end_sec > blocks[0].start_sec
    # blocks are ordered and contiguous
    for a, b in zip(blocks, blocks[1:]):
        assert b.start_sec >= a.start_sec
    joined = " ".join(b.text for b in blocks)
    assert "Предложение номер 0" in joined and "Предложение номер 99" in joined


def test_segment_text_anchors():
    text = "\n\n".join(f"Абзац {i}. " + "Наполнение текста абзаца. " * 20 for i in range(20))
    blocks = segment_text(text)
    assert len(blocks) > 1
    assert blocks[0].anchor == "p0"
    # anchor points to the first paragraph of each block
    anchors = [int(b.anchor[1:]) for b in blocks]
    assert anchors == sorted(anchors)
    assert blocks[0].start_sec is None


def test_segment_text_short():
    blocks = segment_text("Одна короткая заметка.")
    assert len(blocks) == 1
    assert blocks[0].anchor == "p0"
