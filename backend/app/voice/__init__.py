"""Voice integration backend foundation (Stage 6.1)."""

from app.voice.exceptions import (
    AudioValidationError,
    VoiceConfigurationError,
    VoiceDisabledError,
    VoiceError,
    VoiceProviderError,
    VoiceStageNotImplementedError,
)
from app.voice.schemas import (
    AudioValidationResult,
    STTResult,
    TTSSynthesisResult,
    VoiceAudioPayload,
    VoiceCapabilitiesResponse,
    VoiceChatResponse,
    VoiceHealthResponse,
    VoiceTranscribeResponse,
)
from app.voice.service import VoiceService, get_voice_service

__all__ = [
    "AudioValidationError",
    "AudioValidationResult",
    "STTResult",
    "TTSSynthesisResult",
    "VoiceAudioPayload",
    "VoiceCapabilitiesResponse",
    "VoiceChatResponse",
    "VoiceConfigurationError",
    "VoiceDisabledError",
    "VoiceError",
    "VoiceHealthResponse",
    "VoiceProviderError",
    "VoiceService",
    "VoiceStageNotImplementedError",
    "VoiceTranscribeResponse",
    "get_voice_service",
]
