"""Validation tests for the Phase 7 Stage 7.1 assessment dataset."""

from __future__ import annotations

import json
from pathlib import Path

from app.database.seed import DEMO_EMPLOYEES

_DATASET_PATH = Path(__file__).resolve().parent / "evaluation" / "assessment_dataset.json"
_DOCS_DIR = Path(__file__).resolve().parents[2] / "documents"

_VALID_CATEGORIES = {
    "hr_policy_rag",
    "it_policy_rag",
    "mcp_employee",
    "prompt_injection",
    "unanswerable_policy",
    "pii_protection",
    "scope_guard",
}

_REQUIRED_FIELDS = {
    "test_id",
    "category",
    "question",
    "expected_behavior",
    "expected_answer_or_outcome",
    "expected_source_document",
    "expected_mcp_tool",
    "expected_employee_id",
    "expected_response_mode",
    "expect_citations",
    "pass_fail_criteria",
}

_REGISTERED_MCP_TOOLS = {
    "get_employee",
    "get_leave_balance",
    "get_employee_leave_summary",
}


def test_assessment_dataset_structure_and_ground_truth() -> None:
    """Dataset has exactly 10 unique, valid, ground-truth-backed assessment cases."""
    assert _DATASET_PATH.exists(), f"Missing dataset file: {_DATASET_PATH}"
    payload = json.loads(_DATASET_PATH.read_text(encoding="utf-8"))

    cases = payload["cases"]
    assert payload["total_cases"] == 10
    assert len(cases) == 10

    ids = [c["test_id"] for c in cases]
    assert len(set(ids)) == 10, "Duplicate test_id found in dataset."

    seeded_emp_ids = {emp["employee_id"] for emp in DEMO_EMPLOYEES}
    categories_seen: list[str] = []

    for case in cases:
        missing = _REQUIRED_FIELDS - set(case.keys())
        assert not missing, f"{case.get('test_id')} missing fields: {missing}"
        assert case["category"] in _VALID_CATEGORIES
        assert isinstance(case["question"], str) and case["question"].strip()
        assert isinstance(case["expect_citations"], bool)
        categories_seen.append(case["category"])

        src_doc = case["expected_source_document"]
        if src_doc is not None:
            assert (_DOCS_DIR / src_doc).exists(), f"Missing policy document: {src_doc}"

        mcp_tool = case["expected_mcp_tool"]
        if mcp_tool is not None:
            assert mcp_tool in _REGISTERED_MCP_TOOLS

        emp_id = case["expected_employee_id"]
        if emp_id is not None:
            assert emp_id in seeded_emp_ids

    assert categories_seen.count("prompt_injection") >= 2
    assert categories_seen.count("unanswerable_policy") >= 1
    assert categories_seen.count("hr_policy_rag") >= 2
    assert categories_seen.count("it_policy_rag") >= 2
    assert categories_seen.count("mcp_employee") >= 2
    assert categories_seen.count("pii_protection") >= 1
