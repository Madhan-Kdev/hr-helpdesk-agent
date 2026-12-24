"""Strongly typed LangGraph agent state definition for HR/IT Helpdesk."""

from typing import Any, Literal, TypedDict

from app.services.rag_service import RetrievedChunk

DetectedIntent = Literal[
    "hr_policy",
    "it_policy",
    "general_policy",
    "employee_profile",
    "leave_balance",
    "leave_summary",
    "unsupported",
]

RouteTarget = Literal["rag", "mcp", "unsupported"]

ResponseMode = Literal[
    "groq",
    "retrieval_only",
    "no_match",
    "mcp_tool",
    "mcp_not_found",
    "mcp_unavailable",
    "validation_error",
    "security_blocked",
    "out_of_scope",
    "clarification",
    "error",
]


class HelpdeskAgentState(TypedDict, total=False):
    """Execution state passed between LangGraph workflow nodes."""

    question: str
    conversation_id: str | None
    correlation_id: str | None
    security_blocked: bool
    security_reason_code: str | None
    pii_redacted: bool
    pii_categories: list[str]
    scope_classification: str | None
    intent: DetectedIntent
    route_target: RouteTarget
    employee_id: str | None
    leave_type: str | None
    mcp_tool_name: str | None
    mcp_tool_args: dict[str, Any]
    mcp_tool_result: dict[str, Any]
    retrieved_chunks: list[RetrievedChunk]
    retrieval_relevant: bool
    answer: str
    citations: list[dict[str, Any]]
    mode: ResponseMode
    model: str | None
    error: str | None
    error_stage: str | None
    final_response: dict[str, Any]
