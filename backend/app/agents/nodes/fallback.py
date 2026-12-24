"""Node F: Fallback handling for no-policy-match and controlled execution errors."""

from app.agents.state import HelpdeskAgentState

_NO_MATCH_MESSAGE = (
    "I could not find relevant information in the indexed HR/IT policy documents "
    "to answer this question. Please rephrase your question or contact HR/IT Support directly."
)

_DEFAULT_ERROR_MESSAGE = (
    "The helpdesk service encountered an unexpected error while processing your request. "
    "Please try again later."
)


def handle_no_match(state: HelpdeskAgentState) -> HelpdeskAgentState:
    """Return an honest no-policy-match response without calling the LLM."""
    return {
        "answer": _NO_MATCH_MESSAGE,
        "retrieved_chunks": [],
        "mode": "no_match",
        "model": None,
        "error": None,
        "error_stage": None,
    }


def handle_error(state: HelpdeskAgentState) -> HelpdeskAgentState:
    """Produce a safe, controlled error response without exposing internal details."""
    safe_message = state.get("error") or _DEFAULT_ERROR_MESSAGE
    mode = state.get("mode") if state.get("mode") == "mcp_unavailable" else "error"
    return {
        "answer": safe_message,
        "retrieved_chunks": [],
        "mode": mode,  # type: ignore[typeddict-item]
        "model": None,
        "error": safe_message,
    }


def handle_unsupported(state: HelpdeskAgentState) -> HelpdeskAgentState:
    """Handle employee-specific queries that omit a required employee_id."""
    return {
        "answer": (
            "Please include an employee ID (for example, `E102`) so I can look up "
            "employee profile details or leave balances through the HR data service."
        ),
        "retrieved_chunks": [],
        "mode": "no_match",
        "model": None,
        "error": None,
        "error_stage": None,
    }
