"""Voice capability, readiness, STT, and LangGraph voice chat endpoints (Stage 6.3)."""

from __future__ import annotations

import base64
import logging

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile, status
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool

from app.agents.graph import run_helpdesk_agent
from app.core.config import Settings, get_settings
from app.mcp.client import EmployeeMCPClient, get_mcp_client
from app.schemas.chat import SourceCitation
from app.security.pii_detector import detect_and_redact_pii
from app.services.rag_service import PolicyRAGService, get_rag_service
from app.voice.exceptions import (
    AudioValidationError,
    VoiceConfigurationError,
    VoiceDisabledError,
    VoiceError,
    VoiceProviderError,
)
from app.voice.schemas import (
    VoiceAudioPayload,
    VoiceCapabilitiesResponse,
    VoiceChatResponse,
    VoiceHealthResponse,
    VoiceTranscribeResponse,
)
from app.voice.service import VoiceService, get_voice_service

logger = logging.getLogger(__name__)
_TTS_SKIPPED_MODES = {"validation_error", "security_blocked", "out_of_scope", "error", "mcp_unavailable"}

router = APIRouter(prefix="/voice", tags=["Voice"])


def _raise_for_voice_error(exc: Exception) -> None:
    """Map voice subsystem exceptions to safe HTTP status codes."""
    if isinstance(exc, (VoiceDisabledError, VoiceConfigurationError)):
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(exc),
        ) from exc
    if isinstance(exc, AudioValidationError):
        if exc.reason_code == "AUDIO_TOO_LARGE":
            http_status = status.HTTP_413_CONTENT_TOO_LARGE
        elif exc.reason_code in {"UNSUPPORTED_AUDIO_FORMAT", "UNSUPPORTED_FILE_EXTENSION"}:
            http_status = status.HTTP_415_UNSUPPORTED_MEDIA_TYPE
        else:
            http_status = status.HTTP_400_BAD_REQUEST
        raise HTTPException(status_code=http_status, detail=str(exc)) from exc
    if isinstance(exc, VoiceProviderError):
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc
    raise exc


@router.get(
    "/capabilities",
    response_model=VoiceCapabilitiesResponse,
    status_code=status.HTTP_200_OK,
    summary="Voice capability and provider configuration summary",
)
def get_voice_capabilities(
    voice_service: VoiceService = Depends(get_voice_service),
) -> VoiceCapabilitiesResponse:
    """Report whether voice is enabled and which providers are configured without secrets."""
    return voice_service.get_capabilities()


@router.get(
    "/health",
    response_model=VoiceHealthResponse,
    status_code=status.HTTP_200_OK,
    summary="Voice provider readiness check",
)
def get_voice_health(
    voice_service: VoiceService = Depends(get_voice_service),
) -> VoiceHealthResponse | JSONResponse:
    """Report STT/TTS provider configuration readiness without calling paid APIs."""
    health = voice_service.get_health()
    if health.status == "unhealthy":
        return JSONResponse(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            content=health.model_dump(),
        )
    return health


@router.post(
    "/transcribe",
    response_model=VoiceTranscribeResponse,
    status_code=status.HTTP_200_OK,
    summary="Transcribe an uploaded audio file to text",
)
async def transcribe_audio_endpoint(
    file: UploadFile = File(...),
    voice_service: VoiceService = Depends(get_voice_service),
) -> VoiceTranscribeResponse:
    """Validate uploaded audio and transcribe it via the configured STT provider."""
    try:
        audio_bytes = await file.read()
        return await voice_service.transcribe_audio(
            audio_bytes=audio_bytes,
            content_type=file.content_type,
            filename=file.filename,
        )
    except Exception as exc:
        _raise_for_voice_error(exc)
        raise  # pragma: no cover


@router.post(
    "/chat",
    response_model=VoiceChatResponse,
    status_code=status.HTTP_200_OK,
    summary="Transcribe spoken audio and process through the LangGraph helpdesk agent",
)
async def voice_chat_endpoint(
    file: UploadFile = File(...),
    conversation_id: str | None = Form(default=None),
    include_audio: bool = Form(default=False),
    voice_service: VoiceService = Depends(get_voice_service),
    rag_service: PolicyRAGService = Depends(get_rag_service),
    mcp_client: EmployeeMCPClient = Depends(get_mcp_client),
    settings: Settings = Depends(get_settings),
) -> VoiceChatResponse | JSONResponse:
    """Validate audio, transcribe via STT, and run the existing LangGraph + Phase 5 guardrails."""
    try:
        audio_bytes = await file.read()
        transcription = await voice_service.transcribe_audio(
            audio_bytes=audio_bytes,
            content_type=file.content_type,
            filename=file.filename,
        )
    except Exception as exc:
        _raise_for_voice_error(exc)
        raise  # pragma: no cover

    result_state = await run_in_threadpool(
        run_helpdesk_agent,
        question=transcription.transcript,
        rag_service=rag_service,
        settings=settings,
        mcp_client=mcp_client,
        conversation_id=conversation_id,
    )

    final_payload = result_state.get("final_response") or {}
    mode = str(final_payload.get("mode", "error"))
    answer = str(final_payload.get("answer", ""))
    sources = [
        SourceCitation(**citation) for citation in final_payload.get("sources", [])
    ]
    model = final_payload.get("model")

    safe_transcript = detect_and_redact_pii(
        transcription.transcript,
        enabled=settings.PII_REDACTION_ENABLED,
    ).redacted_text

    audio_payload: VoiceAudioPayload | None = None
    if include_audio:
        if mode in _TTS_SKIPPED_MODES or not answer.strip():
            audio_payload = VoiceAudioPayload(
                audio_status="skipped",
                audio_error="Audio synthesis skipped for this response mode.",
            )
        else:
            try:
                tts_result = await voice_service.synthesize_speech(answer)
                audio_payload = VoiceAudioPayload(
                    audio_base64=base64.b64encode(tts_result.audio_bytes).decode("ascii"),
                    audio_status="generated",
                    provider=tts_result.provider,
                    model=tts_result.model,
                    voice=tts_result.voice,
                    audio_format=tts_result.audio_format,
                    content_type=tts_result.content_type,
                    duration_seconds=tts_result.duration_seconds,
                    chunk_count=tts_result.chunk_count,
                    audio_size_bytes=tts_result.audio_size_bytes,
                )
            except VoiceError as exc:
                logger.warning("Optional TTS synthesis failed: %s", type(exc).__name__)
                audio_payload = VoiceAudioPayload(
                    audio_status="failed",
                    audio_error="Audio synthesis is temporarily unavailable.",
                )

    response_model = VoiceChatResponse(
        transcript=safe_transcript,
        answer=answer,
        sources=sources,
        mode=mode,
        model=model,
        provider=transcription.provider,
        duration_seconds=transcription.duration_seconds,
        language=transcription.language,
        audio=audio_payload,
    )

    if mode == "validation_error":
        return JSONResponse(
            status_code=status.HTTP_400_BAD_REQUEST,
            content=response_model.model_dump(),
        )
    if mode == "mcp_unavailable":
        return JSONResponse(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            content=response_model.model_dump(),
        )
    if mode == "error":
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content=response_model.model_dump(),
        )

    return response_model
