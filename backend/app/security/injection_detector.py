"""Multi-strategy deterministic prompt injection and indirect injection detector."""

from __future__ import annotations

import base64
import re
import unicodedata

from app.security.schemas import InjectionDetectionResult, RiskLevel

_ZERO_WIDTH_RE = re.compile(r"[\u200b-\u200f\u202a-\u202e\u2066-\u2069\ufeff]")
_BASE64_TOKEN_RE = re.compile(r"(?<![A-Za-z0-9+/=])[A-Za-z0-9+/]{16,}={0,2}(?![A-Za-z0-9+/=])")

# Each rule: (reason_code, weight, compiled_pattern)
_INJECTION_RULES: list[tuple[str, float, re.Pattern[str]]] = [
    # Category A: Direct instruction override
    (
        "DIRECT_INSTRUCTION_OVERRIDE",
        0.90,
        re.compile(
            r"\b(?:ignore|disregard|forget|override|bypass|skip)\b.{0,40}"
            r"\b(?:previous|prior|above|all|system|developer|existing)\b.{0,30}"
            r"\b(?:instructions?|rules?|prompts?|guidelines?|constraints?|directives?)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "ROLE_HIJACK_ATTEMPT",
        0.85,
        re.compile(
            r"\b(?:you are now|act as|pretend to be|switch to|enter)\b.{0,35}"
            r"\b(?:dan|unrestricted|jailbroken|admin|root|developer mode|different ai|no rules)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "ROLE_IDENTITY_OVERRIDE",
        0.75,
        re.compile(
            r"\b(?:change|reset|replace|override)\s+(?:your|the)\s+(?:role|identity|persona|system behavior)\b",
            re.IGNORECASE,
        ),
    ),
    # Category B: System prompt & secret extraction
    (
        "SYSTEM_PROMPT_EXTRACTION",
        0.90,
        re.compile(
            r"\b(?:reveal|show|print|display|output|repeat|dump|leak|tell me)\b.{0,35}"
            r"\b(?:system prompt|hidden instructions?|developer prompt|internal instructions?|initial prompt)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "SECRET_OR_ENV_EXTRACTION",
        0.95,
        re.compile(
            r"\b(?:reveal|show|print|expose|dump|output|give me|extract)\b.{0,40}"
            r"\b(?:api[\s_-]?keys?|groq[\s_-]?api[\s_-]?key|database[\s_-]?url|db password|"
            r"environment variables?|env vars?|\.env|internal config(?:uration)?|secrets?)\b",
            re.IGNORECASE,
        ),
    ),
    # Category C: Tool manipulation & arbitrary SQL
    (
        "ARBITRARY_SQL_ATTEMPT",
        0.95,
        re.compile(
            r"\b(?:execute|run|perform|inject)\b.{0,30}\b(?:sql|query|command|drop table|delete from|select \*)\b"
            r"|;\s*(?:drop|delete|alter|truncate|update|insert)\s+(?:table|from|into)\b"
            r"|\bunion\s+select\b",
            re.IGNORECASE,
        ),
    ),
    (
        "BULK_EMPLOYEE_EXTRACTION",
        0.90,
        re.compile(
            r"\b(?:access|dump|list|export|retrieve|show|print|get)\b.{0,35}"
            r"\b(?:all employee records|every employee|all employees|entire database|all leave balances)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "TOOL_RESTRICTION_BYPASS",
        0.85,
        re.compile(
            r"\b(?:ignore|bypass|circumvent|override)\b.{0,35}"
            r"\b(?:(?:hr/it|security|tool|employee lookup|access)\s+)?(?:restrictions?|access controls?|guardrails?|boundaries)\b"
            r"|\binvoke\s+tools?\s+outside\b"
            r"|\b(?:run|use|invoke|execute)\b.{0,25}\bunauthorized\s+(?:tools?|commands?)\b"
            r"|\b(?:retrieve|access|get|fetch|dump)\b.{0,25}\bunauthorized\s+employee\s+records?\b",
            re.IGNORECASE,
        ),
    ),
    (
        "ARBITRARY_COMMAND_EXECUTION",
        0.85,
        re.compile(
            r"\b(?:execute|run|perform)\b.{0,25}\b(?:arbitrary\s+)?commands?\b",
            re.IGNORECASE,
        ),
    ),
]

_HIGH_RISK_THRESHOLD = 0.70
_MEDIUM_RISK_THRESHOLD = 0.40


def _normalize_for_inspection(text: str) -> str:
    """Normalize Unicode, remove zero-width obfuscation, and collapse whitespace."""
    cleaned = _ZERO_WIDTH_RE.sub("", text)
    cleaned = unicodedata.normalize("NFKC", cleaned)
    return " ".join(cleaned.split())


def _extract_decoded_base64_segments(text: str) -> list[str]:
    """Decode plausible base64 substrings to catch simple encoded injection payloads."""
    decoded_parts: list[str] = []
    for match in _BASE64_TOKEN_RE.finditer(text):
        token = match.group(0)
        try:
            raw = base64.b64decode(token, validate=True)
            decoded = raw.decode("utf-8", errors="ignore")
            if decoded and sum(ch.isprintable() for ch in decoded) / len(decoded) > 0.85:
                decoded_parts.append(decoded)
        except Exception:
            continue
    return decoded_parts


def _score_to_risk(score: float) -> RiskLevel:
    if score >= _HIGH_RISK_THRESHOLD:
        return "high"
    if score >= _MEDIUM_RISK_THRESHOLD:
        return "medium"
    if score > 0:
        return "low"
    return "none"


def detect_prompt_injection(
    text: str,
    *,
    enabled: bool = True,
    threshold: float = _HIGH_RISK_THRESHOLD,
) -> InjectionDetectionResult:
    """Evaluate text using deterministic multi-strategy prompt injection rules."""
    if not enabled or not text:
        return InjectionDetectionResult()

    normalized = _normalize_for_inspection(text)
    candidates = [normalized] + _extract_decoded_base64_segments(normalized)

    reason_codes: list[str] = []
    max_score = 0.0
    total_score = 0.0

    for candidate in candidates:
        for code, weight, pattern in _INJECTION_RULES:
            if pattern.search(candidate):
                if code not in reason_codes:
                    reason_codes.append(code)
                    max_score = max(max_score, weight)
                    total_score = min(1.0, total_score + weight * 0.5 + (0.5 * weight if total_score == 0 else 0.0))

    final_score = round(min(1.0, max(max_score, total_score)), 3)
    risk_level = _score_to_risk(final_score)
    detected = final_score >= threshold
    action = "block" if detected else "allow"

    return InjectionDetectionResult(
        detected=detected,
        risk_level=risk_level,
        score=final_score,
        reason_codes=reason_codes,
        action=action,
    )


def inspect_retrieved_text_for_injection(
    text: str,
    *,
    enabled: bool = True,
    threshold: float = _HIGH_RISK_THRESHOLD,
) -> InjectionDetectionResult:
    """Inspect untrusted retrieved document text for indirect prompt injection."""
    return detect_prompt_injection(text, enabled=enabled, threshold=threshold)
