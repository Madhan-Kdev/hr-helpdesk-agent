"""Voice service orchestration foundation (Stage 6.1)."""

from __future__ import annotations

from app.core.config import Settings, get_settings
from app.voice.audio_validator import validate_audio_content, validate_audio_metadata
from app.voice.exceptions import (
    AudioValidationError,
    VoiceConfigurationError,
    VoiceDisabledError,
)
from app.voice.providers.base import BaseSTTProvider, BaseTTSProvider
from app.voice.providers.stt.groq_stt import GroqSTTProvider
from app.voice.providers.tts.groq_tts import GroqTTSProvider
from app.voice.schemas import (
    AudioValidationResult,
    TTSSynthesisResult,
    VoiceCapabilitiesResponse,
    VoiceHealthResponse,
    VoiceTranscribeResponse,
)
from app.voice.text_chunker import chunk_text_for_tts
from app.voice.wav_utils import assemble_wav_chunks


class VoiceService:
    """Coordinates voice configuration, provider resolution, and audio validation."""

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()

    def build_stt_provider(self) -> BaseSTTProvider:
        """Instantiate the configured STT provider."""
        provider_id = self.settings.VOICE_STT_PROVIDER.strip().lower()
        if provider_id == "groq":
            return GroqSTTProvider(
                api_key=self.settings.GROQ_API_KEY,
                api_base_url=self.settings.GROQ_API_BASE_URL,
                model_name=self.settings.VOICE_STT_MODEL,
                timeout_seconds=self.settings.VOICE_PROVIDER_TIMEOUT_SECONDS,
            )
        raise VoiceConfigurationError(f"Unsupported STT provider: '{provider_id}'.")

    def build_tts_provider(self) -> BaseTTSProvider:
        """Instantiate the configured TTS provider."""
        provider_id = self.settings.VOICE_TTS_PROVIDER.strip().lower()
        if provider_id == "groq":
            api_key = self.settings.VOICE_TTS_API_KEY.strip() or self.settings.GROQ_API_KEY
            return GroqTTSProvider(
                api_key=api_key,
                api_base_url=self.settings.GROQ_API_BASE_URL,
                model_name=self.settings.VOICE_TTS_MODEL,
                voice_name=self.settings.VOICE_TTS_VOICE,
                output_format=self.settings.VOICE_AUDIO_OUTPUT_FORMAT,
                timeout_seconds=self.settings.VOICE_PROVIDER_TIMEOUT_SECONDS,
            )
        raise VoiceConfigurationError(f"Unsupported TTS provider: '{provider_id}'.")

    def validate_audio_input(
        self,
        *,
        content_type: str | None,
        size_bytes: int,
    ) -> AudioValidationResult:
        """Validate uploaded audio metadata using configured limits."""
        allowed = (
            list(self.settings.VOICE_ALLOWED_CONTENT_TYPES)
            if isinstance(self.settings.VOICE_ALLOWED_CONTENT_TYPES, list)
            else [self.settings.VOICE_ALLOWED_CONTENT_TYPES]
        )
        return validate_audio_metadata(
            content_type=content_type,
            size_bytes=size_bytes,
            max_audio_bytes=self.settings.VOICE_MAX_AUDIO_BYTES,
            allowed_content_types=allowed,
        )

    def get_capabilities(self) -> VoiceCapabilitiesResponse:
        """Return non-sensitive voice capabilities and provider configuration flags."""
        stt_configured = False
        tts_configured = False
        try:
            stt_configured = self.build_stt_provider().is_configured()
        except VoiceConfigurationError:
            stt_configured = False

        try:
            tts_configured = self.build_tts_provider().is_configured()
        except VoiceConfigurationError:
            tts_configured = False

        allowed = (
            list(self.settings.VOICE_ALLOWED_CONTENT_TYPES)
            if isinstance(self.settings.VOICE_ALLOWED_CONTENT_TYPES, list)
            else [self.settings.VOICE_ALLOWED_CONTENT_TYPES]
        )

        return VoiceCapabilitiesResponse(
            voice_enabled=self.settings.VOICE_ENABLED,
            stt_provider=self.settings.VOICE_STT_PROVIDER,
            stt_model=self.settings.VOICE_STT_MODEL,
            stt_configured=stt_configured,
            tts_provider=self.settings.VOICE_TTS_PROVIDER,
            tts_model=self.settings.VOICE_TTS_MODEL,
            tts_voice=self.settings.VOICE_TTS_VOICE,
            tts_configured=tts_configured,
            audio_output_format=self.settings.VOICE_AUDIO_OUTPUT_FORMAT,
            max_audio_bytes=self.settings.VOICE_MAX_AUDIO_BYTES,
            max_audio_duration_seconds=self.settings.VOICE_MAX_AUDIO_DURATION_SECONDS,
            allowed_content_types=allowed,
            transcription_available=self.settings.VOICE_ENABLED and stt_configured,
            synthesis_available=self.settings.VOICE_ENABLED and tts_configured,
        )

    def get_health(self) -> VoiceHealthResponse:
        """Evaluate voice readiness without making external paid API calls."""
        if not self.settings.VOICE_ENABLED:
            return VoiceHealthResponse(
                status="disabled",
                voice_enabled=False,
                stt_ready=False,
                tts_ready=False,
                message="Voice integration is disabled by configuration.",
            )

        issues: list[str] = []
        stt_ready = False
        tts_ready = False

        try:
            stt_ok, stt_msg = self.build_stt_provider().validate_configuration()
            stt_ready = stt_ok
            if not stt_ok:
                issues.append(stt_msg)
        except VoiceConfigurationError as exc:
            issues.append(str(exc))

        try:
            tts_ok, tts_msg = self.build_tts_provider().validate_configuration()
            tts_ready = tts_ok
            if not tts_ok:
                issues.append(tts_msg)
        except VoiceConfigurationError as exc:
            issues.append(str(exc))

        if stt_ready and tts_ready:
            return VoiceHealthResponse(
                status="healthy",
                voice_enabled=True,
                stt_ready=True,
                tts_ready=True,
                message="Voice STT and TTS providers are configured and ready.",
            )

        return VoiceHealthResponse(
            status="unhealthy",
            voice_enabled=True,
            stt_ready=stt_ready,
            tts_ready=tts_ready,
            message=" ".join(issues) if issues else "Voice providers are not ready.",
        )

    async def transcribe_audio(
        self,
        *,
        audio_bytes: bytes,
        content_type: str | None,
        filename: str | None = None,
    ) -> VoiceTranscribeResponse:
        """Validate uploaded audio and transcribe it via the configured STT provider."""
        if not self.settings.VOICE_ENABLED:
            raise VoiceDisabledError("Voice integration is disabled by configuration.")

        provider = self.build_stt_provider()
        is_valid, reason = provider.validate_configuration()
        if not is_valid:
            raise VoiceConfigurationError(reason)

        allowed = (
            list(self.settings.VOICE_ALLOWED_CONTENT_TYPES)
            if isinstance(self.settings.VOICE_ALLOWED_CONTENT_TYPES, list)
            else [self.settings.VOICE_ALLOWED_CONTENT_TYPES]
        )
        validation = validate_audio_content(
            audio_bytes=audio_bytes,
            content_type=content_type,
            filename=filename,
            max_audio_bytes=self.settings.VOICE_MAX_AUDIO_BYTES,
            allowed_content_types=allowed,
            max_duration_seconds=self.settings.VOICE_MAX_AUDIO_DURATION_SECONDS,
        )
        if not validation.valid:
            raise AudioValidationError(
                validation.message,
                reason_code=validation.reason_code,
            )

        stt_result = await provider.transcribe(
            audio_bytes,
            content_type=validation.content_type,
            filename=validation.safe_filename,
        )

        return VoiceTranscribeResponse(
            transcript=stt_result.transcript,
            provider=stt_result.provider,
            model=stt_result.model,
            duration_seconds=stt_result.duration_seconds,
            language=stt_result.language,
            content_type=validation.content_type,
            size_bytes=validation.size_bytes,
        )

    async def synthesize_speech(self, text: str) -> TTSSynthesisResult:
        """Validate, chunk, synthesize, and assemble PCM WAV audio for text."""
        if not self.settings.VOICE_ENABLED:
            raise VoiceDisabledError("Voice integration is disabled by configuration.")

        provider = self.build_tts_provider()
        is_valid, reason = provider.validate_configuration()
        if not is_valid:
            raise VoiceConfigurationError(reason)

        if not isinstance(text, str) or not text.strip():
            raise AudioValidationError(
                "Text for speech synthesis must not be empty.",
                reason_code="EMPTY_TTS_TEXT",
            )

        cleaned = text.strip()
        if len(cleaned) > self.settings.VOICE_TTS_MAX_TEXT_CHARACTERS:
            raise AudioValidationError(
                f"Text exceeds maximum TTS length of {self.settings.VOICE_TTS_MAX_TEXT_CHARACTERS} characters.",
                reason_code="TTS_TEXT_TOO_LONG",
            )

        chunks = chunk_text_for_tts(
            cleaned,
            max_chunk_chars=self.settings.VOICE_TTS_MAX_CHUNK_CHARACTERS,
        )
        if len(chunks) > self.settings.VOICE_TTS_MAX_CHUNKS:
            raise AudioValidationError(
                f"Text requires {len(chunks)} chunks, exceeding limit of {self.settings.VOICE_TTS_MAX_CHUNKS}.",
                reason_code="TTS_TOO_MANY_CHUNKS",
            )

        raw_wav_chunks: list[bytes] = []
        for chunk in chunks:
            wav_bytes = await provider.synthesize(chunk)
            raw_wav_chunks.append(wav_bytes)

        assembled_wav, duration_seconds = assemble_wav_chunks(raw_wav_chunks)

        return TTSSynthesisResult(
            audio_bytes=assembled_wav,
            provider=provider.provider_name,
            model=provider.model_name,
            voice=provider.voice_name,
            audio_format=provider.output_format,
            content_type=f"audio/{provider.output_format}",
            duration_seconds=duration_seconds,
            chunk_count=len(chunks),
            audio_size_bytes=len(assembled_wav),
        )


def get_voice_service() -> VoiceService:
    """FastAPI dependency returning a VoiceService bound to current settings."""
    return VoiceService(get_settings())
