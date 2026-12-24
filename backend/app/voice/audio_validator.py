"""Audio input validation (MIME, size, header, and duration) prior to STT."""

from __future__ import annotations

import io
import re
import struct
import wave
from pathlib import Path

from app.voice.schemas import AudioValidationResult

_MIME_TO_EXTENSIONS: dict[str, set[str]] = {
    "audio/wav": {".wav"},
    "audio/wave": {".wav"},
    "audio/x-wav": {".wav"},
    "audio/mpeg": {".mp3", ".mpeg", ".mpga"},
    "audio/mp3": {".mp3"},
    "audio/webm": {".webm"},
    "audio/ogg": {".ogg", ".oga"},
    "audio/mp4": {".mp4", ".m4a"},
    "audio/m4a": {".m4a", ".mp4"},
    "audio/x-m4a": {".m4a"},
    "audio/flac": {".flac"},
}

_DEFAULT_EXTENSION: dict[str, str] = {
    "audio/wav": ".wav",
    "audio/wave": ".wav",
    "audio/x-wav": ".wav",
    "audio/mpeg": ".mp3",
    "audio/mp3": ".mp3",
    "audio/webm": ".webm",
    "audio/ogg": ".ogg",
    "audio/mp4": ".m4a",
    "audio/m4a": ".m4a",
    "audio/x-m4a": ".m4a",
    "audio/flac": ".flac",
}


def sanitize_audio_filename(filename: str | None, content_type: str) -> str:
    """Strip path traversal and return a safe ASCII filename for multipart upload."""
    fallback_ext = _DEFAULT_EXTENSION.get(content_type, ".bin")
    if not filename:
        return f"audio{fallback_ext}"
    base = Path(filename.replace("\\", "/")).name
    cleaned = re.sub(r"[^A-Za-z0-9._-]", "_", base).strip("._")
    if not cleaned:
        return f"audio{fallback_ext}"
    if "." not in cleaned:
        return f"{cleaned}{fallback_ext}"
    return cleaned[:100]


def _matches_magic_bytes(audio_bytes: bytes, content_type: str) -> bool:
    """Verify lightweight container/header magic bytes for supported audio formats."""
    if len(audio_bytes) < 4:
        return False

    if content_type in {"audio/wav", "audio/wave", "audio/x-wav"}:
        return len(audio_bytes) >= 12 and audio_bytes[:4] == b"RIFF" and audio_bytes[8:12] == b"WAVE"

    if content_type == "audio/flac":
        return audio_bytes[:4] == b"fLaC"

    if content_type == "audio/ogg":
        return audio_bytes[:4] == b"OggS"

    if content_type == "audio/webm":
        return audio_bytes[:4] == b"\x1a\x45\xdf\xa3"

    if content_type in {"audio/mp4", "audio/m4a", "audio/x-m4a"}:
        return len(audio_bytes) >= 8 and audio_bytes[4:8] == b"ftyp"

    if content_type in {"audio/mpeg", "audio/mp3"}:
        if audio_bytes[:3] == b"ID3":
            return True
        return audio_bytes[0] == 0xFF and (audio_bytes[1] & 0xE0) == 0xE0

    return False


def _wav_duration(audio_bytes: bytes) -> float | None:
    try:
        with wave.open(io.BytesIO(audio_bytes), "rb") as wav_file:
            rate = wav_file.getframerate()
            frames = wav_file.getnframes()
            if rate <= 0 or frames <= 0:
                return None
            return frames / float(rate)
    except (wave.Error, EOFError, struct.error):
        return None


def _flac_duration(audio_bytes: bytes) -> float | None:
    if len(audio_bytes) < 42 or audio_bytes[:4] != b"fLaC":
        return None
    block_type = audio_bytes[4] & 0x7F
    block_len = int.from_bytes(audio_bytes[5:8], "big")
    if block_type != 0 or block_len < 34 or len(audio_bytes) < 8 + 18:
        return None
    # STREAMINFO bytes 10..17 contain 20-bit sample_rate, 3-bit channels-1, 5-bit bps-1, 36-bit total_samples
    packed = int.from_bytes(audio_bytes[18:26], "big")
    sample_rate = (packed >> 44) & 0xFFFFF
    total_samples = packed & 0xFFFFFFFFF
    if sample_rate <= 0 or total_samples <= 0:
        return None
    return total_samples / float(sample_rate)


