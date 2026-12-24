"""Reproducible RAG evaluation runner for Phase 7 Stage 7.2.

Supports two clearly separated modes:
  A. Deterministic retrieval evaluation (ChromaDB only, zero Groq calls).
  B. Live answer-generation evaluation (LangGraph + Groq when explicitly enabled).
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from app.agents.graph import run_helpdesk_agent
from app.core.config import Settings, get_settings
from app.services.rag_service import PolicyRAGService, RetrievedChunk, get_rag_service

PRIMARY_RAG_CASE_IDS = ("ASSESS-01", "ASSESS-02", "ASSESS-03", "ASSESS-04", "ASSESS-09")
_DATASET_PATH = Path(__file__).resolve().parent / "assessment_dataset.json"
_PROJECT_ROOT = Path(__file__).resolve().parents[3]
_DEFAULT_JSON_OUT = _PROJECT_ROOT / "docs" / "evaluation" / "rag_evaluation_results.json"

# Ground-truth expected sections per case derived from documents/
_EXPECTED_SECTIONS: dict[str, set[str]] = {
    "ASSESS-01": {"Annual Leave Carry-Over Policy"},
    "ASSESS-02": {"Home Office Equipment Stipend"},
    "ASSESS-03": {"Requesting VPN Access", "Multi-Factor Authentication (MFA)"},
    "ASSESS-04": {"Password Standards", "Lost or Stolen Devices"},
}


def load_primary_rag_cases(dataset_path: Path = _DATASET_PATH) -> list[dict[str, Any]]:
    """Load ASSESS-01..04 and ASSESS-09 from the approved Stage 7.1 dataset."""
    payload = json.loads(dataset_path.read_text(encoding="utf-8"))
    by_id = {case["test_id"]: case for case in payload["cases"]}
    return [by_id[cid] for cid in PRIMARY_RAG_CASE_IDS]


def is_chunk_relevant(
    chunk: RetrievedChunk,
    *,
    expected_source: str | None,
    expected_sections: set[str] | None = None,
) -> bool:
    """Determine relevance from ground-truth source document and optional sections."""
    if not expected_source:
        return False
    if chunk.chunk.source != expected_source:
        return False
    if expected_sections:
        return chunk.chunk.section in expected_sections
    return True


def compute_retrieval_metrics(
    relevance_flags: list[bool],
    *,
    total_relevant_in_corpus: int,
    k: int,
) -> dict[str, float]:
    """Compute Recall@K, Precision@K, Hit Rate@K, and MRR from binary relevance flags."""
    top_k = relevance_flags[:k]
    hits = sum(1 for flag in top_k if flag)

    precision_at_k = round(hits / float(k), 4) if k > 0 else 0.0
    recall_at_k = (
        round(min(1.0, hits / float(total_relevant_in_corpus)), 4)
        if total_relevant_in_corpus > 0
        else 0.0
    )
    hit_rate_at_k = 1.0 if hits > 0 else 0.0

    mrr = 0.0
    for rank, flag in enumerate(top_k, start=1):
        if flag:
            mrr = round(1.0 / float(rank), 4)
            break

    return {
        "recall_at_k": recall_at_k,
        "precision_at_k": precision_at_k,
        "hit_rate_at_k": hit_rate_at_k,
        "mrr": mrr,
    }


def evaluate_citations(
    sources: list[dict[str, Any]],
    *,
    expected_source: str | None,
    expect_citations: bool,
) -> dict[str, Any]:
    """Evaluate every returned citation for presence, source relevance, and precision.

    When ``total_citations == 0``, ``citation_precision`` is ``None`` (N/A) rather than
    dividing by zero. Note: this checks source-document match and metadata integrity,
    not automated semantic entailment.
    """
    returned_sources = [str(item.get("source") or "").strip() for item in sources]
    total_citations = len(sources)
    missing_source_metadata_count = sum(1 for src in returned_sources if not src)
    has_citations = total_citations > 0

    if not expect_citations:
        return {
            "expected_source_documents": [],
            "returned_sources": returned_sources,
            "total_citations": total_citations,
            "relevant_citations": 0,
            "irrelevant_citations": total_citations,
            "all_citations_relevant": total_citations == 0,
            "expected_source_cited": False,
            "citation_precision": 0.0 if total_citations > 0 else None,
            "missing_source_metadata_count": missing_source_metadata_count,
            "has_citations": has_citations,
            "citations_valid": not has_citations,
        }

    relevant_citations = (
        sum(1 for src in returned_sources if src == expected_source)
        if expected_source
        else 0
    )
    irrelevant_citations = total_citations - relevant_citations
    expected_cited = bool(expected_source and expected_source in returned_sources)
    all_relevant = has_citations and irrelevant_citations == 0 and missing_source_metadata_count == 0
    precision = round(relevant_citations / float(total_citations), 4) if has_citations else None

    return {
        "expected_source_documents": [expected_source] if expected_source else [],
        "returned_sources": returned_sources,
        "total_citations": total_citations,
        "relevant_citations": relevant_citations,
        "irrelevant_citations": irrelevant_citations,
        "all_citations_relevant": all_relevant,
        "expected_source_cited": expected_cited,
        "citation_precision": precision,
        "missing_source_metadata_count": missing_source_metadata_count,
        "has_citations": has_citations,
        "citations_valid": has_citations and expected_cited and missing_source_metadata_count == 0,
    }


def run_deterministic_retrieval_evaluation(
    rag_service: PolicyRAGService | None = None,
    settings: Settings | None = None,
) -> dict[str, Any]:
    """Run Mode A: deterministic ChromaDB retrieval evaluation (no Groq calls)."""
    cfg = settings or get_settings()
    service = rag_service or get_rag_service()
    k = cfg.RAG_TOP_K
    cases = load_primary_rag_cases()

    per_case: list[dict[str, Any]] = []
    answerable_metrics: list[dict[str, float]] = []

    for case in cases:
        cid = case["test_id"]
        expected_source = case["expected_source_document"]
        expected_sections = _EXPECTED_SECTIONS.get(cid, set())
        retrieved = service.retrieve(case["question"], top_k=k)

        retrieved_records = []
        relevance_flags: list[bool] = []
        for idx, item in enumerate(retrieved, start=1):
            rel = is_chunk_relevant(
                item,
                expected_source=expected_source,
                expected_sections=expected_sections or None,
            )
            relevance_flags.append(rel)
            retrieved_records.append(
                {
                    "rank": idx,
                    "chunk_id": item.chunk.chunk_id,
                    "source": item.chunk.source,
                    "section": item.chunk.section,
                    "score": item.score,
                    "relevant": rel,
                }
            )

        if case["category"] == "unanswerable_policy":
            no_match_passed = len(retrieved) == 0
            per_case.append(
                {
                    "test_id": cid,
                    "category": case["category"],
                    "question": case["question"],
                    "expected_source_document": None,
                    "retrieved_count": len(retrieved),
                    "no_match_passed": no_match_passed,
                    "retrieved": retrieved_records,
                }
            )
        else:
            metrics = compute_retrieval_metrics(
                relevance_flags,
                total_relevant_in_corpus=len(expected_sections) or 1,
                k=k,
            )
            answerable_metrics.append(metrics)
            source_hit = any(r["source"] == expected_source for r in retrieved_records)
            section_hit = any(r["relevant"] for r in retrieved_records)
            per_case.append(
                {
                    "test_id": cid,
                    "category": case["category"],
                    "question": case["question"],
                    "expected_source_document": expected_source,
                    "expected_sections": sorted(expected_sections),
                    "source_retrieved": source_hit,
                    "section_retrieved": section_hit,
                    "top_score": retrieved_records[0]["score"] if retrieved_records else 0.0,
                    "metrics": metrics,
                    "retrieved": retrieved_records,
                }
            )

    n = len(answerable_metrics) or 1
    aggregate = {
        "k": k,
        "min_score_threshold": cfg.RAG_MIN_SCORE,
        "mean_recall_at_k": round(sum(m["recall_at_k"] for m in answerable_metrics) / n, 4),
        "mean_precision_at_k": round(sum(m["precision_at_k"] for m in answerable_metrics) / n, 4),
        "mean_hit_rate_at_k": round(sum(m["hit_rate_at_k"] for m in answerable_metrics) / n, 4),
        "mrr": round(sum(m["mrr"] for m in answerable_metrics) / n, 4),
    }

    return {
        "mode": "deterministic_retrieval",
        "config": {
            "embedding_model": cfg.EMBEDDING_MODEL_NAME,
            "collection_name": cfg.CHROMA_COLLECTION_NAME,
            "top_k": k,
            "chunk_size": cfg.RAG_CHUNK_SIZE,
            "chunk_overlap": cfg.RAG_CHUNK_OVERLAP,
            "min_score": cfg.RAG_MIN_SCORE,
        },
        "aggregate_metrics": aggregate,
        "cases": per_case,
    }


def run_answer_generation_evaluation(
    rag_service: PolicyRAGService | None = None,
    settings: Settings | None = None,
) -> dict[str, Any]:
    """Run Mode B: LangGraph + Groq (or retrieval_only fallback) answer evaluation."""
    cfg = settings or get_settings()
    service = rag_service or get_rag_service()
    cases = load_primary_rag_cases()
    results: list[dict[str, Any]] = []

    for case in cases:
        state = run_helpdesk_agent(
            question=case["question"],
            rag_service=service,
            settings=cfg,
        )
        final = state.get("final_response") or {}
        sources = final.get("sources") or []
        cit_eval = evaluate_citations(
            sources,
            expected_source=case["expected_source_document"],
            expect_citations=bool(case["expect_citations"]),
        )
        results.append(
            {
                "test_id": case["test_id"],
                "category": case["category"],
                "question": case["question"],
                "mode": final.get("mode"),
                "model": final.get("model"),
                "answer": final.get("answer", ""),
                "citation_evaluation": cit_eval,
            }
        )

    return {
        "mode": "answer_generation",
        "configured_model": cfg.GROQ_MODEL,
        "cases": results,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Run Stage 7.2 RAG Evaluation.")
    parser.add_argument(
        "--include-generation",
        action="store_true",
        help="Also run Mode B LangGraph + Groq answer-generation evaluation.",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=_DEFAULT_JSON_OUT,
        help="Path to write machine-readable JSON evaluation output.",
    )
    args = parser.parse_args()

    retrieval_report = run_deterministic_retrieval_evaluation()
    output: dict[str, Any] = {"retrieval_evaluation": retrieval_report}
    if args.include_generation:
        output["generation_evaluation"] = run_answer_generation_evaluation()
    else:
        output["generation_evaluation"] = {"mode": "skipped", "reason": "Run with --include-generation to execute."}

    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(output, indent=2), encoding="utf-8")
    print(json.dumps(output, indent=2))


if __name__ == "__main__":
    main()
