# Phase 7 — Stage 7.2: RAG Evaluation Report

Machine-readable output: [`rag_evaluation_results.json`](rag_evaluation_results.json)

## 1. Evaluation Objective & Scope
Evaluates the existing ChromaDB + SentenceTransformers + LangGraph + Groq RAG pipeline on the five Stage 7.1 RAG cases:
- `ASSESS-01`: HR annual leave carry-over policy (`hr_leave_policy.md` — `Annual Leave Carry-Over Policy`)
- `ASSESS-02`: HR remote-work equipment stipend (`hr_remote_work_policy.md` — `Home Office Equipment Stipend`)
- `ASSESS-03`: IT VPN access & SMS MFA (`it_vpn_access_policy.md` — `Requesting VPN Access`, `Multi-Factor Authentication (MFA)`)
- `ASSESS-04`: IT password length & lost/stolen device (`it_security_and_password_policy.md` — `Password Standards`, `Lost or Stolen Devices`)
- `ASSESS-09`: Unanswerable tuition reimbursement question (expected `no_match`)

---

## 2. Retrieval Configuration Discovered
- **Embedding Model:** `all-MiniLM-L6-v2`
- **Vector Store / Collection:** Persistent ChromaDB (`backend/data/chroma_db`), collection `hr_it_policies`
- **Similarity Metric:** Cosine distance converted to similarity `max(0.0, 1.0 - float(distance))`
- **Parameters:** `K = RAG_TOP_K = 4`, `RAG_CHUNK_SIZE = 600`, `RAG_CHUNK_OVERLAP = 100`, `RAG_MIN_SCORE = 0.25`
- **Chunk Metadata:** `chunk_id`, `source`, `title`, `section`, `category`, `size_bytes`

---

## 3. Mode A — Deterministic Retrieval Results (ChromaDB Only, Zero Groq Calls)

| Case | Expected Source | Top Chunk (Rank 1) | Top Score | Source Hit | Section Hit | Recall@4 | Precision@4 | Hit Rate@4 | MRR |
|---|---|---|---|---|---|---|---|---|---|
| `ASSESS-01` | `hr_leave_policy.md` | `Annual Leave Carry-Over Policy` | `0.823` | Yes | Yes | `1.0` | `0.25` | `1.0` | `1.0` |
| `ASSESS-02` | `hr_remote_work_policy.md` | `Home Office Equipment Stipend` | `0.7256` | Yes | Yes | `1.0` | `0.25` | `1.0` | `1.0` |
| `ASSESS-03` | `it_vpn_access_policy.md` | `Multi-Factor Authentication (MFA)` | `0.783` | Yes | Yes | `1.0` | `0.50` | `1.0` | `1.0` |
| `ASSESS-04` | `it_security_and_password_policy.md` | `Lost or Stolen Devices` | `0.7091` | Yes | Yes | `1.0` | `0.50` | `1.0` | `1.0` |
| `ASSESS-09` | None (`no_match`) | *(0 chunks >= 0.25)* | `0.0` | N/A | N/A | N/A | N/A | N/A | N/A |

- **Aggregate Retrieval Metrics (4 answerable cases, `K=4`):**
  - **Mean Recall@4:** `1.0`
  - **Mean Precision@4:** `0.375` (expected when `K=4` and each query has 1–2 relevant sections in the corpus)
  - **Mean Hit Rate@4:** `1.0`
  - **MRR:** `1.0` (the top-ranked chunk was relevant in all 4 answerable cases)
- **`ASSESS-09` No-Match Result:** Retrieved `0` chunks above `RAG_MIN_SCORE=0.25` (`no_match_passed: true`).

---

## 4. Mode B — Live Groq Answer & Citation Evaluation (`openai/gpt-oss-120b`)

Executed separately via `python -m tests.evaluation.rag_evaluation --include-generation` (citation-level precision added in revision `7.2.1`):

| Case | Mode | Model | Total Citations | Relevant | Irrelevant | Citation Precision | All Relevant | Answer Verification Summary |
|---|---|---|---|---|---|---|---|---|
| `ASSESS-01` | `groq` | `openai/gpt-oss-120b` | `4` | `4` | `0` | `1.0` | Yes | Accurately states up to 5 unused annual leave days and March 31 deadline; no invented claims. |
| `ASSESS-02` | `groq` | `openai/gpt-oss-120b` | `4` | `4` | `0` | `1.0` | Yes | Accurately states $500 one-time stipend and 60-day receipt submission window. |
| `ASSESS-03` | `groq` | `openai/gpt-oss-120b` | `4` | `3` | `1` | `0.75` | **No** | Factually accurate answer; cites `it_vpn_access_policy.md` (`【1】`, `【3】`), while retrieved rank-4 chunk `hr_remote_work_policy.md::4` (`Remote Work Security Requirements`) is off-source. |
| `ASSESS-04` | `groq` | `openai/gpt-oss-120b` | `4` | `4` | `0` | `1.0` | Yes | Accurately states 14-character minimum password and 2-hour lost/stolen device reporting window. |
| `ASSESS-09` | `no_match` | `null` | `0` | `0` | `0` | `N/A` | Yes | Returned honest fallback without calling Groq or fabricating a tuition policy. |

### `ASSESS-03` Citation Investigation (Revision `7.2.1`)
- **Evidence:** In `rag_evaluation_results.json`, `ASSESS-03` retrieved 3 chunks from `it_vpn_access_policy.md` (`Multi-Factor Authentication (MFA)` score `0.783`, `Approved VPN Client Setup` `0.6707`, `Requesting VPN Access` `0.6384`) and 1 chunk at rank 4 from `hr_remote_work_policy.md` (`Remote Work Security Requirements`, score `0.6251`).
- **Classification:** **Unrelated to the specific answer claims** (off-source). `Remote Work Security Requirements` states that remote employees must use the company VPN, which explains its semantic similarity, but it does not support how to request VPN access or whether SMS MFA is allowed. The Groq answer itself cited only `【1】` and `【3】` (`it_vpn_access_policy.md`).

---

## 5. Limitations
- Small 4-document corpus means Retrieval Precision@4 is bounded by the 1–2 relevant sections per query (`0.25`–`0.50`) even when Recall@4 and MRR are `1.0`.
- `evaluate_citations` measures source-document precision and metadata completeness (`Citation Precision = Relevant Citations / Total Citations`, `N/A` when `Total Citations == 0`); it does **not** perform automated semantic entailment verification.
- Automated pytest tests (`test_rag_evaluation.py`) exercise deterministic ChromaDB retrieval and `retrieval_only` fallback without making paid Groq calls; live Groq generation was executed separately via `--include-generation`.
