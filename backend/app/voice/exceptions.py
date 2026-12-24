"""Typed exceptions for the backend voice foundation."""

from __future__ import annotations


class VoiceError(Exception):
    """Base exception for voice subsystem failures."""


class VoiceDisabledError(VoiceError):
    """Raised when voice capabilities are requested while VOICE_ENABLED is False."""


class VoiceConfigurationError(VoiceError):
    """Raised when a voice provider is misconfigured or missing credentials."""


class AudioValidationError(VoiceError):
    """Raised when uploaded audio violates size, type, or structural constraints."""

    def __init__(self, message: str, *, reason_code: str = "INVALID_AUDIO") -> None:
        super().__init__(message)
        self.reason_code = reason_code


class VoiceProviderError(VoiceError):
    """Raised when an external STT or TTS provider fails safely."""

    def __init__(
        self,
        message: str,
        *,
        status_code: int = 502,
        reason_code: str = "PROVIDER_ERROR",
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.reason_code = reason_code


class VoiceStageNotImplementedError(VoiceError):
    """Raised for synthesis operations deferred to Stage 6.3+."""
