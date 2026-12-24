"""LangGraph security guardrail nodes for Phase 5."""

from __future__ import annotations

import uuid
from collections.abc import Callable

from app.agents.state import HelpdeskAgentState
from app.core.config import Settings
from app.security.injection_detector import detect_prompt_injection
from app.security.input_validator import validate_input
from app.security.pii_detector import detect_and_redact_pii
from app.security.scope_guard import check_request_scope
from app.security.security_logger import log_security_event
from app.security.service import SecurityService

_INJECTION_BLOCK_MESSAGE = (
    "Your request was blocked because it appears to contain instructions that attempt "
    "to override assistant rules, extract internal configuration, or misuse tools. "
    "Please ask a standard HR or IT helpdesk question."
)


def make_validate_input_node(
    settings: Settings,
) -> Callable[[HelpdeskAgentState], HelpdeskAgentState]:
    """Validate and normalize the incoming question before any downstream processing."""

    def validate_input_node(state: HelpdeskAgentState) -> HelpdeskAgentState:
        corr_id = state.get("correlation_id") or uuid.uuid4().hex[:12]
        raw_question = state.get("question", "")
        result = validate_input(
            raw_question,
            max_length=settings.MAX_QUESTION_LENGTH,
        )
        if not result.valid:
            log_security_event(
                event_type="input_validation_rejected",
                decision="block",
                risk_level="low",
                reason_code=result.reason_code,
                stage="validate_input",
                correlation_id=corr_id,
            )
            return {
                "correlation_id": corr_id,
                "security_blocked": True,
                "security_reason_code": result.reason_code,
                "answer": result.message,
                "mode": "validation_error",
                "model": None,
                "retrieved_chunks": [],
            }

        return {
            "correlation_id": corr_id,
            "question": result.normalized_text,
            "security_blocked": False,
            "security_reason_code": "OK",
        }

    return validate_input_node


def make_detect_injection_node(
    settings: Settings,
) -> Callable[[HelpdeskAgentState], HelpdeskAgentState]:
    """Detect direct prompt injection, secret extraction, and tool manipulation."""

    def detect_prompt_injection_node(state: HelpdeskAgentState) -> HelpdeskAgentState:
        corr_id = state.get("correlation_id") or ""
        question = state.get("question", "")
        result = detect_prompt_injection(
            question,
            enabled=settings.PROMPT_INJECTION_DETECTION_ENABLED,
            threshold=settings.INJECTION_RISK_THRESHOLD,
        )
        if result.detected:
            reason = result.reason_codes[0] if result.reason_codes else "PROMPT_INJECTION"
            log_security_event(
                event_type="prompt_injection_blocked",
                decision="block",
                risk_level=result.risk_level,
                reason_code=reason,
                stage="detect_prompt_injection",
                correlation_id=corr_id,
                metadata={"score": result.score},
            )
            return {
                "security_blocked": True,
                "security_reason_code": reason,
                "answer": _INJECTION_BLOCK_MESSAGE,
                "mode": "security_blocked",
                "model": None,
                "retrieved_chunks": [],
            }
        return {"security_blocked": False}

    return detect_prompt_injection_node


def make_redact_pii_node(
    settings: Settings,
) -> Callable[[HelpdeskAgentState], HelpdeskAgentState]:
    """Detect and redact supported PII before scope check, RAG, MCP, or Groq calls."""

    def detect_and_redact_pii_node(state: HelpdeskAgentState) -> HelpdeskAgentState:
        corr_id = state.get("correlation_id") or ""
        question = state.get("question", "")
        pii = detect_and_redact_pii(
            question,
            enabled=settings.PII_REDACTION_ENABLED,
        )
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
            return {
                "question": pii.redacted_text,
                "pii_redacted": True,
                "pii_categories": pii.categories,
            }
        return {
            "pii_redacted": False,
            "pii_categories": [],
        }

    return detect_and_redact_pii_node


def make_check_scope_node(
    settings: Settings,
) -> Callable[[HelpdeskAgentState], HelpdeskAgentState]:
    """Restrict requests to HR/IT helpdesk domains before RAG/MCP/Groq execution."""

    def check_request_scope_node(state: HelpdeskAgentState) -> HelpdeskAgentState:
        corr_id = state.get("correlation_id") or ""
        question = state.get("question", "")
        scope = check_request_scope(
            question,
            enabled=settings.SCOPE_GUARD_ENABLED,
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
            return {
                "security_blocked": True,
                "scope_classification": scope.classification,
                "security_reason_code": scope.reason_code,
                "answer": scope.message,
                "mode": "out_of_scope",
                "model": None,
                "retrieved_chunks": [],
            }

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
            return {
                "security_blocked": True,
                "scope_classification": scope.classification,
                "security_reason_code": scope.reason_code,
                "answer": scope.message,
                "mode": "clarification",
                "model": None,
                "retrieved_chunks": [],
            }

        return {
            "security_blocked": False,
            "scope_classification": scope.classification,
        }

    return check_request_scope_node


def make_inspect_output_node(
    settings: Settings,
) -> Callable[[HelpdeskAgentState], HelpdeskAgentState]:
    """Inspect generated answers for secrets, stack traces, and unintended PII."""
    security_service = SecurityService(settings)

    def inspect_output_node(state: HelpdeskAgentState) -> HelpdeskAgentState:
        corr_id = state.get("correlation_id") or ""
        answer = state.get("answer", "")
        inspection = security_service.inspect_output(answer, correlation_id=corr_id)

        if inspection.blocked:
            return {
                "answer": inspection.sanitized_text,
                "mode": "security_blocked",
                "model": None,
                "retrieved_chunks": [],
                "security_reason_code": inspection.reason_code,
            }

        if inspection.redacted_categories:
            return {
                "answer": inspection.sanitized_text,
            }

        return {}

    return inspect_output_node
