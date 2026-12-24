"""Comprehensive tests for Phase 6 Stage 6.4 Text-to-Speech, chunking, and WAV assembly."""

from __future__ import annotations

import asyncio
import base64
import io
import logging
import wave
from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings, get_settings
from app.main import app
from app.mcp.client import get_mcp_client
from app.services.rag_service import PolicyChunk, RetrievedChunk, get_rag_service
from app.voice.exceptions import AudioValidationError, VoiceProviderError
from app.voice.providers.tts.groq_tts import GroqTTSProvider
from app.voice.schemas import STTResult
from app.voice.service import VoiceService, get_voice_service
from app.voice.text_chunker import chunk_text_for_tts
from app.voice.wav_utils import assemble_wav_chunks, validate_and_parse_wav


def _make_pcm_wav(
    duration_s: float = 0.5,
    *,
    sample_rate: int = 24000,
    channels: int = 1,
    sampwidth: int = 2,
) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(channels)
        wf.setsampwidth(sampwidth)
        wf.setframerate(sample_rate)
        wf.writeframes(b"\x01\x00" * int(duration_s * sample_rate) * channels)
    return buf.getvalue()


def _mock_async_post(responses: list[MagicMock] | None = None, side_effect: Exception | None = None) -> MagicMock:
    client = AsyncMock()
    if side_effect is not None:
        client.post.side_effect = side_effect
    elif responses is not None:
        client.post.side_effect = responses
    cm = MagicMock()
    cm.__aenter__ = AsyncMock(return_value=client)
    cm.__aexit__ = AsyncMock(return_value=None)
    return cm


def _bytes_response(status_code: int, content: bytes) -> MagicMock:
    resp = MagicMock()
    resp.status_code = status_code
    resp.content = content
    return resp


# ---------------------------------------------------------------------------
# A. GroqTTSProvider tests
# ---------------------------------------------------------------------------
def test_groq_tts_provider_success_and_error_handling() -> None:
    """Verify model/voice/format/auth header, timeouts, 401/429/500, and empty audio."""
    provider = GroqTTSProvider(
        api_key="gsk_test_tts_key_12345",
        api_base_url="https://api.groq.com/openai/v1",
        model_name="canopylabs/orpheus-v1-english",
        voice_name="troy",
        output_format="wav",
    )
    valid_wav = _make_pcm_wav(0.5)

    ok_cm = _mock_async_post(responses=[_bytes_response(200, valid_wav)])
    with patch("app.voice.providers.tts.groq_tts.httpx.AsyncClient", return_value=ok_cm):
        out = asyncio.run(provider.synthesize("Annual leave balance is 12 days."))
    assert out == valid_wav
    call_kwargs = ok_cm.__aenter__.return_value.post.call_args.kwargs
    assert call_kwargs["headers"]["Authorization"] == "Bearer gsk_test_tts_key_12345"
    assert call_kwargs["json"] == {
        "model": "canopylabs/orpheus-v1-english",
        "input": "Annual leave balance is 12 days.",
        "voice": "troy",
        "response_format": "wav",
    }

    # Error cases
    error_cases = [
        (_mock_async_post(side_effect=httpx.ReadTimeout("timeout")), 504),
        (_mock_async_post(responses=[_bytes_response(401, b"unauthorized")]), 502),
        (_mock_async_post(responses=[_bytes_response(429, b"rate limit")]), 429),
        (_mock_async_post(responses=[_bytes_response(500, b"server error")]), 502),
        (_mock_async_post(responses=[_bytes_response(200, b"")]), 502),
    ]
    for cm, expected_status in error_cases:
        with patch("app.voice.providers.tts.groq_tts.httpx.AsyncClient", return_value=cm):
            with pytest.raises(VoiceProviderError) as exc_info:
                asyncio.run(provider.synthesize("Hello world."))
            assert exc_info.value.status_code == expected_status


