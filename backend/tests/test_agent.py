"""Unit tests for the Phase 3 LangGraph HR/IT Helpdesk agent workflow."""

from collections.abc import Generator
from unittest.mock import MagicMock, patch

import pytest
from fastapi.testclient import TestClient

from app.agents.graph import (
    build_helpdesk_graph,
    decide_after_evaluation,
    decide_after_generation,
    run_helpdesk_agent,
)
from app.agents.nodes.initialize import initialize_state
from app.agents.nodes.route_question import classify_question_intent, route_question
from app.core.config import Settings, get_settings
from app.main import app
from app.services.rag_service import PolicyChunk, RetrievedChunk, get_rag_service


def _hr_chunk(score: float = 0.72) -> RetrievedChunk:
    return RetrievedChunk(
        chunk=PolicyChunk(
            chunk_id="hr_leave_policy.md::1",
            source="hr_leave_policy.md",
            title="HR Annual Leave and Time-Off Policy",
            section="Annual Leave Carry-Over Policy",
            text="Employees may carry over up to 5 unused annual leave days into the following calendar year.",
        ),
        score=score,
    )


def _it_chunk(score: float = 0.68) -> RetrievedChunk:
    return RetrievedChunk(
        chunk=PolicyChunk(
            chunk_id="it_vpn_access_policy.md::0",
            source="it_vpn_access_policy.md",
            title="IT VPN and Remote Access Policy",
            section="Requesting VPN Access",
            text="Submit an IT Access Request ticket under Remote Access / VPN and obtain manager approval.",
        ),
        score=score,
    )


@pytest.fixture
def base_settings() -> Settings:
    return Settings(GROQ_API_KEY="", RAG_MIN_SCORE=0.25)


@pytest.fixture
def mock_rag_service() -> MagicMock:
    return MagicMock()


def test_graph_initializes_successfully(
    mock_rag_service: MagicMock, base_settings: Settings
) -> None:
    """Compiled LangGraph workflow is created cleanly with expected nodes."""
    graph = build_helpdesk_graph(mock_rag_service, base_settings)
    assert graph is not None
    node_names = set(graph.get_graph().nodes.keys())
    for expected in (
        "initialize",
        "route_question",
        "retrieve_context",
        "evaluate_retrieval",
        "generate_answer",
        "fallback_no_match",
        "handle_error",
        "format_response",
    ):
        assert expected in node_names


def test_initialize_and_route_nodes() -> None:
    """Initialization trims input and deterministic routing classifies HR vs IT."""
    state = initialize_state({"question": "  How do I request VPN access?  "})
    assert state["question"] == "How do I request VPN access?"
    assert state["retrieved_chunks"] == []
    assert state["error"] is None

    routed_it = route_question(state)
    assert routed_it["intent"] == "it_policy"
    assert classify_question_intent("What is the annual leave carry-over policy?") == "hr_policy"
    assert classify_question_intent("Tell me about office culture") == "general_policy"


def test_conditional_routing_helpers() -> None:
    """Conditional edge helpers route generate, no_match, format, and error states."""
    assert decide_after_evaluation({"retrieval_relevant": True}) == "generate"
    assert decide_after_evaluation({"retrieval_relevant": False}) == "no_match"
    assert decide_after_evaluation({"error": "boom", "retrieval_relevant": True}) == "error"

    assert decide_after_generation({"mode": "groq"}) == "format"
    assert decide_after_generation({"mode": "retrieval_only"}) == "format"
    assert decide_after_generation({"mode": "error"}) == "error"
    assert decide_after_generation({"error": "llm crash"}) == "error"


def test_hr_query_routes_to_retrieval_only_without_groq(
    mock_rag_service: MagicMock, base_settings: Settings
) -> None:
    """Relevant HR query retrieves context and returns retrieval_only with citations."""
    mock_rag_service.retrieve.return_value = [_hr_chunk()]

    state = run_helpdesk_agent(
        question="What is the annual leave carry-over policy?",
        rag_service=mock_rag_service,
        settings=base_settings,
    )

    assert state["intent"] == "hr_policy"
    assert state["retrieval_relevant"] is True
    assert state["mode"] == "retrieval_only"
    assert state["model"] is None
    assert len(state["citations"]) == 1
    assert state["citations"][0]["source"] == "hr_leave_policy.md"
    assert "5 unused annual leave days" in state["final_response"]["answer"]


def test_it_query_retrieves_it_policy_context(
    mock_rag_service: MagicMock, base_settings: Settings
) -> None:
    """Relevant IT query routes correctly and preserves IT citation metadata."""
    mock_rag_service.retrieve.return_value = [_it_chunk()]

    state = run_helpdesk_agent(
        question="How do I request VPN access?",
        rag_service=mock_rag_service,
        settings=base_settings,
    )

    assert state["intent"] == "it_policy"
    assert state["retrieval_relevant"] is True
    assert state["citations"][0]["source"] == "it_vpn_access_policy.md"
    assert state["citations"][0]["section"] == "Requesting VPN Access"


