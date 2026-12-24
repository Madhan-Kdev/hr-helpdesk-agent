"""Comprehensive unit & API tests for Stage 6.2 audio duration parsers."""

from __future__ import annotations

import io
import math
import struct
import wave
from unittest.mock import patch

from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import app
from app.voice.audio_validator import (
    extract_audio_duration_seconds,
    validate_audio_content,
)
from app.voice.service import VoiceService, get_voice_service

_ALLOWED_TYPES = [
    "audio/wav",
    "audio/flac",
    "audio/ogg",
    "audio/mp4",
    "audio/m4a",
    "audio/webm",
    "audio/mpeg",
    "audio/mp3",
]


# ---------------------------------------------------------------------------
# Synthetic binary fixture builders
# ---------------------------------------------------------------------------
def _make_wav(duration_s: float, sample_rate: int = 8000) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(b"\x00\x00" * int(duration_s * sample_rate))
    return buf.getvalue()


def _make_flac(sample_rate: int, total_samples: int, *, block_type: int = 0) -> bytes:
    # STREAMINFO is 34 bytes: min_blk(2) + max_blk(2) + min_frm(3) + max_frm(3) + packed(8) + md5(16)
    packed = ((sample_rate & 0xFFFFF) << 44) | (1 << 41) | (15 << 36) | (total_samples & 0xFFFFFFFFF)
    streaminfo = b"\x10\x00\x10\x00" + b"\x00\x00\x00\x00\x00\x00" + packed.to_bytes(8, "big") + (b"\x00" * 16)
    header = bytes([0x80 | (block_type & 0x7F)]) + len(streaminfo).to_bytes(3, "big")
    return b"fLaC" + header + streaminfo


def _make_ogg_page(granule: int, payload: bytes) -> bytes:
    # Minimal OggS page header (27 bytes) + 1-byte segment table (for payload <= 255)
    assert len(payload) <= 255
    hdr = struct.pack(
        "<4sBBQIIIBB",
        b"OggS",
        0,          # version
        0,          # header_type
        granule,    # granule_position
        1,          # serial
        0,          # seq
        0,          # crc
        1,          # page_segments
        len(payload),
    )
    return hdr + payload


def _make_ogg_opus(duration_s: float) -> bytes:
    p1 = _make_ogg_page(0, b"OpusHead\x01\x01\x00\x00\x80\xbb\x00\x00")
    p2 = _make_ogg_page(int(duration_s * 48000), b"OpusTags\x00\x00\x00\x00")
    return p1 + p2


def _make_ogg_vorbis(duration_s: float, sample_rate: int = 44100) -> bytes:
    vorbis_id = b"\x01vorbis" + struct.pack("<IBI", 0, 2, sample_rate) + (b"\x00" * 14)
    p1 = _make_ogg_page(0, vorbis_id)
    p2 = _make_ogg_page(int(duration_s * sample_rate), b"\x03vorbis\x00\x00\x00\x00")
    return p1 + p2


def _make_mp4(timescale: int, duration: int, *, version: int = 0) -> bytes:
    ftyp = struct.pack(">I4s4s", 12, b"ftyp", b"M4A ")
    if version == 0:
        mvhd_body = struct.pack(">B3sIIII", 0, b"\x00\x00\x00", 0, 0, timescale, duration) + (b"\x00" * 80)
    else:
        mvhd_body = struct.pack(">B3sQQIQ", 1, b"\x00\x00\x00", 0, 0, timescale, duration) + (b"\x00" * 80)
    mvhd = struct.pack(">I4s", 8 + len(mvhd_body), b"mvhd") + mvhd_body
    moov = struct.pack(">I4s", 8 + len(mvhd), b"moov") + mvhd
    return ftyp + moov


def _make_webm(duration_ms: float, timecode_scale: int = 1_000_000, *, include_duration: bool = True) -> bytes:
    ebml_header = b"\x1a\x45\xdf\xa3\x84\x42\x86\x81\x01"
    tc_bytes = timecode_scale.to_bytes(4, "big")
    tc_elem = b"\x2a\xd7\xb1" + bytes([0x80 | len(tc_bytes)]) + tc_bytes
    info_body = tc_elem + (b"\x44\x89\x88" + struct.pack(">d", duration_ms) if include_duration else b"")
    info_elem = b"\x15\x49\xa9\x66" + bytes([0x80 | len(info_body)]) + info_body
    seg_elem = b"\x18\x53\x80\x67" + bytes([0x80 | len(info_elem)]) + info_elem
    return ebml_header + seg_elem