# ---------------------------------------------------------------------------
# B. Text chunking tests
# ---------------------------------------------------------------------------
def test_sentence_aware_text_chunking() -> None:
    """Under/at/over 200 chars, paragraphs, long sentences, E102, numbers, Unicode, empty."""
    short = "Employee E102 has 12 remaining annual leave days."
    assert chunk_text_for_tts(short) == [short]

    exact_200 = "A" * 200
    assert chunk_text_for_tts(exact_200) == [exact_200]

    multi_para = (
        "Employee E102 has 20 total annual leave days, 8 used days, and 12 remaining days.\n\n"
        "Unused carry-over days must be used by March 31. Contact HR Support for exceptions.\n\n"
        "Unicode punctuation — e.g., ‘carried‑over’ days — is preserved cleanly."
    )
    chunks = chunk_text_for_tts(multi_para, max_chunk_chars=200)
    assert len(chunks) >= 2
    assert all(1 <= len(c) <= 200 for c in chunks)
    # Zero content loss
    assert " ".join(chunks).split() == multi_para.split()
    assert "E102" in " ".join(chunks)
    assert "12" in " ".join(chunks)

    # Very long single sentence without punctuation (> 200 chars)
    long_sentence = " ".join(["policy"] * 60)
    long_chunks = chunk_text_for_tts(long_sentence, max_chunk_chars=200)
    assert all(len(c) <= 200 for c in long_chunks)
    assert " ".join(long_chunks).split() == long_sentence.split()

    for empty in ("", "   \n\t "):
        with pytest.raises(AudioValidationError):
            chunk_text_for_tts(empty)


# ---------------------------------------------------------------------------
# C. WAV validation & assembly tests
# ---------------------------------------------------------------------------
def test_wav_validation_and_multi_chunk_assembly() -> None:
    """Valid PCM, empty/corrupt headers, compatible assembly, incompatible params rejected."""
    w1 = _make_pcm_wav(0.5, sample_rate=24000, channels=1)
    w2 = _make_pcm_wav(0.5, sample_rate=24000, channels=1)

    params, frames, dur = validate_and_parse_wav(w1)
    assert params == (1, 2, 24000)
    assert len(frames) > 0
    assert dur == 0.5

    for bad in (b"", b"NOTRIFF123456", b"RIFF\x24\x00\x00\x00NOPE", b"RIFF\x24\x00\x00\x00WAVE"):
        with pytest.raises(VoiceProviderError):
            validate_and_parse_wav(bad)

    assembled, total_dur = assemble_wav_chunks([w1, w2])
    assert total_dur == 1.0
    with wave.open(io.BytesIO(assembled), "rb") as wf:
        assert wf.getnchannels() == 1
        assert wf.getframerate() == 24000
        assert wf.getnframes() == 24000

    # Incompatible sample rate or channels rejected
    diff_rate = _make_pcm_wav(0.5, sample_rate=16000, channels=1)
    diff_chan = _make_pcm_wav(0.5, sample_rate=24000, channels=2)
    for bad_chunk in (diff_rate, diff_chan):
        with pytest.raises(VoiceProviderError):
            assemble_wav_chunks([w1, bad_chunk])


