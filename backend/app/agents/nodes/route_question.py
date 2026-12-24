"""Node B: Deterministic intent classification and RAG vs MCP routing."""

from __future__ import annotations

import re

from app.agents.state import DetectedIntent, HelpdeskAgentState, RouteTarget

_EMPLOYEE_ID_REGEX = re.compile(r"\b([A-Za-z]{1,4}\d{2,6})\b")

_LEAVE_TYPE_PATTERNS: list[tuple[str, str]] = [
    ("annual", "Annual"),
    ("sick", "Sick"),
    ("casual", "Casual"),
]

_HR_KEYWORDS = (
    "leave policy",
    "policy",
    "carry-over",
    "carryover",
    "roll over",
    "parental",
    "remote work",
    "hybrid",
    "stipend",
    "benefit",
    "onboarding",
    "handbook",
    "accrue",
    "holiday",
)

_IT_KEYWORDS = (
    "vpn",
    "password",
    "mfa",
    "phishing",
    "laptop",
    "device",
    "security",
    "wifi",
    "wi-fi",
    "encryption",
    "bitlocker",
    "filevault",
    "access request",
)

_LEAVE_SUMMARY_PHRASES = (
    "leave summary",
    "summary of leave",
    "all leave",
    "leave overview",
    "leave breakdown",
    "leaves summary",
)

_LEAVE_BALANCE_PHRASES = (
    "leave balance",
    "remaining leave",
    "leaves left",
    "leave left",
    "how many leave",
    "days left",
    "days remaining",
    "balance",
)

_EMPLOYEE_PROFILE_PHRASES = (
    "employee info",
    "employee details",
    "employee profile",
    "who is",
    "profile for",
    "details for",
    "department",
    "designation",
    "employment status",
    "job title",
    "role of",
)


def extract_employee_id(question: str) -> str | None:
    """Extract a business employee identifier such as 'E102' from text."""
    for match in _EMPLOYEE_ID_REGEX.finditer(question):
        candidate = match.group(1).upper()
        # Require a typical short letter prefix like E102, EMP102, etc.
        if re.match(r"^[A-Z]{1,4}\d{2,6}$", candidate):
            return candidate
    return None


def extract_leave_type(question: str) -> str | None:
    """Extract an optional leave category ('Annual', 'Sick', 'Casual') from text."""
    lower = question.lower()
    for keyword, canonical in _LEAVE_TYPE_PATTERNS:
        if re.search(rf"\b{keyword}\b", lower):
            return canonical
    return None


def classify_question_intent(question: str) -> DetectedIntent:
    """Deterministically classify a helpdesk question without an extra LLM call."""
    lower = question.lower()
    emp_id = extract_employee_id(question)

    if any(phrase in lower for phrase in _LEAVE_SUMMARY_PHRASES) and emp_id:
        return "leave_summary"
    if any(phrase in lower for phrase in _LEAVE_BALANCE_PHRASES) and emp_id:
        return "leave_balance"
    if emp_id and (
        any(phrase in lower for phrase in _EMPLOYEE_PROFILE_PHRASES)
        or "leave" not in lower
    ):
        return "employee_profile"
    if emp_id and "leave" in lower:
        return "leave_balance"

    # Also detect employee-specific queries that omit policy context.
    if (
        "my leave balance" in lower
        or "check my leave" in lower
        or "my employee profile" in lower
    ):
        return "unsupported"

    hr_score = sum(1 for kw in _HR_KEYWORDS if kw in lower)
    it_score = sum(1 for kw in _IT_KEYWORDS if kw in lower)

    if hr_score > it_score:
        return "hr_policy"
    if it_score > hr_score:
        return "it_policy"
    if "leave" in lower or "vacation" in lower or "sick" in lower:
        return "hr_policy"
    return "general_policy"


def route_question(state: HelpdeskAgentState) -> HelpdeskAgentState:
    """Analyze the normalized question and select RAG vs MCP tool routing."""
    question = state.get("question", "")
    intent = classify_question_intent(question)
    emp_id = extract_employee_id(question)
    leave_type = extract_leave_type(question)

    route_target: RouteTarget = "rag"
    mcp_tool_name: str | None = None
    mcp_tool_args: dict[str, object] = {}

    if intent == "employee_profile" and emp_id:
        route_target = "mcp"
        mcp_tool_name = "get_employee"
        mcp_tool_args = {"employee_id": emp_id}
    elif intent == "leave_balance" and emp_id:
        route_target = "mcp"
        mcp_tool_name = "get_leave_balance"
        mcp_tool_args = {"employee_id": emp_id}
        if leave_type:
            mcp_tool_args["leave_type"] = leave_type
    elif intent == "leave_summary" and emp_id:
        route_target = "mcp"
        mcp_tool_name = "get_employee_leave_summary"
        mcp_tool_args = {"employee_id": emp_id}
    elif intent == "unsupported":
        route_target = "unsupported"

    return {
        "intent": intent,
        "route_target": route_target,
        "employee_id": emp_id,
        "leave_type": leave_type,
        "mcp_tool_name": mcp_tool_name,
        "mcp_tool_args": mcp_tool_args,
    }
