"""Node C: Retrieve relevant HR/IT policy chunks from the existing RAG service."""

from __future__ import annotations

import logging
from collections.abc import Callable

from app.agents.state import HelpdeskAgentState
from app.services.rag_service import PolicyRAGService

logger = logging.getLogger(__name__)


def make_retrieve_context_node(
    rag_service: PolicyRAGService,
) -> Callable[[HelpdeskAgentState], HelpdeskAgentState]:
    """Create a retrieval node bound to the existing ChromaDB RAG service."""

    def retrieve_context(state: HelpdeskAgentState) -> HelpdeskAgentState:
        question = state.get("question", "")
        if not question:
            return {
                "retrieved_chunks": [],
                "error": "Question cannot be empty.",
                "error_stage": "retrieval",
            }

        try:
            results = rag_service.retrieve(question)
            return {
                "retrieved_chunks": results,
                "error": None,
                "error_stage": None,
            }
        except Exception as exc:
            # Log only the exception class so internal paths/secrets are never leaked.
            logger.error("Policy retrieval failed in agent node: %s", type(exc).__name__)
            return {
                "retrieved_chunks": [],
                "error": "Unable to search policy documents right now. Please try again shortly.",
                "error_stage": "retrieval",
            }

    return retrieve_context
