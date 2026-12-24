"""Isolated unit and API tests for Phase 6 Stage 6.2 Speech-to-Text (Groq Whisper)."""

from __future__ import annotations

import io
import logging
import struct
import wave
from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import app
from app.voice.service import VoiceService, get_voice_service


def _make_wav_bytes(duration_seconds: float, sample_rate: int = 8000) -> bytes:
    """Build a minimal valid PCM WAV in memory with exact duration."""
    num_frames = int(duration_seconds * sample_rate)
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wav_file:
        wav_file.setnchannels(1)
        wav_file.setsampwidth(2)
        wav_file.setframerate(sample_rate)
        wav_file.writeframes(b"\x00\x00" * num_frames)
    return buf.getvalue()


def _make_webm_bytes(duration_ms: float) -> bytes:
    """Build a minimal valid WebM container with EBML + Segment + Info + Duration."""
    duration_elem = b"\x44\x89\x88" + struct.pack(">d", duration_ms)
    timecode_scale_elem = b"\x2a\xd7\xb1\x83" + (1_000_000).to_bytes(3, "big")
    info_body = timecode_scale_elem + duration_elem
    info_elem = b"\x15\x49\xa9\x66" + bytes([0x80 | len(info_body)]) + info_body
    segment_elem = b"\x18\x53\x80\x67" + bytes([0x80 | len(info_elem)]) + info_elem
    ebml_header = b"\x1a\x45\xdf\xa3\x84\x42\x86\x81\x01"
    return ebml_header + segment_elem


_VALID_WAV_BYTES = _make_wav_bytes(1.0)
_VALID_WEBM_BYTES = _make_webm_bytes(2500.0)


def _mock_async_client(
    *,
    response: MagicMock | None = None,
    side_effect: Exception | None = None,
) -> MagicMock:
    client = AsyncMock()
    if side_effect is not None:
        client.post.side_effect = side_effect
    else:
        client.post.return_value = response
    cm = MagicMock()
    cm.__aenter__ = AsyncMock(return_value=client)
    cm.__aexit__ = AsyncMock(return_value=None)
    return cm


def _json_response(status_code: int, payload: object) -> MagicMock:
    resp = MagicMock()
    resp.status_code = status_code
    resp.json.return_value = payload
    return resp


def _enabled_service(
    *,
    api_key: str = "gsk_test_fake_stt_key_12345",
    voice_enabled: bool = True,
    max_audio_bytes: int = 10 * 1024 * 1024,
) -> VoiceService:
    return VoiceService(
        Settings(
            GROQ_API_KEY=api_key,
            VOICE_ENABLED=voice_enabled,
            VOICE_MAX_AUDIO_BYTES=max_audio_bytes,
        )
    )