# ---------------------------------------------------------------------------
# D & E. API & Security tests for /api/v1/voice/chat with include_audio
# ---------------------------------------------------------------------------
def test_voice_chat_include_audio_multi_chunk_fallback_and_security(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """include_audio=false/true, multi-chunk TTS, TTS failure fallback, and output-block skip."""
    caplog.set_level(logging.INFO)
    rag_mock = MagicMock()
    mcp_mock = MagicMock()
    settings = Settings(GROQ_API_KEY="gsk_fake_llm_key_12345", VOICE_ENABLED=True, RAG_MIN_SCORE=0.25)
    voice_svc = VoiceService(Settings(GROQ_API_KEY="gsk_fake_voice_key_12345", VOICE_ENABLED=True))

    app.dependency_overrides[get_settings] = lambda: settings
    app.dependency_overrides[get_voice_service] = lambda: voice_svc
    app.dependency_overrides[get_rag_service] = lambda: rag_mock
    app.dependency_overrides[get_mcp_client] = lambda: mcp_mock

    input_wav = _make_pcm_wav(1.0, sample_rate=8000)
    tts_chunk_wav = _make_pcm_wav(0.4, sample_rate=24000)

    stt_result = STTResult(
        transcript="My email is user@example.com. What is the annual leave carry-over policy?",
        provider="groq",
        model="whisper-large-v3-turbo",
        duration_seconds=1.0,
        language="english",
    )

    long_answer = (
        "Employees may carry over up to 5 unused annual leave days into the next calendar year [1]. "
        "Carried-over leave days must be used by March 31 of the new calendar year. "
        "Any unused balance after March 31 expires automatically unless HR approves an exception."
    )
    rag_mock.retrieve.return_value = [
        RetrievedChunk(
            chunk=PolicyChunk(
                chunk_id="hr_leave_policy.md::1",
                source="hr_leave_policy.md",
                title="HR Annual Leave Policy",
                section="Carry-Over",
                text="Carry over up to 5 days by March 31.",
            ),
            score=0.88,
        )
    ]

    try:
        client = TestClient(app)

        # 1. include_audio=false -> audio is None, TTS never called
        with patch("app.voice.providers.stt.groq_stt.GroqSTTProvider.transcribe", new=AsyncMock(return_value=stt_result)), \
             patch("app.voice.providers.tts.groq_tts.httpx.AsyncClient") as mock_tts_http, \
             patch(
                 "app.agents.nodes.generate_answer.generate_grounded_answer",
                 return_value=(long_answer, "groq", "openai/gpt-oss-120b"),
             ):
            resp_no_audio = client.post(
                "/api/v1/voice/chat",
                files={"file": ("q.wav", input_wav, "audio/wav")},
                data={"include_audio": "false"},
            )
        assert resp_no_audio.status_code == 200
        assert resp_no_audio.json()["audio"] is None
        mock_tts_http.assert_not_called()

        # 2. include_audio=true -> multi-chunk TTS called, base64 WAV returned, only answer sent to TTS
        tts_cm = _mock_async_post(
            responses=[_bytes_response(200, tts_chunk_wav), _bytes_response(200, tts_chunk_wav)]
        )
        with patch("app.voice.providers.stt.groq_stt.GroqSTTProvider.transcribe", new=AsyncMock(return_value=stt_result)), \
             patch("app.voice.providers.tts.groq_tts.httpx.AsyncClient", return_value=tts_cm), \
             patch(
                 "app.agents.nodes.generate_answer.generate_grounded_answer",
                 return_value=(long_answer, "groq", "openai/gpt-oss-120b"),
             ):
            resp_audio = client.post(
                "/api/v1/voice/chat",
                files={"file": ("q.wav", input_wav, "audio/wav")},
                data={"include_audio": "true"},
            )
        assert resp_audio.status_code == 200
        data = resp_audio.json()
        assert data["audio"]["audio_status"] == "generated"
        assert data["audio"]["chunk_count"] == 2
        assert data["audio"]["content_type"] == "audio/wav"
        decoded_wav = base64.b64decode(data["audio"]["audio_base64"])
        _, _, assembled_dur = validate_and_parse_wav(decoded_wav)
        assert assembled_dur == 0.8
        # Verify raw STT transcript/email was never sent to TTS
        sent_inputs = [
            call.kwargs["json"]["input"]
            for call in tts_cm.__aenter__.return_value.post.call_args_list
        ]
        assert all("user@example.com" not in text for text in sent_inputs)

        # 3. TTS failure preserves text answer cleanly
        fail_cm = _mock_async_post(responses=[_bytes_response(500, b"err")])
        with patch("app.voice.providers.stt.groq_stt.GroqSTTProvider.transcribe", new=AsyncMock(return_value=stt_result)), \
             patch("app.voice.providers.tts.groq_tts.httpx.AsyncClient", return_value=fail_cm), \
             patch(
                 "app.agents.nodes.generate_answer.generate_grounded_answer",
                 return_value=(long_answer, "groq", "openai/gpt-oss-120b"),
             ):
            resp_fail = client.post(
                "/api/v1/voice/chat",
                files={"file": ("q.wav", input_wav, "audio/wav")},
                data={"include_audio": "true"},
            )
        assert resp_fail.status_code == 200
        fail_data = resp_fail.json()
        assert fail_data["answer"] == long_answer
        assert fail_data["audio"]["audio_status"] == "failed"
        assert fail_data["audio"]["audio_base64"] is None

        # 4. Output-blocked responses do not generate audio
        with patch("app.voice.providers.stt.groq_stt.GroqSTTProvider.transcribe", new=AsyncMock(return_value=stt_result)), \
             patch("app.voice.providers.tts.groq_tts.httpx.AsyncClient") as mock_tts_http, \
             patch(
                 "app.agents.nodes.generate_answer.generate_grounded_answer",
                 return_value=("Leaked key gsk_secret_token_9999999999", "groq", "openai/gpt-oss-120b"),
             ):
            resp_blocked = client.post(
                "/api/v1/voice/chat",
                files={"file": ("q.wav", input_wav, "audio/wav")},
                data={"include_audio": "true"},
            )
        assert resp_blocked.status_code == 200
        assert resp_blocked.json()["mode"] == "security_blocked"
        assert resp_blocked.json()["audio"]["audio_status"] == "skipped"
        mock_tts_http.assert_not_called()

        # No secrets or raw email logged
        assert "gsk_fake_" not in caplog.text
        assert "user@example.com" not in caplog.text
    finally:
        app.dependency_overrides.clear()
