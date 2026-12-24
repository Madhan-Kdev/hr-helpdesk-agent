"""Pydantic schemas for Stage 6.1/6.2 voice capabilities, readiness, validation, and STT."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from app.schemas.chat import SourceCitation


class AudioValidationResult(BaseModel):
    """Result of validating uploaded audio metadata and content prior to STT."""

    valid: bool
    content_type: str = ""
    size_bytes: int = 0
    duration_seconds: float | None = None
    safe_filename: str = "audio"
    reason_code: str = "OK"
    message: str = ""


class STTResult(BaseModel):
    """Internal typed result returned by a Speech-to-Text provider."""

    transcript: str
    provider: str
    model: str
    duration_seconds: float | None = None
    language: str | None = None


class VoiceTranscribeResponse(BaseModel):
    """API response schema for POST /api/v1/voice/transcribe."""

    transcript: str
    provider: str
    model: str
    duration_seconds: float | None = None
    language: str | None = None
    content_type: str
    size_bytes: int


class TTSSynthesisResult(BaseModel):
    """Internal typed result returned by VoiceService.synthesize_speech."""

    audio_bytes: bytes
    provider: str
    model: str
    voice: str
    audio_format: str
    content_type: str
    duration_seconds: float | None = None
    chunk_count: int
    audio_size_bytes: int


class VoiceAudioPayload(BaseModel):
    """Optional TTS audio payload attached to VoiceChatResponse."""

    audio_base64: str | None = None
    audio_status: Literal["generated", "failed", "skipped"]
    audio_error: str | None = None
    provider: str | None = None
    model: str | None = None
    voice: str | None = None
    audio_format: str | None = None
    content_type: str | None = None
    duration_seconds: float | None = None
    chunk_count: int = 0
    audio_size_bytes: int = 0


class VoiceChatResponse(BaseModel):
    """API response schema for POST /api/v1/voice/chat."""

    transcript: str
    answer: str
    sources: list[SourceCitation]
    mode: str
    model: str | None = None
    provider: str
    duration_seconds: float | None = None
    language: str | None = None
    audio: VoiceAudioPayload | None = None


class VoiceCapabilitiesResponse(BaseModel):
    """Non-sensitive voice capability and configuration summary."""

    voice_enabled: bool
    stt_provider: str
    stt_model: str
    stt_configured: bool
    tts_provider: str
    tts_model: str
    tts_voice: str
    tts_configured: bool
    audio_output_format: str
    max_audio_bytes: int
    max_audio_duration_seconds: int
    allowed_content_types: list[str] = Field(default_factory=list)
    transcription_available: bool = False
    synthesis_available: bool = False


class VoiceHealthResponse(BaseModel):
    """Readiness status for configured STT and TTS voice providers."""

    status: Literal["healthy", "disabled", "unhealthy"]
    voice_enabled: bool
    stt_ready: bool
    tts_ready: bool
    message: str
