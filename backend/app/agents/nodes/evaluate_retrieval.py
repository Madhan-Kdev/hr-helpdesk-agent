"""Node D: Evaluate retrieved policy chunks against RAG_MIN_SCORE."""

from __future__ import annotations

from collections.abc import Callable

from app.agents.state import HelpdeskAgentState
from app.core.config import Settings
from app.security.service import SecurityService


def make_evaluate_retrieval_node(
    settings: Settings,
) -> Callable[[HelpdeskAgentState], HelpdeskAgentState]:
    """Create a retrieval evaluation node respecting RAG_MIN_SCORE and indirect injection."""
    security_service = SecurityService(settings)

    def evaluate_retrieval(state: HelpdeskAgentState) -> HelpdeskAgentState:
        if state.get("error"):
            return {"retrieval_relevant": False}

        chunks = state.get("retrieved_chunks") or []
        safe_chunks = security_service.filter_retrieved_chunks(
            chunks,
            correlation_id=state.get("correlation_id"),
        )
        relevant_chunks = [
            item for item in safe_chunks if item.score >= settings.RAG_MIN_SCORE
        ]
        return {
            "retrieved_chunks": relevant_chunks,
            "retrieval_relevant": len(relevant_chunks) > 0,
        }

    return evaluate_retrieval