def test_no_relevant_documents_routes_to_fallback_without_calling_llm(
    mock_rag_service: MagicMock, base_settings: Settings
) -> None:
    """Insufficient retrieval routes to fallback_no_match and skips LLM calls."""
    mock_rag_service.retrieve.return_value = [_hr_chunk(score=0.10)]

    with patch("app.agents.nodes.generate_answer.generate_grounded_answer") as mock_llm:
        state = run_helpdesk_agent(
            question="Unrelated question about astronomy",
            rag_service=mock_rag_service,
            settings=base_settings,
        )

    mock_llm.assert_not_called()
    assert state["retrieval_relevant"] is False
    assert state["mode"] == "no_match"
    assert state["citations"] == []
    assert state["final_response"]["sources"] == []


def test_groq_available_invokes_existing_llm_service(
    mock_rag_service: MagicMock,
) -> None:
    """When Groq is configured, generate_answer delegates to llm_service and keeps citations."""
    groq_settings = Settings(
        GROQ_API_KEY="gsk_test_fake_key_999",
        GROQ_MODEL="llama-3.3-70b-versatile",
        RAG_MIN_SCORE=0.25,
    )
    mock_rag_service.retrieve.return_value = [_hr_chunk()]

    with patch(
        "app.agents.nodes.generate_answer.generate_grounded_answer",
        return_value=("You may carry over up to 5 days [1].", "groq", "llama-3.3-70b-versatile"),
    ) as mock_gen:
        state = run_helpdesk_agent(
            question="Annual leave carry over?",
            rag_service=mock_rag_service,
            settings=groq_settings,
        )

    mock_gen.assert_called_once()
    assert state["mode"] == "groq"
    assert state["model"] == "llama-3.3-70b-versatile"
    assert state["final_response"]["answer"] == "You may carry over up to 5 days [1]."
    assert len(state["final_response"]["sources"]) == 1
    assert state["final_response"]["sources"][0]["source"] == "hr_leave_policy.md"


def test_retrieval_failure_is_handled_safely(
    mock_rag_service: MagicMock, base_settings: Settings
) -> None:
    """Retrieval exceptions route to handle_error and never leak stack traces or secrets."""
    mock_rag_service.retrieve.side_effect = RuntimeError("internal_db_secret_error")

    state = run_helpdesk_agent(
        question="What is the leave policy?",
        rag_service=mock_rag_service,
        settings=base_settings,
    )

    assert state["mode"] == "error"
    assert state["error_stage"] == "retrieval"
    assert "internal_db_secret_error" not in state["final_response"]["answer"]
    assert state["final_response"]["sources"] == []


def test_llm_failure_is_handled_safely(
    mock_rag_service: MagicMock, base_settings: Settings
) -> None:
    """Unexpected LLM node exceptions route to handle_error without leaking internals."""
    mock_rag_service.retrieve.return_value = [_hr_chunk()]

    with patch(
        "app.agents.nodes.generate_answer.generate_grounded_answer",
        side_effect=RuntimeError("gsk_secret_token_failure"),
    ):
        state = run_helpdesk_agent(
            question="What is the annual leave carry-over policy?",
            rag_service=mock_rag_service,
            settings=base_settings,
        )

    assert state["mode"] == "error"
    assert state["error_stage"] == "generation"
    assert "gsk_secret_token_failure" not in state["final_response"]["answer"]
    assert state["final_response"]["sources"] == []


def test_chat_api_returns_500_on_controlled_agent_error(
    mock_rag_service: MagicMock, base_settings: Settings
) -> None:
    """POST /api/v1/chat/ distinguishes system errors (HTTP 500) from no_match (HTTP 200)."""
    mock_rag_service.retrieve.side_effect = RuntimeError("chromadb_unavailable")
    app.dependency_overrides[get_rag_service] = lambda: mock_rag_service
    app.dependency_overrides[get_settings] = lambda: base_settings
    try:
        client = TestClient(app)
        response = client.post(
            "/api/v1/chat/",
            json={"question": "What is the annual leave carry-over policy?"},
        )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 500
    payload = response.json()
    assert payload["mode"] == "error"
    assert payload["sources"] == []
    assert "chromadb_unavailable" not in response.text


def test_chat_api_matches_existing_response_contract(
    mock_rag_service: MagicMock, base_settings: Settings
) -> None:
    """POST /api/v1/chat/ returns the exact Phase 2 ChatResponse keys."""
    mock_rag_service.retrieve.return_value = [_it_chunk()]
    app.dependency_overrides[get_rag_service] = lambda: mock_rag_service
    app.dependency_overrides[get_settings] = lambda: base_settings
    try:
        client: TestClient = TestClient(app)
        response = client.post(
            "/api/v1/chat/",
            json={"question": "How do I request VPN access?"},
        )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 200
    payload = response.json()
    assert set(payload.keys()) == {"answer", "sources", "mode", "model"}
    assert payload["mode"] == "retrieval_only"
    assert payload["sources"][0]["source"] == "it_vpn_access_policy.md"
