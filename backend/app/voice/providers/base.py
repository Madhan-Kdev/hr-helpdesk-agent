"""Abstract provider interfaces for swappable STT and TTS backends."""

from __future__ import annotations

from abc import ABC, abstractmethod

from app.voice.schemas import STTResult


class BaseSTTProvider(ABC):
    """Abstract Speech-to-Text provider contract."""

    provider_name: str
    model_name: str

    @abstractmethod
    def is_configured(self) -> bool:
        """Return True when required credentials and settings are present."""

    @abstractmethod
    def validate_configuration(self) -> tuple[bool, str]:
        """Validate provider configuration without making paid network calls."""

    @abstractmethod
    async def transcribe(
        self,
        audio_bytes: bytes,
        *,
        content_type: str,
        filename: str = "audio.wav",
    ) -> STTResult:
        """Transcribe audio bytes into a structured STTResult."""


class BaseTTSProvider(ABC):
    """Abstract Text-to-Speech provider contract."""

    provider_name: str
    model_name: str
    voice_name: str
    output_format: str

    @abstractmethod
    def is_configured(self) -> bool:
        """Return True when required credentials and settings are present."""

    @abstractmethod
    def validate_configuration(self) -> tuple[bool, str]:
        """Validate provider configuration without making paid network calls."""

    @abstractmethod
    async def synthesize(self, text: str) -> bytes:
        """Synthesize text into browser-playable audio bytes."""
