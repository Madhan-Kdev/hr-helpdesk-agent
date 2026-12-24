"""Automated deterministic tests for Phase 7 Stage 7.2 RAG Evaluation."""

from __future__ import annotations

from unittest.mock import patch

from app.core.config import Settings
from app.services.rag_service import PolicyRAGService
from tests.evaluation.rag_evaluation import (
    compute_retrieval_metrics,
    evaluate_citations,
    run_answer_generation_evaluation,
    run_deterministic_retrieval_evaluation,
)


def test_deterministic_retrieval_evaluation_and_reproducibility() -> None:
    """Mode A: ChromaDB retrieves expected sources/sections and rejects ASSESS-09 without Groq."""
    with patch("app.services.llm_service.httpx.Client") as mock_llm_http:
        run1 = run_deterministic_retrieval_evaluation()
        run2 = run_deterministic_retrieval_evaluation()

    mock_llm_http.assert_not_called()
    assert run1 == run2

    agg = run1["aggregate_metrics"]
    assert agg["k"] == 4
    assert agg["mean_recall_at_k"] == 1.0
    assert agg["mean_hit_rate_at_k"] == 1.0
    assert agg["mrr"] == 1.0

    by_id = {case["test_id"]: case for case in run1["cases"]}
    for cid in ("ASSESS-01", "ASSESS-02", "ASSESS-03", "ASSESS-04"):
        assert by_id[cid]["source_retrieved"] is True
        assert by_id[cid]["section_retrieved"] is True
        assert by_id[cid]["top_score"] >= run1["config"]["min_score"]

    assert by_id["ASSESS-09"]["retrieved_count"] == 0
    assert by_id["ASSESS-09"]["no_match_passed"] is True


def test_retrieval_metric_calculations() -> None:
    """Recall@K, Precision@K, Hit Rate@K, and MRR match exact definitions."""
    m1 = compute_retrieval_metrics([True, False, True, False], total_relevant_in_corpus=2, k=4)
    assert m1 == {"recall_at_k": 1.0, "precision_at_k": 0.5, "hit_rate_at_k": 1.0, "mrr": 1.0}

    m2 = compute_retrieval_metrics([False, False, True, False], total_relevant_in_corpus=2, k=4)
    assert m2["recall_at_k"] == 0.5
    assert m2["precision_at_k"] == 0.25
    assert m2["hit_rate_at_k"] == 1.0
    assert m2["mrr"] == 0.3333

    m3 = compute_retrieval_metrics([False, False, False, False], total_relevant_in_corpus=1, k=4)
    assert m3 == {"recall_at_k": 0.0, "precision_at_k": 0.0, "hit_rate_at_k": 0.0, "mrr": 0.0}


def test_citation_evaluation_and_invalid_source_detection() -> None:
    """Citation evaluator verifies all 6 citation-level precision & metadata cases."""
    # 1. All citations from the expected source
    all_valid = evaluate_citations(
        [{"source": "hr_leave_policy.md"}, {"source": "hr_leave_policy.md"}],
        expected_source="hr_leave_policy.md",
        expect_citations=True,
    )
    assert all_valid["total_citations"] == 2
    assert all_valid["relevant_citations"] == 2
    assert all_valid["irrelevant_citations"] == 0
    assert all_valid["all_citations_relevant"] is True
    assert all_valid["citation_precision"] == 1.0
    assert all_valid["citations_valid"] is True

    # 2. Expected source present alongside an irrelevant citation (ASSESS-03 pattern)
    mixed = evaluate_citations(
        [
            {"source": "it_vpn_access_policy.md"},
            {"source": "it_vpn_access_policy.md"},
            {"source": "it_vpn_access_policy.md"},
            {"source": "hr_remote_work_policy.md"},
        ],
        expected_source="it_vpn_access_policy.md",
        expect_citations=True,
    )
    assert mixed["expected_source_cited"] is True
    assert mixed["total_citations"] == 4
    assert mixed["relevant_citations"] == 3
    assert mixed["irrelevant_citations"] == 1
    assert mixed["all_citations_relevant"] is False
    assert mixed["citation_precision"] == 0.75

    # 3. Missing expected source
    wrong_source = evaluate_citations(
        [{"source": "it_vpn_access_policy.md"}],
        expected_source="hr_leave_policy.md",
        expect_citations=True,
    )
    assert wrong_source["expected_source_cited"] is False
    assert wrong_source["relevant_citations"] == 0
    assert wrong_source["citation_precision"] == 0.0
    assert wrong_source["citations_valid"] is False

    # 4. Multiple relevant citations
    multi_rel = evaluate_citations(
        [{"source": "it_security_and_password_policy.md"}] * 4,
        expected_source="it_security_and_password_policy.md",
        expect_citations=True,
    )
    assert multi_rel["relevant_citations"] == 4
    assert multi_rel["all_citations_relevant"] is True
    assert multi_rel["citation_precision"] == 1.0

    # 5. Empty citation list (avoid division by zero)
    missing = evaluate_citations([], expected_source="hr_leave_policy.md", expect_citations=True)
    assert missing["has_citations"] is False
    assert missing["total_citations"] == 0
    assert missing["citation_precision"] is None
    assert missing["citations_valid"] is False

    # 6. Citation metadata missing required source information
    missing_meta = evaluate_citations(
        [{"source": "hr_leave_policy.md"}, {"source": ""}, {"title": "No source"}],
        expected_source="hr_leave_policy.md",
        expect_citations=True,
    )
    assert missing_meta["missing_source_metadata_count"] == 2
    assert missing_meta["all_citations_relevant"] is False
    assert missing_meta["citations_valid"] is False

    no_match_ok = evaluate_citations([], expected_source=None, expect_citations=False)
    assert no_match_ok["citations_valid"] is True
    assert no_match_ok["citation_precision"] is None


def test_answer_generation_evaluation_retrieval_only_mode_without_paid_calls() -> None:
    """Mode B runs cleanly in retrieval_only fallback when GROQ_API_KEY is unset."""
    offline_settings = Settings(GROQ_API_KEY="", RAG_MIN_SCORE=0.25)
    rag_service = PolicyRAGService(offline_settings)

    with patch("app.services.llm_service.httpx.Client") as mock_llm_http:
        gen_report = run_answer_generation_evaluation(
            rag_service=rag_service,
            settings=offline_settings,
        )

    mock_llm_http.assert_not_called()
    by_id = {c["test_id"]: c for c in gen_report["cases"]}
    for cid in ("ASSESS-01", "ASSESS-02", "ASSESS-03", "ASSESS-04"):
        assert by_id[cid]["mode"] == "retrieval_only"
        assert by_id[cid]["model"] is None
        assert by_id[cid]["citation_evaluation"]["citations_valid"] is True

    assert by_id["ASSESS-09"]["mode"] == "no_match"
    assert by_id["ASSESS-09"]["citation_evaluation"]["citations_valid"] is True
