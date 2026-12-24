"""Typed schemas for Phase 5 AI guardrails and security inspection."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

RiskLevel = Literal["none", "low", "medium", "high"]
SecurityDecision = Literal["allow", "redact", "block", "clarify"]
ScopeClassification = Literal["in_scope", "out_of_scope", "ambiguous"]


class InputValidationResult(BaseModel):
    """Result of structural input validation and Unicode/whitespace normalization."""

    valid: bool
    normalized_text: str = ""
    reason_code: str = "OK"
    message: str = ""


class InjectionDetectionResult(BaseModel):
    """Result of multi-strategy prompt injection detection."""

    detected: bool = False
    risk_level: RiskLevel = "none"
    score: float = 0.0
    reason_codes: list[str] = Field(default_factory=list)
    action: SecurityDecision = "allow"


class PIIMatch(BaseModel):
    """Metadata for a single detected PII span (never stores raw PII text)."""

    category: str
    placeholder: str
    start: int
    end: int


class PIIDetectionResult(BaseModel):
    """Result of deterministic PII detection and redaction."""

    detected: bool = False
    redacted_text: str
    categories: list[str] = Field(default_factory=list)
    match_count: int = 0
    matches: list[PIIMatch] = Field(default_factory=list)


class ScopeCheckResult(BaseModel):
    """Result of HR/IT domain scope classification."""

    classification: ScopeClassification
    reason_code: str = "IN_SCOPE"
    message: str = ""


class OutputInspectionResult(BaseModel):
    """Result of output security inspection for secrets, stack traces, and PII."""

    safe: bool = True
    sanitized_text: str
    redacted_categories: list[str] = Field(default_factory=list)
    blocked: bool = False
    reason_code: str = "OUTPUT_SAFE"
    message: str = ""


class SecurityEvaluationResult(BaseModel):
    """Combined pre-workflow security evaluation result."""

    allowed: bool
    decision: SecurityDecision
    sanitized_question: str
    pii_redacted: bool = False
    pii_categories: list[str] = Field(default_factory=list)
    risk_level: RiskLevel = "none"
    reason_code: str = "ALLOWED"
    rejection_mode: str | None = None
    user_message: str = ""
    correlation_id: str = ""
