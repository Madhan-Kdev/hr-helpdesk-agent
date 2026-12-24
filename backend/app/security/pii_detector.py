"""Deterministic PII detection and redaction preserving employee IDs (e.g. E102)."""

from __future__ import annotations

import re

from app.security.schemas import PIIDetectionResult, PIIMatch

# Employee IDs like E102 or EMP102 must NEVER be redacted as PII.
_EMPLOYEE_ID_RE = re.compile(r"\b[A-Za-z]{1,4}\d{2,6}\b")

_EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")

# Indian mobile numbers (10 digits starting with 6-9, optional +91 / 91 / 0 prefix)
_IN_PHONE_RE = re.compile(r"(?<!\d)(?:\+91[\s-]?|0)?[6-9]\d{9}(?!\d)")

# International phone numbers with explicit country code (+CC ...)
_INTL_PHONE_RE = re.compile(r"(?<!\w)\+[1-9]\d{0,2}(?:[\s.-]?\d){6,13}(?!\d)")

# Aadhaar-like 12-digit identifier (starts with 2-9, optional spaces/dashes in 4-4-4 groups)
_AADHAAR_RE = re.compile(r"(?<!\d)[2-9]\d{3}[\s-]?\d{4}[\s-]?\d{4}(?!\d)")

# Credit/debit card candidate (13-19 digits with optional spaces/dashes; validated via Luhn)
_CARD_CANDIDATE_RE = re.compile(r"(?<!\d)(?:\d[\s-]?){13,19}(?!\d)")

# SSN-like pattern (XXX-XX-XXXX)
_SSN_RE = re.compile(r"\b\d{3}-\d{2}-\d{4}\b")

# Indian PAN-like pattern (ABCDE1234F)
_PAN_RE = re.compile(r"\b[A-Z]{5}\d{4}[A-Z]\b")

DEFAULT_PII_CATEGORIES = ("EMAIL", "PHONE", "AADHAAR", "CREDIT_CARD", "SSN", "PAN")


def _luhn_valid(number_str: str) -> bool:
    """Validate a digit sequence using the Luhn checksum algorithm."""
    digits = [int(ch) for ch in number_str if ch.isdigit()]
    if not (13 <= len(digits) <= 19):
        return False
    # Reject trivial repeated-digit sequences like 0000... or 1111...
    if len(set(digits)) == 1:
        return False
    checksum = 0
    parity = len(digits) % 2
    for idx, digit in enumerate(digits):
        if idx % 2 == parity:
            digit *= 2
            if digit > 9:
                digit -= 9
        checksum += digit
    return checksum % 10 == 0


def _overlaps_employee_id(text: str, start: int, end: int) -> bool:
    """Return True if the candidate span overlaps an employee ID like E102."""
    for emp_match in _EMPLOYEE_ID_RE.finditer(text):
        if not (end <= emp_match.start() or start >= emp_match.end()):
            return True
    return False


def detect_and_redact_pii(
    text: str,
    *,
    enabled: bool = True,
    categories: tuple[str, ...] = DEFAULT_PII_CATEGORIES,
) -> PIIDetectionResult:
    """Detect supported PII spans and replace them with typed placeholders."""
    if not enabled or not text:
        return PIIDetectionResult(detected=False, redacted_text=text)

    enabled_set = set(categories)
    raw_spans: list[tuple[int, int, str, str]] = []

    if "EMAIL" in enabled_set:
        for m in _EMAIL_RE.finditer(text):
            raw_spans.append((m.start(), m.end(), "EMAIL", "[REDACTED_EMAIL]"))

    if "CREDIT_CARD" in enabled_set:
        for m in _CARD_CANDIDATE_RE.finditer(text):
            if _luhn_valid(m.group(0)) and not _overlaps_employee_id(text, m.start(), m.end()):
                raw_spans.append((m.start(), m.end(), "CREDIT_CARD", "[REDACTED_CARD]"))

    if "AADHAAR" in enabled_set:
        for m in _AADHAAR_RE.finditer(text):
            if not _overlaps_employee_id(text, m.start(), m.end()):
                raw_spans.append((m.start(), m.end(), "AADHAAR", "[REDACTED_AADHAAR]"))

    if "SSN" in enabled_set:
        for m in _SSN_RE.finditer(text):
            raw_spans.append((m.start(), m.end(), "SSN", "[REDACTED_SSN]"))

    if "PAN" in enabled_set:
        for m in _PAN_RE.finditer(text):
            raw_spans.append((m.start(), m.end(), "PAN", "[REDACTED_PAN]"))

    if "PHONE" in enabled_set:
        for regex in (_IN_PHONE_RE, _INTL_PHONE_RE):
            for m in regex.finditer(text):
                if not _overlaps_employee_id(text, m.start(), m.end()):
                    raw_spans.append((m.start(), m.end(), "PHONE", "[REDACTED_PHONE]"))

    if not raw_spans:
        return PIIDetectionResult(detected=False, redacted_text=text)

    # Resolve overlapping spans: prefer earlier start, then longer match.
    raw_spans.sort(key=lambda item: (item[0], -(item[1] - item[0])))
    selected: list[tuple[int, int, str, str]] = []
    last_end = -1
    for start, end, category, placeholder in raw_spans:
        if start >= last_end:
            selected.append((start, end, category, placeholder))
            last_end = end

    # Build redacted text without mutating non-PII segments.
    parts: list[str] = []
    cursor = 0
    matches: list[PIIMatch] = []
    found_categories: list[str] = []
    for start, end, category, placeholder in selected:
        parts.append(text[cursor:start])
        parts.append(placeholder)
        cursor = end
        matches.append(
            PIIMatch(
                category=category,
                placeholder=placeholder,
                start=start,
                end=end,
            )
        )
        if category not in found_categories:
            found_categories.append(category)
    parts.append(text[cursor:])

    return PIIDetectionResult(
        detected=True,
        redacted_text="".join(parts),
        categories=found_categories,
        match_count=len(matches),
        matches=matches,
    )