def test_transcribe_valid_wav_and_webm_and_no_secret_or_transcript_logging(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """1, 2, 15, 16: Valid WAV & WEBM succeed with typed response and no secret/transcript logs."""
    caplog.set_level(logging.DEBUG)
    fake_key = "gsk_secret_stt_key_never_logged"
    sensitive_transcript = "Check leave balance for E102 and email alice@example.com."
    svc = _enabled_service(api_key=fake_key)
    app.dependency_overrides[get_voice_service] = lambda: svc

    try:
        client = TestClient(app)
        mock_resp = _json_response(
            200,
            {"text": sensitive_transcript, "duration": 2.45, "language": "english"},
        )

        with patch("app.voice.providers.stt.groq_stt.httpx.AsyncClient", return_value=_mock_async_client(response=mock_resp)), \
             patch("app.agents.graph.run_helpdesk_agent") as mock_agent, \
             patch("app.mcp.client.EmployeeMCPClient.call_tool") as mock_mcp:
            wav_resp = client.post(
                "/api/v1/voice/transcribe",
                files={"file": ("sample.wav", _VALID_WAV_BYTES, "audio/wav")},
            )
            webm_resp = client.post(
                "/api/v1/voice/transcribe",
                files={"file": ("clip.webm", _VALID_WEBM_BYTES, "audio/webm")},
            )

        assert wav_resp.status_code == 200
        wav_data = wav_resp.json()
        assert wav_data["transcript"] == sensitive_transcript
        assert wav_data["provider"] == "groq"
        assert wav_data["model"] == "whisper-large-v3-turbo"
        assert wav_data["duration_seconds"] == 2.45
        assert wav_data["language"] == "english"
        assert wav_data["content_type"] == "audio/wav"
        assert wav_data["size_bytes"] == len(_VALID_WAV_BYTES)

        assert webm_resp.status_code == 200
        assert webm_resp.json()["content_type"] == "audio/webm"

        # Transcription must NOT invoke LangGraph or MCP
        mock_agent.assert_not_called()
        mock_mcp.assert_not_called()

        # Logs must not leak API key or transcript
        assert fake_key not in caplog.text
        assert sensitive_transcript not in caplog.text
    finally:
        app.dependency_overrides.clear()


def test_transcribe_validation_rejections() -> None:
    """3, 4, 5, 6: Empty, oversized, unsupported MIME, and invalid audio content rejected."""
    svc = _enabled_service(max_audio_bytes=64)
    app.dependency_overrides[get_voice_service] = lambda: svc
    try:
        client = TestClient(app)

        # Empty file
        empty_resp = client.post(
            "/api/v1/voice/transcribe",
            files={"file": ("empty.wav", b"", "audio/wav")},
        )
        assert empty_resp.status_code == 400

        # Oversized file
        big_bytes = _VALID_WAV_BYTES + (b"\x00" * 100)
        big_resp = client.post(
            "/api/v1/voice/transcribe",
            files={"file": ("big.wav", big_bytes, "audio/wav")},
        )
        assert big_resp.status_code == 413

        # Unsupported MIME type
        mime_resp = client.post(
            "/api/v1/voice/transcribe",
            files={"file": ("notes.txt", b"hello", "text/plain")},
        )
        assert mime_resp.status_code == 415

        # Incorrect audio content (plain text claiming audio/wav)
        spoof_resp = client.post(
            "/api/v1/voice/transcribe",
            files={"file": ("fake.wav", b"not a real wav file", "audio/wav")},
        )
        assert spoof_resp.status_code == 400
    finally:
        app.dependency_overrides.clear()


def test_transcribe_disabled_and_missing_key() -> None:
    """7, 8: Missing API key and VOICE_ENABLED=False return safe 503 errors."""
    for svc in (
        _enabled_service(voice_enabled=False),
        _enabled_service(api_key="", voice_enabled=True),
    ):
        app.dependency_overrides[get_voice_service] = lambda s=svc: s
        try:
            client = TestClient(app)
            resp = client.post(
                "/api/v1/voice/transcribe",
                files={"file": ("sample.wav", _VALID_WAV_BYTES, "audio/wav")},
            )
            assert resp.status_code == 503
        finally:
            app.dependency_overrides.clear()


def test_transcribe_provider_error_handling() -> None:
    """9, 10, 11, 12, 13, 14: Auth, rate limit, 5xx, timeout, bad JSON, empty transcript."""
    svc = _enabled_service()
    app.dependency_overrides[get_voice_service] = lambda: svc
    try:
        client = TestClient(app)

        bad_json_resp = MagicMock()
        bad_json_resp.status_code = 200
        bad_json_resp.json.side_effect = ValueError("invalid json")

        cases = [
            (_mock_async_client(response=_json_response(401, {"error": "bad key"})), 502),
            (_mock_async_client(response=_json_response(429, {"error": "rate limit"})), 429),
            (_mock_async_client(response=_json_response(500, {"error": "server err"})), 502),
            (_mock_async_client(side_effect=httpx.ReadTimeout("timeout")), 504),
            (_mock_async_client(response=bad_json_resp), 502),
            (_mock_async_client(response=_json_response(200, {"text": "   "})), 422),
        ]

        for mock_cm, expected_status in cases:
            with patch("app.voice.providers.stt.groq_stt.httpx.AsyncClient", return_value=mock_cm):
                resp = client.post(
                    "/api/v1/voice/transcribe",
                    files={"file": ("sample.wav", _VALID_WAV_BYTES, "audio/wav")},
                )
            assert resp.status_code == expected_status
            assert "gsk_" not in resp.text
    finally:
        app.dependency_overrides.clear()


def test_transcribe_duration_enforcement_before_groq() -> None:
    """Enforce VOICE_MAX_AUDIO_DURATION_SECONDS and reject unverifiable/malformed metadata."""
    svc = VoiceService(
        Settings(
            GROQ_API_KEY="gsk_test_fake_stt_key_12345",
            VOICE_ENABLED=True,
            VOICE_MAX_AUDIO_BYTES=10 * 1024 * 1024,
            VOICE_MAX_AUDIO_DURATION_SECONDS=60,
        )
    )
    app.dependency_overrides[get_voice_service] = lambda: svc
    try:
        client = TestClient(app)
        mock_resp = _json_response(200, {"text": "Valid audio.", "duration": 60.0})

        # 1. Valid below limit (5s) and exactly at limit (60s) succeed
        for wav_bytes in (_make_wav_bytes(5.0), _make_wav_bytes(60.0)):
            with patch(
                "app.voice.providers.stt.groq_stt.httpx.AsyncClient",
                return_value=_mock_async_client(response=mock_resp),
            ):
                resp = client.post(
                    "/api/v1/voice/transcribe",
                    files={"file": ("ok.wav", wav_bytes, "audio/wav")},
                )
            assert resp.status_code == 200

        # 2. Over limit (61s), malformed WAV header, and unverifiable WebM (no Info/Duration)
        over_limit_wav = _make_wav_bytes(61.0)
        malformed_wav = b"RIFF\x24\x00\x00\x00WAVEbad!"
        unverifiable_webm = b"\x1a\x45\xdf\xa3\x9f\x42\x86\x81\x01\x42\xf7\x81"

        with patch("app.voice.providers.stt.groq_stt.httpx.AsyncClient") as mock_http:
            for fname, payload, ctype in (
                ("too_long.wav", over_limit_wav, "audio/wav"),
                ("bad.wav", malformed_wav, "audio/wav"),
                ("nodur.webm", unverifiable_webm, "audio/webm"),
            ):
                resp = client.post(
                    "/api/v1/voice/transcribe",
                    files={"file": (fname, payload, ctype)},
                )
                assert resp.status_code == 400
            mock_http.assert_not_called()
    finally:
        app.dependency_overrides.clear()
