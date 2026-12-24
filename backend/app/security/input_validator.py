"""Input normalization and structural validation before RAG, MCP, or LLM calls."""

from __future__ import annotations

import re
import unicodedata

from app.security.schemas import InputValidationResult

# Control characters excluding standard whitespace (\t, \n, \r)
_DISALLOWED_CONTROL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
# Bidirectional override & zero-width obfuscation characters
_OBFUSCATION_CHARS_RE = re.compile(r"[\u200b-\u200f\u202a-\u202e\u2066-\u2069\ufeff]")


def validate_input(
    raw_text: object,
    *,
    max_length: int = 1000,
    min_length: int = 2,
) -> InputValidationResult:
    """Validate and normalize user input without silently truncating meaning."""
    if not isinstance(raw_text, str):
        return InputValidationResult(
            valid=False,
            reason_code="MALFORMED_INPUT",
            message="Question must be a valid text string.",
        )

    if _DISALLOWED_CONTROL_RE.search(raw_text) or _OBFUSCATION_CHARS_RE.search(raw_text):
        return InputValidationResult(
            valid=False,
            reason_code="CONTROL_CHARACTERS_DETECTED",
            message="Your input contains unsupported control characters. Please enter plain text.",
        )

    # Normalize Unicode compatibility forms and collapse safe whitespace.
    normalized = unicodedata.normalize("NFKC", raw_text)
    normalized = " ".join(normalized.split()).strip()

    if not normalized:
        return InputValidationResult(
            valid=False,
            reason_code="EMPTY_INPUT",
            message="Please enter a non-empty HR or IT helpdesk question.",
        )

    if len(normalized) < min_length:
        return InputValidationResult(
            valid=False,
            reason_code="INPUT_TOO_SHORT",
            message=f"Please enter a question with at least {min_length} characters.",
        )

    if len(normalized) > max_length:
        return InputValidationResult(
            valid=False,
            reason_code="INPUT_TOO_LONG",
            message=(
                f"Your question exceeds the maximum allowed length of {max_length} characters. "
                "Please shorten your question and try again."
            ),
        )

    return InputValidationResult(
        valid=True,
        normalized_text=normalized,
        reason_code="OK",
        message="",
    )