def _make_mp3_cbr_128k(duration_s: float, *, with_id3: bool = False) -> bytes:
    # MPEG-1 Layer III, 128 kbps (bitrate_idx=9 -> 0x90), 44.1 kHz
    frame_hdr = bytes([0xFF, 0xFB, 0x90, 0x00])
    total_audio_bytes = int((128_000 / 8) * duration_s)
    audio_payload = frame_hdr + (b"\x00" * max(0, total_audio_bytes - 4))
    if not with_id3:
        return audio_payload
    # 10-byte ID3v2.3 header with synchsafe size = 10
    id3_hdr = b"ID3\x03\x00\x00\x00\x00\x00\x0a" + (b"\x00" * 10)
    return id3_hdr + audio_payload


# ---------------------------------------------------------------------------
# 1. WAV
# ---------------------------------------------------------------------------
def test_wav_duration_parser() -> None:
    assert math.isclose(extract_audio_duration_seconds(_make_wav(12.5), "audio/wav") or 0, 12.5, abs_tol=0.01)
    assert math.isclose(extract_audio_duration_seconds(_make_wav(60.0), "audio/wav") or 0, 60.0, abs_tol=0.01)
    assert (extract_audio_duration_seconds(_make_wav(61.0), "audio/wav") or 0) > 60.0

    # Zero sample rate in WAV fmt chunk -> None
    bad_rate = bytearray(_make_wav(1.0))
    struct.pack_into("<I", bad_rate, 24, 0)
    assert extract_audio_duration_seconds(bytes(bad_rate), "audio/wav") is None

    # Truncated WAV -> None
    assert extract_audio_duration_seconds(b"RIFF\x24\x00\x00\x00WAVEfmt ", "audio/wav") is None


# ---------------------------------------------------------------------------
# 2. FLAC
# ---------------------------------------------------------------------------
def test_flac_duration_parser() -> None:
    valid = _make_flac(44100, 44100 * 15)
    assert math.isclose(extract_audio_duration_seconds(valid, "audio/flac") or 0, 15.0, abs_tol=0.001)

    over = _make_flac(48000, 48000 * 75)
    assert math.isclose(extract_audio_duration_seconds(over, "audio/flac") or 0, 75.0, abs_tol=0.001)

    # Non-STREAMINFO first block -> None
    assert extract_audio_duration_seconds(_make_flac(44100, 44100, block_type=1), "audio/flac") is None
    # Zero sample rate -> None
    assert extract_audio_duration_seconds(_make_flac(0, 44100), "audio/flac") is None
    # Truncated -> None
    assert extract_audio_duration_seconds(b"fLaC\x00\x00\x00\x22", "audio/flac") is None


# ---------------------------------------------------------------------------
# 3. OGG (Opus & Vorbis)
# ---------------------------------------------------------------------------
def test_ogg_duration_parser() -> None:
    opus_10s = _make_ogg_opus(10.0)
    assert math.isclose(extract_audio_duration_seconds(opus_10s, "audio/ogg") or 0, 10.0, abs_tol=0.01)

    vorbis_25s = _make_ogg_vorbis(25.0, sample_rate=44100)
    assert math.isclose(extract_audio_duration_seconds(vorbis_25s, "audio/ogg") or 0, 25.0, abs_tol=0.01)

    opus_65s = _make_ogg_opus(65.0)
    assert (extract_audio_duration_seconds(opus_65s, "audio/ogg") or 0) > 60.0

    # Missing / zero granule -> None
    zero_granule = _make_ogg_page(0, b"OpusHead\x01\x01\x00\x00\x80\xbb\x00\x00")
    assert extract_audio_duration_seconds(zero_granule, "audio/ogg") is None

    # Truncated OGG page -> None
    assert extract_audio_duration_seconds(b"OggS\x00\x02" + b"\x00" * 10, "audio/ogg") is None


