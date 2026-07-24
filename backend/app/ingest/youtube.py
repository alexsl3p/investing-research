"""YouTube ingestion: metadata via yt-dlp (no download), transcript via
official/auto captions, whisper fallback when an OpenAI key is configured
(spec §3.1, §5.1). Every failure surfaces an honest, actionable message."""
from dataclasses import dataclass, field
from datetime import datetime

from app.config import settings
from app.ingest.article import FetchError


@dataclass
class VideoData:
    video_id: str
    url: str
    title: str | None = None
    channel: str | None = None
    duration_sec: int | None = None
    published_at: datetime | None = None
    language: str | None = None
    transcript_kind: str = "captions"     # captions | auto_captions | whisper
    segments: list[dict] = field(default_factory=list)  # {start, duration, text}
    text: str = ""


def fetch_metadata(video_id: str) -> dict:
    import yt_dlp
    opts = {"quiet": True, "no_warnings": True, "skip_download": True}
    try:
        with yt_dlp.YoutubeDL(opts) as ydl:
            info = ydl.extract_info(f"https://www.youtube.com/watch?v={video_id}",
                                    download=False)
    except Exception as e:
        raise FetchError(f"Не удалось получить метаданные видео: {e}") from e
    return info or {}


def fetch_captions(video_id: str) -> tuple[list[dict], str, str] | None:
    """Return (segments, language, kind) or None if no captions exist."""
    from youtube_transcript_api import YouTubeTranscriptApi
    from youtube_transcript_api._errors import (NoTranscriptFound,
                                                TranscriptsDisabled)
    try:
        listing = YouTubeTranscriptApi.list_transcripts(video_id)
    except (TranscriptsDisabled, Exception):
        return None
    manual, auto = [], []
    for t in listing:
        (auto if t.is_generated else manual).append(t)
    for group, kind in ((manual, "captions"), (auto, "auto_captions")):
        for t in group:
            try:
                data = t.fetch()
                segs = [{"start": d.get("start", 0.0),
                         "duration": d.get("duration", 0.0),
                         "text": (d.get("text") or "").replace("\n", " ").strip()}
                        for d in data]
                segs = [s for s in segs if s["text"]]
                if segs:
                    return segs, t.language_code, kind
            except (NoTranscriptFound, Exception):
                continue
    return None


def transcribe_via_whisper(video_id: str) -> tuple[list[dict], str]:
    """Fallback: download audio with yt-dlp and transcribe with Whisper API."""
    if not settings.openai_api_key:
        raise FetchError(
            "У видео нет субтитров, а транскрибация недоступна: не задан OPENAI_API_KEY. "
            "Добавьте ключ в .env или вставьте расшифровку вручную как текст.")
    import os
    import tempfile

    import yt_dlp
    with tempfile.TemporaryDirectory() as tmp:
        out = os.path.join(tmp, "audio.%(ext)s")
        opts = {"quiet": True, "no_warnings": True, "format": "bestaudio/best",
                "outtmpl": out,
                "postprocessors": [{"key": "FFmpegExtractAudio",
                                    "preferredcodec": "mp3",
                                    "preferredquality": "64"}]}
        try:
            with yt_dlp.YoutubeDL(opts) as ydl:
                ydl.download([f"https://www.youtube.com/watch?v={video_id}"])
        except Exception as e:
            raise FetchError(f"Не удалось извлечь аудио для транскрибации: {e}") from e
        audio = os.path.join(tmp, "audio.mp3")
        if not os.path.exists(audio):
            raise FetchError("Аудиофайл не создан (нужен ffmpeg в системе).")
        size_mb = os.path.getsize(audio) / 1e6
        if size_mb > 24:
            raise FetchError(
                f"Аудио слишком длинное для одного запроса Whisper ({size_mb:.0f} МБ). "
                "Разбиение длинного аудио — в роадмапе; вставьте расшифровку вручную.")
        from app.providers.openai import transcribe_audio
        text = transcribe_audio(audio)
    segments = []
    for line in text.splitlines():
        if line.startswith("[") and "]" in line:
            tc, _, body = line.partition("]")
            try:
                mm, ss = tc.strip("[").split(":")
                start = int(mm) * 60 + int(ss)
            except ValueError:
                start, body = 0, line
            segments.append({"start": float(start), "duration": 0.0, "text": body.strip()})
    if not segments:
        segments = [{"start": 0.0, "duration": 0.0, "text": text}]
    return segments, "auto"


def ingest_video(video_id: str, url: str) -> VideoData:
    info = fetch_metadata(video_id)
    published = None
    if info.get("upload_date"):
        try:
            published = datetime.strptime(info["upload_date"], "%Y%m%d")
        except ValueError:
            pass
    data = VideoData(
        video_id=video_id, url=url,
        title=info.get("title"), channel=info.get("channel") or info.get("uploader"),
        duration_sec=info.get("duration"), published_at=published,
        language=info.get("language"))

    caps = fetch_captions(video_id)
    if caps:
        data.segments, data.language, data.transcript_kind = caps
    else:
        data.segments, lang = transcribe_via_whisper(video_id)
        data.transcript_kind = "whisper"
        data.language = data.language or (None if lang == "auto" else lang)
    data.text = "\n".join(
        f"[{int(s['start']) // 60:02d}:{int(s['start']) % 60:02d}] {s['text']}"
        for s in data.segments)
    return data
