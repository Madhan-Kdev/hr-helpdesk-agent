"""LangGraph StateGraph orchestration for RAG policy Q&A and MCP employee tools."""

from __future__ import annotations

import logging

from langgraph.graph import END, START, StateGraph

from app.agents.nodes import (
    format_response,
    handle_error,
    handle_no_match,
    handle_unsupported,
    initialize_state,
    make_call_mcp_tool_node,
    make_check_scope_node,
    make_detect_injection_node,
    make_evaluate_retrieval_node,
    make_generate_answer_node,
    make_generate_mcp_answer_node,
    make_inspect_output_node,
    make_redact_pii_node,
    make_retrieve_context_node,
    make_validate_input_node,
    route_question,
)
from app.agents.state import HelpdeskAgentState
from app.core.config import Settings
from app.mcp.client import EmployeeMCPClient, get_mcp_client
from app.services.rag_service import PolicyRAGService

logger = logging.getLogger(__name__)


def decide_after_security_gate(state: HelpdeskAgentState) -> str:
    """Short-circuit blocked or clarification responses directly to format_response."""
    if state.get("security_blocked"):
        return "blocked"
    return "continue"


def decide_after_routing(state: HelpdeskAgentState) -> str:
    """Conditional edge routing between RAG, MCP employee tools, and unsupported."""
    target = state.get("route_target", "rag")
    if target == "mcp":
        return "mcp"
    if target == "unsupported":
        return "unsupported"
    return "rag"


def decide_after_evaluation(state: HelpdeskAgentState) -> str:
    """Conditional edge after evaluating RAG retrieval results."""
    if state.get("error"):
        return "error"
    if state.get("retrieval_relevant"):
        return "generate"
    return "no_match"


def decide_after_generation(state: HelpdeskAgentState) -> str:
    """Conditional edge after answer generation to catch controlled errors."""
    if state.get("error") or state.get("mode") == "error":
        return "error"
    return "format"


def decide_after_mcp(state: HelpdeskAgentState) -> str:
    """Conditional edge after invoking an MCP employee-data tool."""
    if state.get("mode") in ("mcp_unavailable", "error") or state.get("error_stage"):
        return "error"
    return "generate_mcp"


def build_helpdesk_graph(
    rag_service: PolicyRAGService,
    settings: Settings,
    mcp_client: EmployeeMCPClient | None = None,
):
    """Compile and return the HR/IT Helpdesk LangGraph workflow."""
    client = mcp_client or get_mcp_client()
    workflow = StateGraph(HelpdeskAgentState)

    workflow.add_node("initialize", initialize_state)
    workflow.add_node("validate_input", make_validate_input_node(settings))
    workflow.add_node("detect_prompt_injection", make_detect_injection_node(settings))
    workflow.add_node("detect_and_redact_pii", make_redact_pii_node(settings))
    workflow.add_node("check_request_scope", make_check_scope_node(settings))
    workflow.add_node("route_question", route_question)
    workflow.add_node("retrieve_context", make_retrieve_context_node(rag_service))
    workflow.add_node("evaluate_retrieval", make_evaluate_retrieval_node(settings))
    workflow.add_node("generate_answer", make_generate_answer_node(settings))
    workflow.add_node("call_mcp_tool", make_call_mcp_tool_node(client))
    workflow.add_node("generate_mcp_answer", make_generate_mcp_answer_node(settings))
    workflow.add_node("inspect_output", make_inspect_output_node(settings))
    workflow.add_node("fallback_no_match", handle_no_match)
    workflow.add_node("handle_unsupported", handle_unsupported)
    workflow.add_node("handle_error", handle_error)
    workflow.add_node("format_response", format_response)

    workflow.add_edge(START, "initialize")
    workflow.add_edge("initialize", "validate_input")

    workflow.add_conditional_edges(
        "validate_input",
        decide_after_security_gate,
        {"blocked": "format_response", "continue": "detect_prompt_injection"},
    )
    workflow.add_conditional_edges(
        "detect_prompt_injection",
        decide_after_security_gate,
        {"blocked": "format_response", "continue": "detect_and_redact_pii"},
    )
    workflow.add_edge("detect_and_redact_pii", "check_request_scope")
    workflow.add_conditional_edges(
        "check_request_scope",
        decide_after_security_gate,
        {"blocked": "format_response", "continue": "route_question"},
    )

    workflow.add_conditional_edges(
        "route_question",
        decide_after_routing,
        {
            "rag": "retrieve_context",
            "mcp": "call_mcp_tool",
            "unsupported": "handle_unsupported",
        },
    )

    workflow.add_edge("retrieve_context", "evaluate_retrieval")
    workflow.add_conditional_edges(
        "evaluate_retrieval",
        decide_after_evaluation,
        {
            "generate": "generate_answer",
            "no_match": "fallback_no_match",
            "error": "handle_error",
        },
    )

    workflow.add_conditional_edges(
        "generate_answer",
        decide_after_generation,
        {
            "format": "inspect_output",
            "error": "handle_error",
        },
    )

    workflow.add_conditional_edges(
        "call_mcp_tool",
        decide_after_mcp,
        {
            "generate_mcp": "generate_mcp_answer",
            "error": "handle_error",
        },
    )

    workflow.add_edge("generate_mcp_answer", "inspect_output")
    workflow.add_edge("fallback_no_match", "inspect_output")
    workflow.add_edge("handle_unsupported", "inspect_output")
    workflow.add_edge("handle_error", "inspect_output")
    workflow.add_edge("inspect_output", "format_response")
    workflow.add_edge("format_response", END)

    return workflow.compile()


def run_helpdesk_agent(
    question: str,
    rag_service: PolicyRAGService,
    settings: Settings,
    mcp_client: EmployeeMCPClient | None = None,
    conversation_id: str | None = None,
) -> HelpdeskAgentState:
    """Execute the compiled helpdesk workflow with controlled failure handling."""
    try:
        graph = build_helpdesk_graph(
            rag_service=rag_service,
            settings=settings,
            mcp_client=mcp_client,
        )
        initial_state: HelpdeskAgentState = {
            "question": question,
            "conversation_id": conversation_id,
        }
        return graph.invoke(initial_state)
    except Exception as exc:
        logger.error("LangGraph execution failed: %s", type(exc).__name__)
        safe_message = (
            "The helpdesk workflow encountered an unexpected error. "
            "Please try again later."
        )
        return {
            "question": question.strip(),
            "conversation_id": conversation_id,
            "answer": safe_message,
            "citations": [],
            "mode": "error",
            "model": None,
            "error": safe_message,
            "error_stage": "graph",
            "final_response": {
                "answer": safe_message,
                "sources": [],
                "mode": "error",
                "model": None,
            },
        }
