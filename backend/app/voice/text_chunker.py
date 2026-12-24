"""Sentence-aware deterministic text chunking for TTS provider input limits."""

from __future__ import annotations

import re

from app.voice.exceptions import AudioValidationError

_SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?。！？])\s+")


def _split_long_segment(segment: str, max_chars: int) -> list[str]:
    """Split an oversized sentence at whitespace boundaries without dropping content."""
    words = segment.split()
    chunks: list[str] = []
    current = ""

    for word in words:
        if len(word) > max_chars:
            if current:
                chunks.append(current)
                current = ""
            # Last resort for a single unbroken token exceeding max_chars
            for idx in range(0, len(word), max_chars):
                part = word[idx : idx + max_chars]
                if len(part) == max_chars:
                    chunks.append(part)
                else:
                    current = part
            continue

        candidate = f"{current} {word}".strip() if current else word
        if len(candidate) <= max_chars:
            current = candidate
        else:
            if current:
                chunks.append(current)
            current = word

    if current:
        chunks.append(current)

    return chunks


def chunk_text_for_tts(text: str, *, max_chunk_chars: int = 200) -> list[str]:
    """Split text into ordered chunks <= max_chunk_chars, preferring sentence boundaries."""
    if max_chunk_chars < 1 or max_chunk_chars > 200:
        raise ValueError("max_chunk_chars must be between 1 and 200.")

    if not isinstance(text, str) or not text.strip():
        raise AudioValidationError(
            "Text for speech synthesis must not be empty.",
            reason_code="EMPTY_TTS_TEXT",
        )

    paragraphs = [p.strip() for p in re.split(r"\n+", text.strip()) if p.strip()]
    sentences: list[str] = []
    for para in paragraphs:
        parts = [s.strip() for s in _SENTENCE_SPLIT_RE.split(para) if s.strip()]
        sentences.extend(parts)

    chunks: list[str] = []
    current = ""

    for sentence in sentences:
        if len(sentence) > max_chunk_chars:
            if current:
                chunks.append(current)
                current = ""
            chunks.extend(_split_long_segment(sentence, max_chunk_chars))
            continue

        candidate = f"{current} {sentence}".strip() if current else sentence
        if len(candidate) <= max_chunk_chars:
            current = candidate
        else:
            if current:
                chunks.append(current)
            current = sentence

    if current:
        chunks.append(current)

    return chunks