def _ogg_duration(audio_bytes: bytes) -> float | None:
    pos = 0
    sample_rate: int | None = None
    last_granule = 0
    total = len(audio_bytes)
    while pos + 27 <= total and audio_bytes[pos : pos + 4] == b"OggS":
        granule = struct.unpack_from("<Q", audio_bytes, pos + 6)[0]
        num_segments = audio_bytes[pos + 26]
        seg_table_end = pos + 27 + num_segments
        if seg_table_end > total:
            return None
        payload_len = sum(audio_bytes[pos + 27 : seg_table_end])
        payload_start = seg_table_end
        payload_end = payload_start + payload_len
        if payload_end > total:
            return None
        if sample_rate is None and payload_len >= 16:
            page_data = audio_bytes[payload_start:payload_end]
            if page_data.startswith(b"\x01vorbis"):
                sample_rate = struct.unpack_from("<I", page_data, 12)[0]
            elif page_data.startswith(b"OpusHead"):
                sample_rate = 48000
        if granule != 0xFFFFFFFFFFFFFFFF and granule > last_granule:
            last_granule = granule
        pos = payload_end

    if not sample_rate or sample_rate <= 0 or last_granule <= 0:
        return None
    return last_granule / float(sample_rate)


def _mp4_duration(audio_bytes: bytes) -> float | None:
    def _scan_boxes(start: int, end: int) -> float | None:
        pos = start
        while pos + 8 <= end:
            size = struct.unpack_from(">I", audio_bytes, pos)[0]
            box_type = audio_bytes[pos + 4 : pos + 8]
            header_len = 8
            if size == 1:
                if pos + 16 > end:
                    return None
                size = struct.unpack_from(">Q", audio_bytes, pos + 8)[0]
                header_len = 16
            elif size == 0:
                size = end - pos
            if size < header_len or pos + size > end:
                return None
            if box_type == b"moov":
                res = _scan_boxes(pos + header_len, pos + size)
                if res is not None:
                    return res
            elif box_type == b"mvhd":
                body = pos + header_len
                if body + 4 > pos + size:
                    return None
                version = audio_bytes[body]
                if version == 0 and body + 20 <= pos + size:
                    timescale, duration = struct.unpack_from(">II", audio_bytes, body + 12)
                    return duration / float(timescale) if timescale > 0 and duration > 0 else None
                if version == 1 and body + 32 <= pos + size:
                    timescale, duration = struct.unpack_from(">IQ", audio_bytes, body + 20)
                    return duration / float(timescale) if timescale > 0 and duration > 0 else None
                return None
            pos += size
        return None

    return _scan_boxes(0, len(audio_bytes))


def _read_ebml_vint(data: bytes, pos: int, *, mask_marker: bool) -> tuple[int, int] | None:
    if pos >= len(data):
        return None
    first = data[pos]
    if first == 0:
        return None
    length = 1
    mask = 0x80
    while length <= 8 and not (first & mask):
        mask >>= 1
        length += 1
    if length > 8 or pos + length > len(data):
        return None
    val = int.from_bytes(data[pos : pos + length], "big")
    if mask_marker:
        val &= ~(mask << (8 * (length - 1)))
    return val, pos + length


def _webm_duration(audio_bytes: bytes) -> float | None:
    timecode_scale = 1_000_000
    duration_val: float | None = None

    def _scan_ebml(start: int, end: int, depth: int = 0) -> None:
        nonlocal timecode_scale, duration_val
        if depth > 4:
            return
        pos = start
        while pos < end and duration_val is None:
            id_res = _read_ebml_vint(audio_bytes, pos, mask_marker=False)
            if id_res is None:
                return
            elem_id, pos_after_id = id_res
            size_res = _read_ebml_vint(audio_bytes, pos_after_id, mask_marker=True)
            if size_res is None:
                return
            elem_size, data_start = size_res
            # Handle unknown-size Segment (all 1s -> huge or masked 0x00ffffffffffffff)
            if elem_id == 0x18538067 and (data_start + elem_size > end):
                _scan_ebml(data_start, end, depth + 1)
                return
            data_end = min(end, data_start + elem_size)
            if elem_id in {0x18538067, 0x1549A966}:  # Segment, Info
                _scan_ebml(data_start, data_end, depth + 1)
            elif elem_id == 0x2AD7B1 and 1 <= elem_size <= 8 and data_end <= end:
                timecode_scale = int.from_bytes(audio_bytes[data_start:data_end], "big")
            elif elem_id == 0x4489 and data_end <= end:
                if elem_size == 4:
                    duration_val = struct.unpack_from(">f", audio_bytes, data_start)[0]
                elif elem_size == 8:
                    duration_val = struct.unpack_from(">d", audio_bytes, data_start)[0]
            pos = data_end

    _scan_ebml(0, len(audio_bytes))
    if duration_val is None or duration_val <= 0 or timecode_scale <= 0:
        return None
    return (duration_val * timecode_scale) / 1_000_000_000.0


