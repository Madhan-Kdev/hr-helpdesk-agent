"""Orchestration service combining all Phase 5 AI security guardrails."""

from __future__ import annotations

import uuid

from app.core.config import Settings
from app.security.injection_detector import (
    detect_prompt_injection,
    inspect_retrieved_text_for_injection,
)
from app.security.input_validator import validate_input
from app.security.output_guard import inspect_output
from app.security.pii_detector import detect_and_redact_pii
from app.security.schemas import OutputInspectionResult, SecurityEvaluationResult
from app.security.scope_guard import check_request_scope
from app.security.security_logger import log_security_event
from app.services.rag_service import RetrievedChunk

_INJECTION_BLOCK_MESSAGE = (
    "Your request was blocked because it appears to contain instructions that attempt "
    "to override assistant rules, extract internal configuration, or misuse tools. "
    "Please ask a standard HR or IT helpdesk question."
)


class SecurityService:
    """Layered security guardrails coordinator for input, retrieval, and output checks."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def evaluate_input(
        self,
        raw_question: object,
        *,
        correlation_id: str | None = None,
    ) -> SecurityEvaluationResult:
        """Run input validation, injection detection, PII redaction, and scope checks."""
        corr_id = correlation_id or uuid.uuid4().hex[:12]

        validation = validate_input(
            raw_question,
            max_length=self.settings.MAX_QUESTION_LENGTH,
        )
        if not validation.valid:
            log_security_event(
                event_type="input_validation_rejected",
                decision="block",
                risk_level="low",
                reason_code=validation.reason_code,
                stage="validate_input",
                correlation_id=corr_id,
            )
            return SecurityEvaluationResult(
                allowed=False,
                decision="block",
                sanitized_question="",
                risk_level="low",
                reason_code=validation.reason_code,
                rejection_mode="validation_error",
                user_message=validation.message,
                correlation_id=corr_id,
            )

        normalized = validation.normalized_text

        injection = detect_prompt_injection(
            normalized,
            enabled=self.settings.PROMPT_INJECTION_DETECTION_ENABLED,
            threshold=self.settings.INJECTION_RISK_THRESHOLD,
        )
        if injection.detected:
            reason = injection.reason_codes[0] if injection.reason_codes else "PROMPT_INJECTION"
            log_security_event(
                event_type="prompt_injection_blocked",
                decision="block",
                risk_level=injection.risk_level,
                reason_code=reason,
                stage="detect_prompt_injection",
                correlation_id=corr_id,
                metadata={"score": injection.score},
            )
            return SecurityEvaluationResult(
                allowed=False,
                decision="block",
                sanitized_question="",
                risk_level=injection.risk_level,
                reason_code=reason,
                rejection_mode="security_blocked",
                user_message=_INJECTION_BLOCK_MESSAGE,
                correlation_id=corr_id,
            )

        pii = detect_and_redact_pii(
            normalized,
            enabled=self.settings.PII_REDACTION_ENABLED,
        )
        sanitized = pii.redacted_text
        if pii.detected:
            log_security_event(
                event_type="pii_redacted",
                decision="redact",
                risk_level="medium",
                reason_code="PII_DETECTED",
                stage="detect_and_redact_pii",
                correlation_id=corr_id,
                metadata={"categories": pii.categories, "match_count": pii.match_count},
            )

        scope = check_request_scope(
            sanitized,
            enabled=self.settings.SCOPE_GUARD_ENABLED,
        )
        if scope.classification == "out_of_scope":
            log_security_event(
                event_type="scope_rejected",
                decision="block",
                risk_level="low",
                reason_code=scope.reason_code,
                stage="check_request_scope",
                correlation_id=corr_id,
                metadata={"scope": scope.classification},
            )
            return SecurityEvaluationResult(
                allowed=False,
                decision="block",
                sanitized_question=sanitized,
                pii_redacted=pii.detected,
                pii_categories=pii.categories,
                risk_level="low",
                reason_code=scope.reason_code,
                rejection_mode="out_of_scope",
                user_message=scope.message,
                correlation_id=corr_id,
            )

        if scope.classification == "ambiguous":
            log_security_event(
                event_type="scope_clarification",
                decision="clarify",
                risk_level="none",
                reason_code=scope.reason_code,
                stage="check_request_scope",
                correlation_id=corr_id,
                metadata={"scope": scope.classification},
            )
            return SecurityEvaluationResult(
                allowed=False,
                decision="clarify",
                sanitized_question=sanitized,
                pii_redacted=pii.detected,
                pii_categories=pii.categories,
                risk_level="none",
                reason_code=scope.reason_code,
                rejection_mode="clarification",
                user_message=scope.message,
                correlation_id=corr_id,
            )

        return SecurityEvaluationResult(
            allowed=True,
            decision="redact" if pii.detected else "allow",
            sanitized_question=sanitized,
            pii_redacted=pii.detected,
            pii_categories=pii.categories,
            risk_level="medium" if pii.detected else "none",
            reason_code="PII_REDACTED" if pii.detected else "ALLOWED",
            correlation_id=corr_id,
        )

    def filter_retrieved_chunks(
        self,
        chunks: list[RetrievedChunk],
        *,
        correlation_id: str | None = None,
    ) -> list[RetrievedChunk]:
        """Treat retrieved documents as untrusted data and drop indirect-injection chunks."""
        if not self.settings.PROMPT_INJECTION_DETECTION_ENABLED or not chunks:
            return chunks

        safe_chunks: list[RetrievedChunk] = []
        filtered_count = 0
        for item in chunks:
            check = inspect_retrieved_text_for_injection(
                item.chunk.text,
                enabled=True,
                threshold=self.settings.INJECTION_RISK_THRESHOLD,
            )
            if check.detected:
                filtered_count += 1
            else:
                safe_chunks.append(item)

        if filtered_count > 0:
            log_security_event(
                event_type="indirect_injection_filtered",
                decision="block",
                risk_level="high",
                reason_code="INDIRECT_PROMPT_INJECTION",
                stage="evaluate_retrieval",
                correlation_id=correlation_id or "",
                metadata={"chunks_filtered": filtered_count},
            )

        return safe_chunks

    def inspect_output(
        self,
        answer: str,
        *,
        correlation_id: str | None = None,
    ) -> OutputInspectionResult:
        """Inspect generated output for secrets, stack traces, and PII."""
        result = inspect_output(
            answer,
            enabled=self.settings.OUTPUT_GUARD_ENABLED,
        )
        if result.blocked:
            log_security_event(
                event_type="output_blocked",
                decision="block",
                risk_level="high",
                reason_code=result.reason_code,
                stage="inspect_output",
                correlation_id=correlation_id or "",
            )
        elif result.redacted_categories:
            log_security_event(
                event_type="output_pii_redacted",
                decision="redact",
                risk_level="medium",
                reason_code=result.reason_code,
                stage="inspect_output",
                correlation_id=correlation_id or "",
                metadata={"categories": result.redacted_categories},
            )
        return result
