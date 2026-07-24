"""Universal input detection (spec §3.0): the user pastes anything into one
field; we determine what it is. The user can override via an explicit kind."""
import re
from dataclasses import dataclass, field
from urllib.parse import parse_qs, urlparse

from app.utils import extract_urls

_YT_HOSTS = {"youtube.com", "www.youtube.com", "m.youtube.com", "youtu.be",
             "music.youtube.com", "youtube-nocookie.com"}
_YT_ID_RE = re.compile(r"^[A-Za-z0-9_-]{11}$")


@dataclass
class Detection:
    kind: str                    # video | article | note | youtube_channel
    url: str | None = None
    video_id: str | None = None
    embedded_urls: list[str] = field(default_factory=list)  # links found inside pasted text
    reason: str = ""


def parse_youtube(url: str) -> tuple[str | None, str | None]:
    """Return (video_id, channel_ref). channel_ref set for channel/playlist URLs."""
    p = urlparse(url)
    host = p.netloc.lower()
    if host not in _YT_HOSTS:
        return None, None
    path = p.path
    if host == "youtu.be":
        vid = path.lstrip("/").split("/")[0]
        return (vid if _YT_ID_RE.match(vid) else None), None
    if path == "/watch":
        vid = parse_qs(p.query).get("v", [""])[0]
        return (vid if _YT_ID_RE.match(vid) else None), None
    m = re.match(r"^/(shorts|live|embed|v)/([A-Za-z0-9_-]{11})", path)
    if m:
        return m.group(2), None
    if path.startswith(("/channel/", "/c/", "/user/", "/@")) or path == "/playlist":
        return None, url
    return None, None


def detect_input(raw: str) -> Detection:
    """Classify pasted input: YouTube video / channel, article URL, or raw text."""
    text = raw.strip()
    if not text:
        return Detection(kind="note", reason="empty")

    # a single URL (possibly with trailing punctuation)
    single_url = re.fullmatch(r"<?(https?://\S+)>?[.,)\]]?", text)
    if single_url:
        url = single_url.group(1).rstrip(".,)]>")
        vid, channel = parse_youtube(url)
        if vid:
            return Detection(kind="video", url=url, video_id=vid, reason="youtube video url")
        if channel:
            return Detection(kind="youtube_channel", url=url, reason="youtube channel url")
        return Detection(kind="article", url=url, reason="generic url")

    # raw text; may contain embedded links worth suggesting (spec §3.0 p.4)
    urls = extract_urls(text)
    return Detection(kind="note", embedded_urls=urls[:10],
                     reason="raw text" + (" with embedded urls" if urls else ""))