def _mp3_duration(audio_bytes: bytes) -> float | None:
    """Estimate duration for MPEG-1 Layer III CBR only; reject VBR and MPEG-2/2.5."""
    pos = 0
    total = len(audio_bytes)
    if total >= 10 and audio_bytes[:3] == b"ID3":
        tag_size = (
            ((audio_bytes[6] & 0x7F) << 21)
            | ((audio_bytes[7] & 0x7F) << 14)
            | ((audio_bytes[8] & 0x7F) << 7)
            | (audio_bytes[9] & 0x7F)
        )
        pos = 10 + tag_size
    if pos + 4 > total:
        return None

    b0, b1, b2, b3 = (
        audio_bytes[pos],
        audio_bytes[pos + 1],
        audio_bytes[pos + 2],
        audio_bytes[pos + 3],
    )
    if b0 != 0xFF or (b1 & 0xE0) != 0xE0:
        return None

    version_id = (b1 >> 3) & 0x03  # 3=MPEG-1, 2=MPEG-2, 0=MPEG-2.5, 1=reserved
    layer = (b1 >> 1) & 0x03       # 1=Layer III
    bitrate_idx = (b2 >> 4) & 0x0F
    sample_rate_idx = (b2 >> 2) & 0x03
    channel_mode = (b3 >> 6) & 0x03  # 3=Mono

    # Only MPEG-1 Layer III with valid bitrate & sample rate is supported
    if version_id != 3 or layer != 1 or bitrate_idx in (0, 15) or sample_rate_idx == 3:
        return None

    # Reject VBR (Xing/Info and VBRI) so inaccurate CBR estimates cannot bypass limits
    side_info_size = 17 if channel_mode == 3 else 32
    xing_offset = pos + 4 + side_info_size
    if xing_offset + 4 <= total and audio_bytes[xing_offset : xing_offset + 4] in (b"Xing", b"Info"):
        return None
    vbri_offset = pos + 4 + 32
    if vbri_offset + 4 <= total and audio_bytes[vbri_offset : vbri_offset + 4] == b"VBRI":
        return None

    mpeg1_l3_bitrates = [0, 32, 40, 48, 56, 64, 80, 96, 112, 128, 160, 192, 224, 256, 320, 0]
    bitrate_bps = mpeg1_l3_bitrates[bitrate_idx] * 1000
    if bitrate_bps <= 0:
        return None

    audio_data_bytes = total - pos
    return (audio_data_bytes * 8.0) / float(bitrate_bps)


def extract_audio_duration_seconds(audio_bytes: bytes, content_type: str) -> float | None:
    """Extract duration in seconds from supported audio headers using stdlib only."""
    if content_type in {"audio/wav", "audio/wave", "audio/x-wav"}:
        return _wav_duration(audio_bytes)
    if content_type == "audio/flac":
        return _flac_duration(audio_bytes)
    if content_type == "audio/ogg":
        return _ogg_duration(audio_bytes)
    if content_type in {"audio/mp4", "audio/m4a", "audio/x-m4a"}:
        return _mp4_duration(audio_bytes)
    if content_type == "audio/webm":
        return _webm_duration(audio_bytes)
    if content_type in {"audio/mpeg", "audio/mp3"}:
        return _mp3_duration(audio_bytes)
    return None


