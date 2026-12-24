from collections import defaultdict, deque
from dataclasses import dataclass
import time
from uuid import UUID

import httpx

from app.config import get_settings
from app.core.exceptions import AppError

ALLOWED_AUDIO_MIME_TYPES = frozenset(
    {
        "audio/webm",
        "video/webm",
        "audio/ogg",
        "audio/wav",
        "audio/x-wav",
        "audio/wave",
        "audio/mpeg",
        "audio/mp3",
        "audio/mp4",
        "audio/m4a",
        "audio/x-m4a",
        "audio/flac",
        "audio/x-flac",
    }
)

_VOICE_RATE_BUCKETS: dict[UUID, deque[float]] = defaultdict(deque)


def _check_voice_rate_limit(user_id: UUID) -> None:
    settings = get_settings()
    now = time.monotonic()
    window = settings.voice_rate_limit_window_seconds
    bucket = _VOICE_RATE_BUCKETS[user_id]
    while bucket and now - bucket[0] > window:
        bucket.popleft()
    if len(bucket) >= settings.voice_rate_limit_max_requests:
        raise AppError(
            status_code=429,
            code="VOICE_RATE_LIMITED",
            message="Too many voice transcription requests. Please wait a moment.",
        )
    bucket.append(now)


def detect_audio_format(data: bytes) -> str | None:
    """Validate audio container magic bytes so non-audio files cannot masquerade as audio."""
    if len(data) < 12:
        return None
    if data[:4] == b"\x1a\x45\xdf\xa3":
        return "webm"
    if data[:4] == b"OggS":
        return "ogg"
    if data[:4] == b"RIFF" and data[8:12] == b"WAVE":
        return "wav"
    if data[:4] == b"fLaC":
        return "flac"
    if data[:3] == b"ID3" or (data[0] == 0xFF and (data[1] & 0xE0) == 0xE0):
        return "mp3"
    if data[4:8] == b"ftyp":
        return "m4a"
    return None


@dataclass
class VoiceTranscriptionResult:
    text: str
    language: str | None
    duration_seconds: float | None
    model: str


async def transcribe_audio_bytes(
    *,
    user_id: UUID,
    audio_bytes: bytes,
    filename: str,
    content_type: str | None,
    language: str | None = None,
    duration_seconds: float | None = None,
) -> VoiceTranscriptionResult:
    settings = get_settings()
    _check_voice_rate_limit(user_id)

    if not audio_bytes:
        raise AppError(
            status_code=400,
            code="EMPTY_AUDIO",
            message="Uploaded audio file is empty.",
        )

    if len(audio_bytes) > settings.voice_max_upload_bytes:
        raise AppError(
            status_code=413,
            code="VOICE_FILE_TOO_LARGE",
            message=f"Audio upload exceeds maximum size of {settings.voice_max_upload_bytes // (1024 * 1024)} MB.",
        )

    if duration_seconds is not None:
        if duration_seconds <= 0 or duration_seconds > settings.voice_max_duration_seconds:
            raise AppError(
                status_code=400,
                code="VOICE_DURATION_EXCEEDED",
                message=f"Recording duration must be between 0 and {settings.voice_max_duration_seconds} seconds.",
            )

    base_mime = (content_type or "").split(";")[0].strip().lower()
    if base_mime and base_mime not in ALLOWED_AUDIO_MIME_TYPES:
        raise AppError(
            status_code=400,
            code="UNSUPPORTED_AUDIO_TYPE",
            message=f"Unsupported audio content type: {base_mime}",
        )

    detected_ext = detect_audio_format(audio_bytes)
    if detected_ext is None:
        raise AppError(
            status_code=400,
            code="INVALID_AUDIO_FORMAT",
            message="File does not contain a valid supported audio header (webm, ogg, wav, mp3, m4a, flac).",
        )

    if not settings.groq_api_key:
        raise AppError(
            status_code=503,
            code="VOICE_PROVIDER_UNAVAILABLE",
            message="Voice transcription provider is not configured.",
        )

    safe_filename = f"recording.{detected_ext}"
    form_data: dict[str, str] = {
        "model": settings.groq_whisper_model,
        "response_format": "verbose_json",
        "prompt": "Hinglish, Hindi, and English food ordering: paneer, dosa, biryani, spicy, veg, jain, ₹, confirm.",
    }
    if language and language.lower() in {"en", "hi"}:
        form_data["language"] = language.lower()

    files = {
        "file": (
            safe_filename,
            audio_bytes,
            base_mime or f"audio/{detected_ext}",
        )
    }

    try:
        async with httpx.AsyncClient(timeout=settings.voice_timeout_seconds) as client:
            resp = await client.post(
                "https://api.groq.com/openai/v1/audio/transcriptions",
                headers={"Authorization": f"Bearer {settings.groq_api_key}"},
                data=form_data,
                files=files,
            )
    except httpx.TimeoutException as exc:
        raise AppError(
            status_code=504,
            code="VOICE_PROVIDER_TIMEOUT",
            message="Voice transcription timed out. Please try again.",
        ) from exc
    except httpx.HTTPError as exc:
        raise AppError(
            status_code=502,
            code="VOICE_TRANSCRIPTION_FAILED",
            message="Unable to reach voice transcription provider.",
        ) from exc

    if resp.status_code >= 400:
        raise AppError(
            status_code=502,
            code="VOICE_TRANSCRIPTION_FAILED",
            message=f"Voice transcription provider returned HTTP {resp.status_code}.",
        )

    payload = resp.json()
    text = str(payload.get("text", "")).strip()
    if not text:
        raise AppError(
            status_code=422,
            code="EMPTY_TRANSCRIPTION",
            message="No speech could be recognized from the recording.",
        )

    return VoiceTranscriptionResult(
        text=text,
        language=payload.get("language"),
        duration_seconds=payload.get("duration") or duration_seconds,
        model=settings.groq_whisper_model,
    )
