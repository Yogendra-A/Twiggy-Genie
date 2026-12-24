from fastapi import APIRouter, Depends, File, Form, UploadFile
from pydantic import BaseModel

from app.api.deps import get_current_user
from app.config import get_settings
from app.core.exceptions import AppError
from app.db.models import User
from app.services.voice_service import transcribe_audio_bytes

router = APIRouter(prefix="/voice", tags=["voice"])


class VoiceTranscribeResponse(BaseModel):
    text: str
    language: str | None = None
    duration_seconds: float | None = None
    model: str


@router.post("/transcribe", response_model=VoiceTranscribeResponse)
async def transcribe_voice(
    file: UploadFile = File(...),
    language: str | None = Form(default=None),
    duration_seconds: float | None = Form(default=None),
    current_user: User = Depends(get_current_user),
) -> VoiceTranscribeResponse:
    settings = get_settings()
    raw = await file.read(settings.voice_max_upload_bytes + 1)
    if len(raw) > settings.voice_max_upload_bytes:
        raise AppError(
            status_code=413,
            code="VOICE_FILE_TOO_LARGE",
            message=f"Audio upload exceeds maximum size of {settings.voice_max_upload_bytes // (1024 * 1024)} MB.",
        )
    result = await transcribe_audio_bytes(
        user_id=current_user.id,
        audio_bytes=raw,
        filename=file.filename or "recording.webm",
        content_type=file.content_type,
        language=language,
        duration_seconds=duration_seconds,
    )
    return VoiceTranscribeResponse(
        text=result.text,
        language=result.language,
        duration_seconds=result.duration_seconds,
        model=result.model,
    )
