"""Node E: Generate a grounded answer via the existing Groq LLM service."""

from __future__ import annotations

import logging
from collections.abc import Callable

from app.agents.state import HelpdeskAgentState
from app.core.config import Settings
from app.services.llm_service import generate_grounded_answer

logger = logging.getLogger(__name__)


def make_generate_answer_node(
    settings: Settings,
) -> Callable[[HelpdeskAgentState], HelpdeskAgentState]:
    """Create an answer generation node reusing llm_service.generate_grounded_answer."""

    def generate_answer(state: HelpdeskAgentState) -> HelpdeskAgentState:
        question = state.get("question", "")
        chunks = state.get("retrieved_chunks") or []

        try:
            answer, mode, model = generate_grounded_answer(
                question=question,
                results=chunks,
                settings=settings,
            )
            return {
                "answer": answer,
                "mode": mode,  # type: ignore[typeddict-item]
                "model": model,
                "error": None,
                "error_stage": None,
            }
        except Exception as exc:
            logger.error("Answer generation failed in agent node: %s", type(exc).__name__)
            return {
                "answer": "",
                "mode": "error",
                "model": None,
                "error": "An unexpected error occurred while generating the helpdesk response.",
                "error_stage": "generation",
            }

    return generate_answer