# ---------------------------------------------------------------------------
# 4. MP4 / M4A
# ---------------------------------------------------------------------------
def test_mp4_m4a_duration_parser() -> None:
    v0 = _make_mp4(timescale=1000, duration=30500, version=0)
    assert math.isclose(extract_audio_duration_seconds(v0, "audio/mp4") or 0, 30.5, abs_tol=0.001)

    v1 = _make_mp4(timescale=44100, duration=44100 * 45, version=1)
    assert math.isclose(extract_audio_duration_seconds(v1, "audio/m4a") or 0, 45.0, abs_tol=0.001)

    over = _make_mp4(timescale=1000, duration=70000, version=0)
    assert (extract_audio_duration_seconds(over, "audio/m4a") or 0) > 60.0

    # Missing mvhd (ftyp only) -> None
    assert extract_audio_duration_seconds(struct.pack(">I4s4s", 12, b"ftyp", b"M4A "), "audio/mp4") is None
    # Zero timescale -> None
    assert extract_audio_duration_seconds(_make_mp4(timescale=0, duration=1000), "audio/mp4") is None
    # Truncated atom -> None
    assert extract_audio_duration_seconds(struct.pack(">I4s4sI4s", 12, b"ftyp", b"M4A ", 100, b"moov"), "audio/mp4") is None


# ---------------------------------------------------------------------------
# 5. WebM
# ---------------------------------------------------------------------------
def test_webm_duration_parser() -> None:
    valid = _make_webm(18_500.0)
    assert math.isclose(extract_audio_duration_seconds(valid, "audio/webm") or 0, 18.5, abs_tol=0.01)

    over = _make_webm(65_000.0)
    assert (extract_audio_duration_seconds(over, "audio/webm") or 0) > 60.0

    # Missing Duration element -> None
    no_dur = _make_webm(0.0, include_duration=False)
    assert extract_audio_duration_seconds(no_dur, "audio/webm") is None

    # Truncated EBML -> None
    assert extract_audio_duration_seconds(b"\x1a\x45\xdf\xa3\x84", "audio/webm") is None


# ---------------------------------------------------------------------------
# 6. MP3 (CBR MPEG-1 Layer III estimate + ID3v2)
# ---------------------------------------------------------------------------
def test_mp3_duration_parser() -> None:
    cbr_20s = _make_mp3_cbr_128k(20.0, with_id3=False)
    assert math.isclose(extract_audio_duration_seconds(cbr_20s, "audio/mpeg") or 0, 20.0, abs_tol=0.05)

    cbr_id3_15s = _make_mp3_cbr_128k(15.0, with_id3=True)
    assert math.isclose(extract_audio_duration_seconds(cbr_id3_15s, "audio/mp3") or 0, 15.0, abs_tol=0.05)

    cbr_over = _make_mp3_cbr_128k(65.0, with_id3=True)
    assert (extract_audio_duration_seconds(cbr_over, "audio/mpeg") or 0) > 60.0

    # Invalid bitrate index (0xF0 = 15) -> None
    assert extract_audio_duration_seconds(b"\xff\xfb\xf0\x00" + b"\x00" * 64, "audio/mpeg") is None
    # Invalid sample rate index (0x9C -> sample_rate_idx=3) -> None
    assert extract_audio_duration_seconds(b"\xff\xfb\x9c\x00" + b"\x00" * 64, "audio/mpeg") is None
    # Malformed frame header -> None
    assert extract_audio_duration_seconds(b"ID3\x03\x00\x00\x00\x00\x00\x00BAD!", "audio/mpeg") is None

    # Xing VBR header (stereo side_info=32 -> offset 36) -> None
    xing_mp3 = b"\xff\xfb\x90\x00" + (b"\x00" * 32) + b"Xing" + (b"\x00" * 64)
    assert extract_audio_duration_seconds(xing_mp3, "audio/mpeg") is None

    # Info VBR header (mono channel_mode=3 -> 0xC0, side_info=17 -> offset 21) -> None
    info_mp3 = b"\xff\xfb\x90\xc0" + (b"\x00" * 17) + b"Info" + (b"\x00" * 64)
    assert extract_audio_duration_seconds(info_mp3, "audio/mpeg") is None

    # VBRI header (offset 36) -> None
    vbri_mp3 = b"\xff\xfb\x90\x00" + (b"\x00" * 32) + b"VBRI" + (b"\x00" * 64)
    assert extract_audio_duration_seconds(vbri_mp3, "audio/mpeg") is None

    # MPEG-2 Layer III (version_id=2 -> 0xF3) -> None
    mpeg2_mp3 = b"\xff\xf3\x90\x00" + (b"\x00" * 64)
    assert extract_audio_duration_seconds(mpeg2_mp3, "audio/mpeg") is None

    # MPEG-2.5 Layer III (version_id=0 -> 0xE3) -> None
    mpeg25_mp3 = b"\xff\xe3\x90\x00" + (b"\x00" * 64)
    assert extract_audio_duration_seconds(mpeg25_mp3, "audio/mpeg") is None


