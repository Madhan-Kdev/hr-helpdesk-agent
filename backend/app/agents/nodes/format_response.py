"""Node G: Format the final structured response matching the ChatResponse contract."""

from app.agents.state import HelpdeskAgentState


def _excerpt(text: str, limit: int = 240) -> str:
    compact = " ".join(text.split())
    if len(compact) <= limit:
        return compact
    return compact[: limit - 1].rstrip() + "…"


def format_response(state: HelpdeskAgentState) -> HelpdeskAgentState:
    """Build citations and the final response dictionary for the chat API."""
    mode = state.get("mode", "no_match")
    chunks = state.get("retrieved_chunks") or []

    citations = [
        {
            "index": idx,
            "source": item.chunk.source,
            "title": item.chunk.title,
            "section": item.chunk.section,
            "score": item.score,
            "excerpt": _excerpt(item.chunk.text),
        }
        for idx, item in enumerate(chunks, start=1)
    ] if mode in ("groq", "retrieval_only") else []

    final_response = {
        "answer": state.get("answer", ""),
        "sources": citations,
        "mode": mode,
        "model": state.get("model"),
    }

    return {
        "citations": citations,
        "final_response": final_response,
    }
