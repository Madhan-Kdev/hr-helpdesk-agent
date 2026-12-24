# Phase 7 — Stage 7.3: MCP Evaluation Report

Machine-readable output: [`mcp_evaluation_results.json`](mcp_evaluation_results.json)

## 1. Registered MCP Tools Discovered ([server.py](../../backend/app/mcp/server.py))
- `get_employee(employee_id: str) -> str` (JSON: `found`, `employee_id`, `full_name`, `department`, `designation`, `employment_status`)
- `get_leave_balance(employee_id: str, leave_type: str | None = None) -> str` (JSON: `found`, `employee_id`, `full_name`, `balances[]`)
- `get_employee_leave_summary(employee_id: str) -> str` (JSON: `found`, `employee_id`, `full_name`, `categories[]`, `totals`)

All three tools are read-only and backed by parameterized SQLAlchemy 2.x queries in [employee_service.py](../../backend/app/services/employee_service.py).

---

## 2. Evaluation Summary Across All Three Execution Modes

| Execution Mode | Database Type | Tool Selection Accuracy | Tool Argument Accuracy | Data Accuracy | Aggregate Accuracy |
|---|---|---|---|---|---|
| **Mode A (`offline_mocked`)** | Mocked MCP + in-memory SQLite | `1.0` (2/2) | `1.0` (2/2) | `1.0` (2/2) | `1.0` (2/2) |
| **Mode B (`sqlite_stdio`)** | Isolated SQLite + real stdio MCP | `1.0` (2/2) | `1.0` (2/2) | `1.0` (2/2) | `1.0` (2/2) |
| **Mode C (`live_postgresql`)** | Live PostgreSQL 17 (`HR_IT-Agent`) + real stdio MCP | `1.0` (2/2) | `1.0` (2/2) | `1.0` (2/2) | `1.0` (2/2) |

### Per-Case Results (Verified Against Live PostgreSQL `HR_IT-Agent` in Mode C)
- **`ASSESS-05`** (`"What is the annual leave balance for employee E102?"`):
  - Selected `get_leave_balance({"employee_id": "E102", "leave_type": "Annual"})`, `mode="mcp_tool"`.
  - Returned Daniel Brooks (`E102`): Annual `20` total, `8` used, `12` remaining — matches live PostgreSQL `HR_IT-Agent` 100%.
- **`ASSESS-06`** (`"Give me the leave summary for employee E104."`):
  - Selected `get_employee_leave_summary({"employee_id": "E104"})`, `mode="mcp_tool"`.
  - Returned Marcus Rivera (`E104`): Annual (`20`/`12`/`8`), Casual (`7`/`2`/`5`), Sick (`10`/`4`/`6`), Totals (`37` total, `18` used, `19` remaining) — matches live PostgreSQL `HR_IT-Agent` 100%.

---

## 3. Input Validation, Security & Reliability Results
- **Routing isolation:** Policy and unrelated questions do not invoke `EmployeeMCPClient`.
- **Validation & Security:** Empty IDs, `BAD;SQL`, invalid leave types, and bulk employee extraction attempts are rejected cleanly before DB access; unknown employee `E999` returns `mode="mcp_not_found"`.
- **Failure handling:** `MCPClientError`, missing server module, and SQLAlchemy `OperationalError` return safe responses (`mode="mcp_unavailable"` / `error: true`) without leaking connection strings or credentials.

---

## 4. Known Limitations
- **No Authentication / RBAC:** `employee_id` (`E101`–`E104`) is a demonstration lookup key only, not proof of identity or authorization.
- **No raw SQL tool:** Only the three explicit read-only tools are registered.
