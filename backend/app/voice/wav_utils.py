"""In-memory PCM WAV validation and multi-chunk assembly using stdlib wave."""

from __future__ import annotations

import io
import struct
import wave

from app.voice.exceptions import VoiceProviderError

_WavParams = tuple[int, int, int]  # (nchannels, sampwidth, framerate)


def validate_and_parse_wav(wav_bytes: bytes) -> tuple[_WavParams, bytes, float | None]:
    """Validate RIFF/WAVE PCM structure and extract parameters, frames, and duration."""
    if not wav_bytes or len(wav_bytes) < 12:
        raise VoiceProviderError(
            "TTS provider returned an empty or truncated WAV response.",
            status_code=502,
            reason_code="TTS_INVALID_WAV",
        )

    if wav_bytes[:4] != b"RIFF" or wav_bytes[8:12] != b"WAVE":
        raise VoiceProviderError(
            "TTS provider returned an invalid WAV container header.",
            status_code=502,
            reason_code="TTS_INVALID_WAV",
        )

    try:
        with wave.open(io.BytesIO(wav_bytes), "rb") as wf:
            comptype = wf.getcomptype()
            nchannels = wf.getnchannels()
            sampwidth = wf.getsampwidth()
            framerate = wf.getframerate()
            nframes = wf.getnframes()

            if comptype != "NONE":
                raise VoiceProviderError(
                    "TTS provider returned an unsupported WAV encoding.",
                    status_code=502,
                    reason_code="TTS_UNSUPPORTED_WAV_ENCODING",
                )
            if nchannels < 1 or sampwidth not in (1, 2, 3, 4) or framerate <= 0 or nframes <= 0:
                raise VoiceProviderError(
                    "TTS provider returned invalid WAV audio parameters.",
                    status_code=502,
                    reason_code="TTS_INVALID_WAV",
                )

            pcm_frames = wf.readframes(nframes)
    except VoiceProviderError:
        raise
    except (wave.Error, EOFError, struct.error) as exc:
        raise VoiceProviderError(
            "TTS provider returned malformed WAV audio data.",
            status_code=502,
            reason_code="TTS_INVALID_WAV",
        ) from exc

    if not pcm_frames:
        raise VoiceProviderError(
            "TTS provider returned a WAV container with no audio data.",
            status_code=502,
            reason_code="TTS_EMPTY_AUDIO",
        )

    duration = round(nframes / float(framerate), 3)
    return (nchannels, sampwidth, framerate), pcm_frames, duration


def assemble_wav_chunks(wav_chunks: list[bytes]) -> tuple[bytes, float | None]:
    """Validate and assemble multiple compatible PCM WAV chunks into one WAV in memory."""
    if not wav_chunks:
        raise VoiceProviderError(
            "No audio chunks were produced for assembly.",
            status_code=502,
            reason_code="TTS_EMPTY_AUDIO",
        )

    if len(wav_chunks) == 1:
        _, _, duration = validate_and_parse_wav(wav_chunks[0])
        return wav_chunks[0], duration

    expected_params: _WavParams | None = None
    pcm_segments: list[bytes] = []

    for chunk in wav_chunks:
        params, pcm_frames, _ = validate_and_parse_wav(chunk)
        if expected_params is None:
            expected_params = params
        elif params != expected_params:
            raise VoiceProviderError(
                "TTS provider returned incompatible audio chunk parameters.",
                status_code=502,
                reason_code="TTS_INCOMPATIBLE_AUDIO",
            )
        pcm_segments.append(pcm_frames)

    assert expected_params is not None
    nchannels, sampwidth, framerate = expected_params
    combined_pcm = b"".join(pcm_segments)

    out_buf = io.BytesIO()
    with wave.open(out_buf, "wb") as out_wf:
        out_wf.setnchannels(nchannels)
        out_wf.setsampwidth(sampwidth)
        out_wf.setframerate(framerate)
        out_wf.writeframes(combined_pcm)

    assembled = out_buf.getvalue()
    _, _, total_duration = validate_and_parse_wav(assembled)
    return assembled, total_duration
