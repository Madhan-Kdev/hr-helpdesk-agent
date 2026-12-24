# Stage 7.2, 7.3, 7.4 & 7.5 — Evaluation Suites

## Files
- `assessment_dataset.json` / `assessment_dataset.md` — Approved Stage 7.1 10-case dataset.
- `rag_evaluation.py` / `test_rag_evaluation.py` — Stage 7.2 RAG evaluation.
- `mcp_evaluation.py` / `test_mcp_evaluation.py` — Stage 7.3 MCP evaluation.
- `guardrail_evaluation.py` / `test_guardrail_evaluation.py` — Stage 7.4 Guardrail & Security evaluation.
- `voice_evaluation.py` / `test_voice_evaluation.py` — Stage 7.5 Voice evaluation (Modes A & B).

## Running
From `backend/`:

```powershell
# Automated offline evaluation tests (RAG + MCP + Guardrails + Voice, zero paid calls)
.\.venv\Scripts\pytest.exe tests/evaluation/ -v

# Stage 7.5 Voice evaluation JSON report
.\.venv\Scripts\python.exe -m tests.evaluation.voice_evaluation
```
