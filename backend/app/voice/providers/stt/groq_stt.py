"""Groq Speech-to-Text provider implementation using whisper-large-v3-turbo."""

from __future__ import annotations

import logging

import httpx

from app.voice.exceptions import VoiceConfigurationError, VoiceProviderError
from app.voice.providers.base import BaseSTTProvider
from app.voice.schemas import STTResult

logger = logging.getLogger(__name__)

_PLACEHOLDER_KEYS = {"", "your_groq_api_key_here", "changeme"}


class GroqSTTProvider(BaseSTTProvider):
    """Groq OpenAI-compatible Whisper STT provider."""

    provider_name = "groq"

    def __init__(
        self,
        *,
        api_key: str,
        api_base_url: str,
        model_name: str = "whisper-large-v3-turbo",
        timeout_seconds: float = 30.0,
    ) -> None:
        self._api_key = api_key.strip()
        self.api_base_url = api_base_url.rstrip("/")
        self.model_name = model_name.strip()
        self.timeout_seconds = timeout_seconds

    def is_configured(self) -> bool:
        """Return True when a non-placeholder Groq API key and model are set."""
        return (
            self._api_key.lower() not in _PLACEHOLDER_KEYS
            and bool(self.model_name)
            and bool(self.api_base_url)
        )

    def validate_configuration(self) -> tuple[bool, str]:
        """Validate Groq STT configuration without making external API calls."""
        if self._api_key.lower() in _PLACEHOLDER_KEYS:
            return False, "Groq STT API key is not configured."
        if not self.model_name:
            return False, "Groq STT model is not configured."
        if not self.api_base_url.startswith(("http://", "https://")):
            return False, "Groq API base URL is invalid."
        return True, "Groq STT provider is configured."

    async def transcribe(
        self,
        audio_bytes: bytes,
        *,
        content_type: str,
        filename: str = "audio.wav",
    ) -> STTResult:
        """Transcribe audio bytes via Groq's OpenAI-compatible transcriptions endpoint."""
        is_valid, reason = self.validate_configuration()
        if not is_valid:
            raise VoiceConfigurationError(reason)

        url = f"{self.api_base_url}/audio/transcriptions"
        headers = {"Authorization": f"Bearer {self._api_key}"}
        files = {"file": (filename, audio_bytes, content_type)}
        data = {
            "model": self.model_name,
            "response_format": "verbose_json",
        }

        try:
            async with httpx.AsyncClient(timeout=self.timeout_seconds) as client:
                response = await client.post(url, headers=headers, files=files, data=data)
        except httpx.TimeoutException as exc:
            logger.warning("Groq STT request timed out: %s", type(exc).__name__)
            raise VoiceProviderError(
                "Speech-to-text request timed out. Please try again.",
                status_code=504,
                reason_code="STT_TIMEOUT",
            ) from exc
        except httpx.HTTPError as exc:
            logger.warning("Groq STT network error: %s", type(exc).__name__)
            raise VoiceProviderError(
                "Unable to reach the speech-to-text provider.",
                status_code=502,
                reason_code="STT_NETWORK_ERROR",
            ) from exc

        if response.status_code in (401, 403):
            logger.error("Groq STT authentication failed with status %s", response.status_code)
            raise VoiceProviderError(
                "Speech-to-text provider authentication failed.",
                status_code=502,
                reason_code="STT_AUTH_ERROR",
            )
        if response.status_code == 429:
            logger.warning("Groq STT rate limit hit (429)")
            raise VoiceProviderError(
                "Speech-to-text rate limit exceeded. Please try again shortly.",
                status_code=429,
                reason_code="STT_RATE_LIMIT",
            )
        if response.status_code >= 400:
            logger.warning("Groq STT provider returned HTTP %s", response.status_code)
            raise VoiceProviderError(
                "Speech-to-text provider could not process the audio.",
                status_code=502,
                reason_code="STT_PROVIDER_ERROR",
            )

        try:
            payload = response.json()
        except ValueError as exc:
            logger.warning("Groq STT returned non-JSON response")
            raise VoiceProviderError(
                "Invalid response received from speech-to-text provider.",
                status_code=502,
                reason_code="STT_INVALID_RESPONSE",
            ) from exc

        if not isinstance(payload, dict):
            raise VoiceProviderError(
                "Invalid response structure received from speech-to-text provider.",
                status_code=502,
                reason_code="STT_INVALID_RESPONSE",
            )

        transcript = str(payload.get("text") or "").strip()
        if not transcript:
            raise VoiceProviderError(
                "No speech could be transcribed from the uploaded audio.",
                status_code=422,
                reason_code="EMPTY_TRANSCRIPT",
            )

        raw_duration = payload.get("duration")
        duration_seconds: float | None = None
        if isinstance(raw_duration, (int, float)) and not isinstance(raw_duration, bool):
            duration_seconds = round(float(raw_duration), 3)

        raw_lang = payload.get("language")
        language = str(raw_lang).strip() if isinstance(raw_lang, str) and raw_lang.strip() else None

        return STTResult(
            transcript=transcript,
            provider=self.provider_name,
            model=self.model_name,
            duration_seconds=duration_seconds,
            language=language,
        )
