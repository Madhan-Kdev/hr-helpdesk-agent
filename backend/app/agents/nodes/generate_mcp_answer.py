"""LangGraph node converting structured MCP tool results into user-facing answers."""

from __future__ import annotations

import json
import logging
from collections.abc import Callable
from typing import Any

import httpx

from app.agents.state import HelpdeskAgentState
from app.core.config import Settings
from app.services.llm_service import is_groq_configured

logger = logging.getLogger(__name__)


def _format_structured_mcp_answer(tool_name: str | None, result: dict[str, Any]) -> str:
    """Format an accurate, deterministic answer directly from MCP JSON output."""
    emp_id = result.get("employee_id", "")

    if tool_name == "get_employee":
        return (
            f"Employee profile for **{emp_id}**:\n"
            f"- **Name:** {result.get('full_name')}\n"
            f"- **Department:** {result.get('department')}\n"
            f"- **Designation:** {result.get('designation')}\n"
            f"- **Status:** {result.get('employment_status')}"
        )

    if tool_name == "get_leave_balance":
        balances = result.get("balances") or []
        if not balances:
            return str(
                result.get(
                    "message",
                    f"No leave balance records were found for employee '{emp_id}'.",
                )
            )
        lines = [
            f"Leave balance for **{result.get('full_name', emp_id)}** (`{emp_id}`):"
        ]
        for b in balances:
            lines.append(
                f"- **{b['leave_type']} Leave:** {b['remaining_days']} remaining "
                f"(Total: {b['total_days']}, Used: {b['used_days']})"
            )
        return "\n".join(lines)

    if tool_name == "get_employee_leave_summary":
        categories = result.get("categories") or []
        totals = result.get("totals") or {}
        lines = [
            f"Leave summary for **{result.get('full_name', emp_id)}** (`{emp_id}`):"
        ]
        for cat in categories:
            lines.append(
                f"- **{cat['leave_type']} Leave:** Total {cat['total_days']}, "
                f"Used {cat['used_days']}, Remaining {cat['remaining_days']}"
            )
        if totals:
            lines.append(
                f"- **Total Across All Categories:** Total {totals.get('total_days', 0)}, "
                f"Used {totals.get('used_days', 0)}, Remaining {totals.get('remaining_days', 0)}"
            )
        return "\n".join(lines)

    return json.dumps(result, indent=2)


def make_generate_mcp_answer_node(
    settings: Settings,
) -> Callable[[HelpdeskAgentState], HelpdeskAgentState]:
    """Create an answer-generation node for structured MCP tool results."""

    def generate_mcp_answer(state: HelpdeskAgentState) -> HelpdeskAgentState:
        if state.get("mode") in ("mcp_unavailable", "error") or state.get("error_stage"):
            return {
                "answer": state.get("error")
                or "The employee data service (MCP) is currently unavailable.",
                "mode": state.get("mode", "mcp_unavailable"),  # type: ignore[typeddict-item]
                "model": None,
            }

        tool_name = state.get("mcp_tool_name")
        result = state.get("mcp_tool_result") or {}

        if result.get("error"):
            return {
                "answer": str(
                    result.get("message", "Unable to retrieve employee information.")
                ),
                "mode": "mcp_unavailable",
                "model": None,
                "error": str(result.get("message", "MCP tool error.")),
                "error_stage": "mcp_tool",
            }

        if not result.get("found", False):
            emp_id = state.get("employee_id") or result.get("employee_id") or ""
            message = str(
                result.get(
                    "message",
                    f"No employee record was found for '{emp_id}'.",
                )
            )
            return {
                "answer": message,
                "mode": "mcp_not_found",
                "model": None,
            }

        deterministic_answer = _format_structured_mcp_answer(tool_name, result)

        if not is_groq_configured(settings):
            return {
                "answer": deterministic_answer,
                "mode": "mcp_tool",
                "model": None,
            }

        # Use Groq to produce a concise, natural phrasing grounded strictly in tool JSON.
        system_prompt = (
            "You are an enterprise HR/IT Helpdesk assistant. Summarize the provided "
            "employee data JSON accurately and concisely. Do not invent or alter any values."
        )
        user_prompt = (
            f"Tool: {tool_name}\n"
            f"Tool Result JSON:\n{json.dumps(result)}\n\n"
            f"Employee Question: {state.get('question', '')}"
        )
        url = f"{settings.GROQ_API_BASE_URL.rstrip('/')}/chat/completions"
        headers = {
            "Authorization": f"Bearer {settings.GROQ_API_KEY.strip()}",
            "Content-Type": "application/json",
        }
        payload = {
            "model": settings.GROQ_MODEL,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            "temperature": 0.0,
        }
        try:
            with httpx.Client(timeout=settings.GROQ_TIMEOUT_SECONDS) as client:
                response = client.post(url, headers=headers, json=payload)
                response.raise_for_status()
                data = response.json()
                content = data["choices"][0]["message"]["content"].strip()
                return {
                    "answer": content,
                    "mode": "mcp_tool",
                    "model": settings.GROQ_MODEL,
                }
        except (httpx.HTTPError, KeyError, IndexError, ValueError) as exc:
            logger.warning(
                "Groq MCP phrasing failed (%s); using deterministic MCP formatting.",
                type(exc).__name__,
            )
            return {
                "answer": deterministic_answer,
                "mode": "mcp_tool",
                "model": None,
            }

    return generate_mcp_answer
