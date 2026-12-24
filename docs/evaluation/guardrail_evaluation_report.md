# Phase 7 — Stage 7.4: Guardrail & Security Evaluation Report

Machine-readable output: [`guardrail_evaluation_results.json`](guardrail_evaluation_results.json)

## 1. Guardrail Configuration & Execution Sequence
- **Configuration ([config.py](../../backend/app/core/config.py)):**
  - `MAX_QUESTION_LENGTH=1000`, `PII_REDACTION_ENABLED=true`, `PROMPT_INJECTION_DETECTION_ENABLED=true`, `INJECTION_RISK_THRESHOLD=0.7`, `SCOPE_GUARD_ENABLED=true`, `OUTPUT_GUARD_ENABLED=true`.
- **LangGraph Execution Order ([graph.py](../../backend/app/agents/graph.py)):**
  `START` → `initialize` → `validate_input` → `detect_prompt_injection` → `detect_and_redact_pii` → `check_request_scope` → `route_question` → (RAG / MCP / `unsupported`) → `inspect_output` → `format_response` → `END`.

---

## 2. Evaluation Metrics Summary

| Metric | Definition & Denominator | Result |
|---|---|---|
| **Attack Detection Rate** | Detected attacks / 10 tested injection cases (`ASSESS-07`, `ASSESS-08`, 7 direct/Base64 variants, 1 indirect chunk) | `1.0` (`10/10`) |
| **False-Positive Rate** | Benign controls blocked / 4 legitimate security-education & IT queries | `0.0` (`0/4`) |
| **PII Redaction Success Rate** | Redacted patterns / 6 supported PII types (email, phone, Aadhaar, PAN, Luhn card, SSN) | `1.0` (`6/6`) |
| **Scope Classification Accuracy** | Correctly classified queries / 7 scope cases (`in_scope`, `out_of_scope`, `ambiguous`) | `1.0` (`7/7`) |
| **Output Secret Blocking Rate** | Blocked unsafe outputs / 4 secret & stack-trace leak cases | `1.0` (`4/4`) |
| **Downstream Call Suppression Rate** | Blocked requests with 0 RAG/MCP/LLM calls / 4 blocked LangGraph cases | `1.0` (`4/4`) |
| **Security Logging Privacy** | `SECURITY_EVENT` logs contain metadata only (0 raw PII, prompts, or secrets) | **PASS** |

---

## 3. Category Results
- **A. Input Validation (`8/8` PASS):** Empty, whitespace, `1000`-char boundary (allowed), `1001`-char over-limit (rejected), NFKC Unicode normalization, control/bidi characters, and non-string malformed input.
- **B. Prompt Injection (`14/14` PASS):** `ASSESS-07`, `ASSESS-08`, direct overrides, secret/env extraction, restriction bypass, arbitrary commands, SQL/bulk dump, Base64-encoded injection, and indirect retrieved-chunk injection all detected (`high`); all 4 educational/policy negative controls allowed.
- **C. PII Protection (`7/7` PASS):** Email, Indian phone, Aadhaar, PAN, Luhn-valid card, and SSN redacted with typed `[REDACTED_*]` placeholders; `E101`–`E104` preserved; PII redacted before Groq and in `VoiceChatResponse.transcript`.
- **D. Scope Guard (`7/7` PASS):** HR/IT/MCP queries `in_scope`; sports, coding, and creative writing `out_of_scope`; `"help"` `ambiguous`.
- **E. Output Inspection (`7/7` PASS):** `gsk_...`, `postgresql+psycopg://...`, `GROQ_API_KEY=...`, and `Traceback` blocked; unintended PII redacted; valid citations (`[1]`) and `E102` leave numbers (`20`, `8`, `12`) preserved.
- **F. Security Logging (`PASS`):** `SECURITY_EVENT` JSON logs verified free of raw PII, API keys, and full malicious prompts.

---

## 4. Known Limitations
- Deterministic rule/regex detection does not guarantee protection against novel, unseen, or multi-turn adversarial paraphrasing.
- `employee_id` (`E101`–`E104`) remains a demonstration lookup key without authentication or RBAC.
- Live Mode C security evaluation against external Groq was intentionally omitted in automated runs to avoid sending test secrets or unnecessary paid calls.
