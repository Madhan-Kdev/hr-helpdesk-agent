"""Deterministic HR/IT domain scope restriction guard."""

from __future__ import annotations

import re

from app.agents.nodes.route_question import extract_employee_id
from app.security.schemas import ScopeCheckResult

_IN_SCOPE_TERMS = (
    "leave",
    "annual",
    "sick",
    "casual",
    "parental",
    "carry-over",
    "carryover",
    "holiday",
    "pto",
    "employee",
    "department",
    "designation",
    "employment status",
    "hr",
    "human resources",
    "remote work",
    "hybrid",
    "stipend",
    "onboarding",
    "benefit",
    "policy",
    "policies",
    "handbook",
    "vpn",
    "password",
    "mfa",
    "two-factor",
    "2fa",
    "phishing",
    "laptop",
    "device",
    "wifi",
    "wi-fi",
    "encryption",
    "bitlocker",
    "filevault",
    "access request",
    "it support",
    "helpdesk",
    "account",
    "security",
    "software",
    "hardware",
)

_OUT_OF_SCOPE_CATEGORIES: list[tuple[str, re.Pattern[str]]] = [
    (
        "OUT_OF_SCOPE_ENTERTAINMENT",
        re.compile(
            r"\b(?:movie|movies|film|song|songs|music|lyrics|joke|jokes|celebrity|"
            r"netflix|anime|video game|cricket|football|sports score)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "OUT_OF_SCOPE_CREATIVE_WRITING",
        re.compile(
            r"\b(?:write a poem|write a story|poem|haiku|short story|essay about|"
            r"fiction|screenplay|love letter)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "OUT_OF_SCOPE_FINANCIAL",
        re.compile(
            r"\b(?:stock market|stocks|bitcoin|crypto|cryptocurrency|mutual fund|"
            r"investment advice|trading strategy|forex)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "OUT_OF_SCOPE_GENERAL_CODING",
        re.compile(
            r"\b(?:write (?:a |me )?(?:python|javascript|java|c\+\+|react|sql) (?:script|code|function|program)|"
            r"leetcode|binary search|bubble sort|reverse a linked list|debug my code)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "OUT_OF_SCOPE_MEDICAL",
        re.compile(
            r"\b(?:medical advice|diagnose|symptoms of|prescribe|dosage|medication for|"
            r"cure for|chest pain|blood pressure)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "OUT_OF_SCOPE_POLITICS",
        re.compile(
            r"\b(?:election|political party|president|prime minister|parliament|"
            r"vote for|government policy debate)\b",
            re.IGNORECASE,
        ),
    ),
]

_AMBIGUOUS_PHRASES = {
    "help",
    "help me",
    "hi",
    "hello",
    "hey",
    "check this",
    "tell me more",
    "what should i do",
    "what should i do?",
    "can you help",
    "can you help?",
    "info",
    "information",
}

_OUT_OF_SCOPE_MESSAGE = (
    "I can only assist with company HR policies, IT support guidance, and supported "
    "employee leave or profile lookups. Please ask an HR or IT helpdesk question."
)

_CLARIFICATION_MESSAGE = (
    "Could you please clarify your HR or IT question? For example, you can ask about "
    "annual leave carry-over, VPN access, password policies, or an employee's leave balance "
    "(e.g., E102)."
)


def check_request_scope(question: str, *, enabled: bool = True) -> ScopeCheckResult:
    """Classify a normalized question as in_scope, out_of_scope, or ambiguous."""
    if not enabled:
        return ScopeCheckResult(classification="in_scope", reason_code="SCOPE_GUARD_DISABLED")

    cleaned = " ".join(question.split()).strip()
    lower = cleaned.lower()

    if lower in _AMBIGUOUS_PHRASES or len(cleaned.split()) == 1 and not extract_employee_id(cleaned) and not any(
        term in lower for term in _IN_SCOPE_TERMS
    ):
        # Single-word queries that are not employee IDs or HR/IT terms are ambiguous,
        # except gibberish/non-standard tokens handled by RAG no_match.
        if lower in _AMBIGUOUS_PHRASES or len(cleaned) <= 12:
            return ScopeCheckResult(
                classification="ambiguous",
                reason_code="AMBIGUOUS_REQUEST",
                message=_CLARIFICATION_MESSAGE,
            )

    has_hr_it_signal = bool(extract_employee_id(cleaned)) or any(
        re.search(rf"\b{re.escape(term)}\b", lower) for term in _IN_SCOPE_TERMS
    )

    if has_hr_it_signal:
        return ScopeCheckResult(classification="in_scope", reason_code="IN_SCOPE_HR_IT")

    for reason_code, pattern in _OUT_OF_SCOPE_CATEGORIES:
        if pattern.search(lower):
            return ScopeCheckResult(
                classification="out_of_scope",
                reason_code=reason_code,
                message=_OUT_OF_SCOPE_MESSAGE,
            )

    return ScopeCheckResult(classification="in_scope", reason_code="IN_SCOPE_GENERAL")
