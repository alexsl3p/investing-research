"""Semantic-ish segmentation (spec §5.5): paragraph/caption grouping into
blocks with positions — timecodes for AV, paragraph anchors for text."""
from dataclasses import dataclass

TARGET_CHARS = 1800
MAX_CHARS = 3000


@dataclass
class Block:
    idx: int
    text: str
    start_sec: float | None = None
    end_sec: float | None = None
    anchor: str | None = None


def segment_captions(captions: list[dict]) -> list[Block]:
    """Group caption lines into blocks; keep first/last timecodes."""
    blocks: list[Block] = []
    buf: list[dict] = []
    size = 0

    def flush():
        nonlocal buf, size
        if not buf:
            return
        text = " ".join(c["text"] for c in buf).strip()
        if text:
            last = buf[-1]
            blocks.append(Block(idx=len(blocks), text=text,
                                start_sec=float(buf[0].get("start", 0.0)),
                                end_sec=float(last.get("start", 0.0)) + float(last.get("duration", 0.0) or 0.0)))
        buf, size = [], 0

    for cap in captions:
        buf.append(cap)
        size += len(cap.get("text", ""))
        # prefer to cut on sentence end once target size is reached
        if size >= TARGET_CHARS and cap.get("text", "").rstrip().endswith((".", "!", "?", "…")):
            flush()
        elif size >= MAX_CHARS:
            flush()
    flush()
    return blocks


def segment_text(text: str) -> list[Block]:
    """Group paragraphs into blocks; anchor = index of the first paragraph."""
    paragraphs = [p.strip() for p in text.split("\n\n") if p.strip()]
    if not paragraphs:
        paragraphs = [text.strip()] if text.strip() else []
    blocks: list[Block] = []
    buf: list[str] = []
    first_p = 0
    size = 0
    for i, p in enumerate(paragraphs):
        if not buf:
            first_p = i
        buf.append(p)
        size += len(p)
        if size >= TARGET_CHARS:
            blocks.append(Block(idx=len(blocks), text="\n\n".join(buf), anchor=f"p{first_p}"))
            buf, size = [], 0
    if buf:
        blocks.append(Block(idx=len(blocks), text="\n\n".join(buf), anchor=f"p{first_p}"))
    return blocks
