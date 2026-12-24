"""Node A: Initialize and normalize agent workflow state."""

from app.agents.state import HelpdeskAgentState


def initialize_state(state: HelpdeskAgentState) -> HelpdeskAgentState:
    """Validate and prepare a clean state dictionary for graph execution."""
    raw_question = state.get("question", "")
    question = raw_question.strip() if isinstance(raw_question, str) else ""

    return {
        "question": question,
        "conversation_id": state.get("conversation_id"),
        "intent": "general_policy",
        "retrieved_chunks": [],
        "retrieval_relevant": False,
        "answer": "",
        "citations": [],
        "mode": "no_match",
        "model": None,
        "error": None,
        "error_stage": None,
        "final_response": {},
    }
