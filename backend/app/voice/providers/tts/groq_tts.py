"""Groq Text-to-Speech provider implementation using canopylabs/orpheus-v1-english."""

from __future__ import annotations

import logging

import httpx

from app.voice.exceptions import (
    AudioValidationError,
    VoiceConfigurationError,
    VoiceProviderError,
)
from app.voice.providers.base import BaseTTSProvider
from app.voice.wav_utils import validate_and_parse_wav

logger = logging.getLogger(__name__)

_PLACEHOLDER_KEYS = {"", "your_groq_api_key_here", "changeme"}
_SUPPORTED_FORMATS = {"wav"}
_PROVIDER_MAX_INPUT_CHARS = 200


class GroqTTSProvider(BaseTTSProvider):
    """Groq Orpheus TTS provider."""

    provider_name = "groq"

    def __init__(
        self,
        *,
        api_key: str,
        api_base_url: str,
        model_name: str = "canopylabs/orpheus-v1-english",
        voice_name: str = "troy",
        output_format: str = "wav",
        timeout_seconds: float = 30.0,
    ) -> None:
        self._api_key = api_key.strip()
        self.api_base_url = api_base_url.rstrip("/")
        self.model_name = model_name.strip()
        self.voice_name = voice_name.strip()
        self.output_format = output_format.strip().lower()
        self.timeout_seconds = timeout_seconds

    def is_configured(self) -> bool:
        """Return True when a non-placeholder Groq API key, model, voice, and format are set."""
        return (
            self._api_key.lower() not in _PLACEHOLDER_KEYS
            and bool(self.model_name)
            and bool(self.voice_name)
            and self.output_format in _SUPPORTED_FORMATS
            and bool(self.api_base_url)
        )

    def validate_configuration(self) -> tuple[bool, str]:
        """Validate Groq TTS configuration without making external API calls."""
        if self._api_key.lower() in _PLACEHOLDER_KEYS:
            return False, "Groq TTS API key is not configured."
        if not self.model_name:
            return False, "Groq TTS model is not configured."
        if not self.voice_name:
            return False, "Groq TTS voice is not configured."
        if self.output_format not in _SUPPORTED_FORMATS:
            return False, f"Unsupported Groq TTS output format '{self.output_format}'."
        if not self.api_base_url.startswith(("http://", "https://")):
            return False, "Groq API base URL is invalid."
        return True, "Groq TTS provider is configured."

    async def synthesize(self, text: str) -> bytes:
        """Synthesize a <=200-char text chunk into validated PCM WAV bytes."""
        is_valid, reason = self.validate_configuration()
        if not is_valid:
            raise VoiceConfigurationError(reason)

        cleaned = text.strip() if isinstance(text, str) else ""
        if not cleaned:
            raise AudioValidationError(
                "Text for speech synthesis must not be empty.",
                reason_code="EMPTY_TTS_TEXT",
            )
        if len(cleaned) > _PROVIDER_MAX_INPUT_CHARS:
            raise AudioValidationError(
                f"TTS chunk exceeds provider limit of {_PROVIDER_MAX_INPUT_CHARS} characters.",
                reason_code="TTS_CHUNK_TOO_LONG",
            )

        url = f"{self.api_base_url}/audio/speech"
        headers = {
            "Authorization": f"Bearer {self._api_key}",
            "Content-Type": "application/json",
        }
        payload = {
            "model": self.model_name,
            "input": cleaned,
            "voice": self.voice_name,
            "response_format": self.output_format,
        }

        try:
            async with httpx.AsyncClient(timeout=self.timeout_seconds) as client:
                response = await client.post(url, headers=headers, json=payload)
        except httpx.TimeoutException as exc:
            logger.warning("Groq TTS request timed out: %s", type(exc).__name__)
            raise VoiceProviderError(
                "Text-to-speech request timed out.",
                status_code=504,
                reason_code="TTS_TIMEOUT",
            ) from exc
        except httpx.HTTPError as exc:
            logger.warning("Groq TTS network error: %s", type(exc).__name__)
            raise VoiceProviderError(
                "Unable to reach the text-to-speech provider.",
                status_code=502,
                reason_code="TTS_NETWORK_ERROR",
            ) from exc

        if response.status_code in (401, 403):
            logger.error("Groq TTS authentication failed with status %s", response.status_code)
            raise VoiceProviderError(
                "Text-to-speech provider authentication failed.",
                status_code=502,
                reason_code="TTS_AUTH_ERROR",
            )
        if response.status_code == 429:
            logger.warning("Groq TTS rate limit hit (429)")
            raise VoiceProviderError(
                "Text-to-speech rate limit exceeded.",
                status_code=429,
                reason_code="TTS_RATE_LIMIT",
            )
        if response.status_code >= 400:
            logger.warning("Groq TTS provider returned HTTP %s", response.status_code)
            raise VoiceProviderError(
                "Text-to-speech provider could not synthesize audio.",
                status_code=502,
                reason_code="TTS_PROVIDER_ERROR",
            )

        audio_bytes = response.content
        validate_and_parse_wav(audio_bytes)
        return audio_bytes