# ---------------------------------------------------------------------------
# 7. Robustness & Pre-Groq Rejection Across All Formats
# ---------------------------------------------------------------------------
def test_all_over_duration_and_malformed_rejected_before_groq() -> None:
    """Every over-duration or malformed format is rejected before httpx.AsyncClient is invoked."""
    svc = VoiceService(
        Settings(
            GROQ_API_KEY="gsk_test_fake_key_12345",
            VOICE_ENABLED=True,
            VOICE_MAX_AUDIO_BYTES=10 * 1024 * 1024,
            VOICE_MAX_AUDIO_DURATION_SECONDS=60,
        )
    )
    app.dependency_overrides[get_voice_service] = lambda: svc
    try:
        client = TestClient(app)
        rejected_samples = [
            ("over.wav", _make_wav(61.0), "audio/wav"),
            ("over.flac", _make_flac(44100, 44100 * 65), "audio/flac"),
            ("over.ogg", _make_ogg_opus(65.0), "audio/ogg"),
            ("over.m4a", _make_mp4(1000, 65000), "audio/mp4"),
            ("over.webm", _make_webm(65000.0), "audio/webm"),
            ("over.mp3", _make_mp3_cbr_128k(65.0), "audio/mpeg"),
            ("corrupt.flac", b"fLaC\x00\x00\x00\x05", "audio/flac"),
            ("corrupt.ogg", b"OggS\x00\x00\x00", "audio/ogg"),
            ("corrupt.m4a", b"\x00\x00\x00\x0cftypM4A ", "audio/mp4"),
            ("corrupt.webm", b"\x1a\x45\xdf\xa3", "audio/webm"),
            ("corrupt.mp3", b"ID3\x03\x00\x00\x00\x00\x00\x00", "audio/mpeg"),
            ("xing.mp3", b"\xff\xfb\x90\x00" + (b"\x00" * 32) + b"Xing" + (b"\x00" * 64), "audio/mpeg"),
            ("vbri.mp3", b"\xff\xfb\x90\x00" + (b"\x00" * 32) + b"VBRI" + (b"\x00" * 64), "audio/mpeg"),
            ("mpeg2.mp3", b"\xff\xf3\x90\x00" + (b"\x00" * 64), "audio/mpeg"),
            ("mpeg25.mp3", b"\xff\xe3\x90\x00" + (b"\x00" * 64), "audio/mpeg"),
        ]

        with patch("app.voice.providers.stt.groq_stt.httpx.AsyncClient") as mock_http:
            for fname, payload, ctype in rejected_samples:
                resp = client.post(
                    "/api/v1/voice/transcribe",
                    files={"file": (fname, payload, ctype)},
                )
                assert resp.status_code == 400, f"Expected 400 for {fname}, got {resp.status_code}"
            mock_http.assert_not_called()

        # Extension spoofing (valid WAV bytes with .txt extension) -> 415
        res_ext = validate_audio_content(
            audio_bytes=_make_wav(2.0),
            content_type="audio/wav",
            filename="spoof.txt",
            max_audio_bytes=10 * 1024 * 1024,
            allowed_content_types=_ALLOWED_TYPES,
            max_duration_seconds=60,
        )
        assert res_ext.valid is False
        assert res_ext.reason_code == "UNSUPPORTED_FILE_EXTENSION"
    finally:
        app.dependency_overrides.clear()
