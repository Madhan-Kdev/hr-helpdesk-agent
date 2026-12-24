"""Unit tests for Phase 6 Stage 6.1 Voice Integration backend foundation."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import app
from app.voice.exceptions import VoiceConfigurationError, VoiceStageNotImplementedError
from app.voice.service import VoiceService, get_voice_service


def test_voice_configuration_defaults_and_custom_loading() -> None:
    """Voice settings load with safe defaults and accept custom overrides."""
    default_settings = Settings(GROQ_API_KEY="")
    assert default_settings.VOICE_ENABLED is False
    assert default_settings.VOICE_STT_PROVIDER == "groq"
    assert default_settings.VOICE_STT_MODEL == "whisper-large-v3-turbo"
    assert default_settings.VOICE_TTS_PROVIDER == "groq"
    assert default_settings.VOICE_TTS_MODEL == "canopylabs/orpheus-v1-english"
    assert default_settings.VOICE_TTS_VOICE == "troy"
    assert default_settings.VOICE_AUDIO_OUTPUT_FORMAT == "wav"
    assert default_settings.VOICE_MAX_AUDIO_BYTES == 10 * 1024 * 1024

    custom = Settings(
        GROQ_API_KEY="gsk_test_custom_123456",
        VOICE_ENABLED=True,
        VOICE_ALLOWED_CONTENT_TYPES="audio/wav, audio/webm",
    )
    assert custom.VOICE_ENABLED is True
    assert custom.VOICE_ALLOWED_CONTENT_TYPES == ["audio/wav", "audio/webm"]


def test_voice_disabled_behavior() -> None:
    """When VOICE_ENABLED is False, health reports 'disabled' without failing."""
    svc = VoiceService(Settings(GROQ_API_KEY="", VOICE_ENABLED=False))
    health = svc.get_health()
    assert health.status == "disabled"
    assert health.voice_enabled is False
    assert health.stt_ready is False
    assert health.tts_ready is False


def test_missing_provider_credentials_and_validation() -> None:
    """Missing keys, invalid URLs, and unsupported providers fail safely."""
    svc_missing = VoiceService(Settings(GROQ_API_KEY="", VOICE_ENABLED=True))
    health = svc_missing.get_health()
    assert health.status == "unhealthy"
    assert health.stt_ready is False
    assert health.tts_ready is False
    assert "not configured" in health.message.lower()

    svc_bad_provider = VoiceService(
        Settings(GROQ_API_KEY="gsk_test_123456", VOICE_ENABLED=True, VOICE_STT_PROVIDER="unknown")
    )
    with pytest.raises(VoiceConfigurationError):
        svc_bad_provider.build_stt_provider()
    bad_health = svc_bad_provider.get_health()
    assert bad_health.status == "unhealthy"
    assert bad_health.stt_ready is False
    assert bad_health.tts_ready is True

    svc_bad_fmt = VoiceService(
        Settings(GROQ_API_KEY="gsk_test_123456", VOICE_ENABLED=True, VOICE_AUDIO_OUTPUT_FORMAT="ogg")
    )
    fmt_health = svc_bad_fmt.get_health()
    assert fmt_health.status == "unhealthy"
    assert fmt_health.tts_ready is False


def test_audio_input_validation_foundation() -> None:
    """Audio metadata validator enforces MIME type, non-empty payload, and size limit."""
    svc = VoiceService(Settings(GROQ_API_KEY="", VOICE_MAX_AUDIO_BYTES=1024))

    assert svc.validate_audio_input(content_type="audio/wav; codecs=1", size_bytes=512).valid is True
    assert svc.validate_audio_input(content_type="", size_bytes=512).reason_code == "MISSING_CONTENT_TYPE"
    assert svc.validate_audio_input(content_type="text/plain", size_bytes=512).reason_code == "UNSUPPORTED_AUDIO_FORMAT"
    assert svc.validate_audio_input(content_type="audio/wav", size_bytes=0).reason_code == "EMPTY_AUDIO"
    assert svc.validate_audio_input(content_type="audio/wav", size_bytes=2048).reason_code == "AUDIO_TOO_LARGE"


def test_stage_6_4_tts_provider_instantiation() -> None:
    """TTS provider is instantiated with configured Orpheus model and troy voice."""
    svc = VoiceService(Settings(GROQ_API_KEY="gsk_test_123456", VOICE_ENABLED=True))
    tts = svc.build_tts_provider()
    assert tts.provider_name == "groq"
    assert tts.model_name == "canopylabs/orpheus-v1-english"
    assert tts.voice_name == "troy"


def test_voice_endpoints_and_no_credential_leakage() -> None:
    """GET /api/v1/voice/capabilities and /health work safely and never leak secrets."""
    fake_secret = "gsk_super_secret_voice_key_99999"

    # 1. Disabled state -> capabilities 200, health 200 (disabled)
    disabled_svc = VoiceService(Settings(GROQ_API_KEY=fake_secret, VOICE_ENABLED=False))
    app.dependency_overrides[get_voice_service] = lambda: disabled_svc
    try:
        client = TestClient(app)
        cap_resp = client.get("/api/v1/voice/capabilities")
        assert cap_resp.status_code == 200
        cap = cap_resp.json()
        assert cap["voice_enabled"] is False
        assert cap["stt_configured"] is True
        assert cap["tts_configured"] is True
        assert cap["transcription_available"] is False
        assert cap["synthesis_available"] is False
        assert fake_secret not in cap_resp.text

        health_resp = client.get("/api/v1/voice/health")
        assert health_resp.status_code == 200
        assert health_resp.json()["status"] == "disabled"
        assert fake_secret not in health_resp.text
    finally:
        app.dependency_overrides.clear()

    # 2. Enabled + valid creds -> health 200 (healthy)
    healthy_svc = VoiceService(Settings(GROQ_API_KEY=fake_secret, VOICE_ENABLED=True))
    app.dependency_overrides[get_voice_service] = lambda: healthy_svc
    try:
        client = TestClient(app)
        health_resp = client.get("/api/v1/voice/health")
        assert health_resp.status_code == 200
        assert health_resp.json()["status"] == "healthy"
        assert fake_secret not in health_resp.text
    finally:
        app.dependency_overrides.clear()

    # 3. Enabled + missing creds -> health 503 (unhealthy)
    unhealthy_svc = VoiceService(Settings(GROQ_API_KEY="", VOICE_ENABLED=True))
    app.dependency_overrides[get_voice_service] = lambda: unhealthy_svc
    try:
        client = TestClient(app)
        health_resp = client.get("/api/v1/voice/health")
        assert health_resp.status_code == 503
        assert health_resp.json()["status"] == "unhealthy"
    finally:
        app.dependency_overrides.clear()


def test_app_registers_voice_routes() -> None:
    """FastAPI application registers /api/v1/voice/capabilities and /api/v1/voice/health."""
    paths = set(app.openapi()["paths"].keys())
    assert "/api/v1/voice/capabilities" in paths
    assert "/api/v1/voice/health" in paths
