"""Output security inspection for secrets, stack traces, and unintended PII."""

from __future__ import annotations

import re

from app.security.pii_detector import detect_and_redact_pii
from app.security.schemas import OutputInspectionResult

_SECRET_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("GROQ_KEY_LEAK", re.compile(r"\bgsk_[A-Za-z0-9_]{12,}\b")),
    ("GENERIC_SK_KEY_LEAK", re.compile(r"\bsk-[A-Za-z0-9_-]{16,}\b")),
    ("DB_URI_LEAK", re.compile(r"\bpostgresql(?:\+\w+)?://[^\s\"']+:[^\s\"']+@", re.IGNORECASE)),
    ("ENV_SECRET_LEAK", re.compile(r"\b(?:GROQ_API_KEY|DATABASE_URL|POSTGRES_PASSWORD)\s*=\s*\S+", re.IGNORECASE)),
    ("STACK_TRACE_LEAK", re.compile(r"Traceback \(most recent call last\):")),
]

_SAFE_BLOCK_MESSAGE = (
    "The generated response was withheld because it triggered an output security check. "
    "Please rephrase your question or contact HR/IT Support directly."
)


def inspect_output(answer: str, *, enabled: bool = True) -> OutputInspectionResult:
    """Inspect generated output for secrets, stack traces, and PII."""
    if not enabled or not answer:
        return OutputInspectionResult(safe=True, sanitized_text=answer)

    for reason_code, pattern in _SECRET_PATTERNS:
        if pattern.search(answer):
            return OutputInspectionResult(
                safe=False,
                sanitized_text=_SAFE_BLOCK_MESSAGE,
                blocked=True,
                reason_code=reason_code,
                message=_SAFE_BLOCK_MESSAGE,
            )

    pii_result = detect_and_redact_pii(answer, enabled=True)
    if pii_result.detected:
        return OutputInspectionResult(
            safe=True,
            sanitized_text=pii_result.redacted_text,
            redacted_categories=pii_result.categories,
            blocked=False,
            reason_code="OUTPUT_PII_REDACTED",
        )

    return OutputInspectionResult(safe=True, sanitized_text=answer)