def validate_audio_metadata(
    *,
    content_type: str | None,
    size_bytes: int,
    max_audio_bytes: int,
    allowed_content_types: list[str],
) -> AudioValidationResult:
    """Validate audio MIME type and byte size before forwarding to an STT provider."""
    normalized_ct = (content_type or "").split(";")[0].strip().lower()
    if not normalized_ct:
        return AudioValidationResult(
            valid=False,
            size_bytes=size_bytes,
            reason_code="MISSING_CONTENT_TYPE",
            message="Audio content type is required.",
        )

    allowed = {item.strip().lower() for item in allowed_content_types if item.strip()}
    if normalized_ct not in allowed:
        return AudioValidationResult(
            valid=False,
            content_type=normalized_ct,
            size_bytes=size_bytes,
            reason_code="UNSUPPORTED_AUDIO_FORMAT",
            message=f"Unsupported audio format '{normalized_ct}'.",
        )

    if size_bytes <= 0:
        return AudioValidationResult(
            valid=False,
            content_type=normalized_ct,
            size_bytes=size_bytes,
            reason_code="EMPTY_AUDIO",
            message="Uploaded audio payload is empty.",
        )

    if size_bytes > max_audio_bytes:
        return AudioValidationResult(
            valid=False,
            content_type=normalized_ct,
            size_bytes=size_bytes,
            reason_code="AUDIO_TOO_LARGE",
            message=f"Audio exceeds the maximum allowed size of {max_audio_bytes} bytes.",
        )

    return AudioValidationResult(
        valid=True,
        content_type=normalized_ct,
        size_bytes=size_bytes,
        safe_filename=sanitize_audio_filename(None, normalized_ct),
        reason_code="OK",
        message="",
    )


def validate_audio_content(
    *,
    audio_bytes: bytes,
    content_type: str | None,
    filename: str | None,
    max_audio_bytes: int,
    allowed_content_types: list[str],
    max_duration_seconds: int = 60,
) -> AudioValidationResult:
    """Validate metadata, extension, magic bytes, and audio duration before STT."""
    meta = validate_audio_metadata(
        content_type=content_type,
        size_bytes=len(audio_bytes),
        max_audio_bytes=max_audio_bytes,
        allowed_content_types=allowed_content_types,
    )
    if not meta.valid:
        return meta

    safe_name = sanitize_audio_filename(filename, meta.content_type)
    ext = Path(safe_name).suffix.lower()
    expected_exts = _MIME_TO_EXTENSIONS.get(meta.content_type)
    if filename and ext and expected_exts and ext not in expected_exts:
        return AudioValidationResult(
            valid=False,
            content_type=meta.content_type,
            size_bytes=meta.size_bytes,
            safe_filename=safe_name,
            reason_code="UNSUPPORTED_FILE_EXTENSION",
            message=f"File extension '{ext}' does not match audio content type '{meta.content_type}'.",
        )

    if not _matches_magic_bytes(audio_bytes, meta.content_type):
        return AudioValidationResult(
            valid=False,
            content_type=meta.content_type,
            size_bytes=meta.size_bytes,
            safe_filename=safe_name,
            reason_code="INVALID_AUDIO_CONTENT",
            message="Uploaded file content does not match a valid supported audio format.",
        )

    duration = extract_audio_duration_seconds(audio_bytes, meta.content_type)
    if duration is None or duration <= 0:
        return AudioValidationResult(
            valid=False,
            content_type=meta.content_type,
            size_bytes=meta.size_bytes,
            safe_filename=safe_name,
            reason_code="UNVERIFIABLE_AUDIO_DURATION",
            message="Unable to verify audio duration from the uploaded file metadata.",
        )

    if duration > float(max_duration_seconds):
        return AudioValidationResult(
            valid=False,
            content_type=meta.content_type,
            size_bytes=meta.size_bytes,
            duration_seconds=round(duration, 3),
            safe_filename=safe_name,
            reason_code="AUDIO_DURATION_EXCEEDED",
            message=(
                f"Audio duration exceeds the maximum allowed limit of "
                f"{max_duration_seconds} seconds."
            ),
        )

    return AudioValidationResult(
        valid=True,
        content_type=meta.content_type,
        size_bytes=meta.size_bytes,
        duration_seconds=round(duration, 3),
        safe_filename=safe_name,
        reason_code="OK",
        message="",
    )
