"""Groq LLM client with honest retrieval-only fallback when unconfigured."""

from __future__ import annotations

import logging

import httpx

from app.core.config import Settings, get_settings
from app.services.rag_service import RetrievedChunk

logger = logging.getLogger(__name__)

_PLACEHOLDER_KEYS = {"", "your_groq_api_key_here", "changeme"}


def is_groq_configured(settings: Settings) -> bool:
    """Return True when a non-placeholder GROQ_API_KEY is configured."""
    return settings.GROQ_API_KEY.strip().lower() not in _PLACEHOLDER_KEYS


def _format_context(results: list[RetrievedChunk]) -> str:
    blocks: list[str] = []
    for idx, item in enumerate(results, start=1):
        blocks.append(
            f"[{idx}] Source: {item.chunk.source} | Section: {item.chunk.section}\n"
            f"{item.chunk.text}"
        )
    return "\n\n".join(blocks)


def _build_extractive_answer(results: list[RetrievedChunk]) -> str:
    """Construct an honest policy excerpt summary when no LLM key is set."""
    top = results[0]
    lines = [
        f"Based on **{top.chunk.title}** (`{top.chunk.source}`, section: *{top.chunk.section}*):",
        "",
        top.chunk.text,
    ]
    if len(results) > 1:
        extra = ", ".join(
            f"[{idx}] `{item.chunk.source}` ({item.chunk.section})"
            for idx, item in enumerate(results[1:], start=2)
        )
        lines.extend(["", f"Related policy sections: {extra}."])
    lines.extend(
        [
            "",
            "*Note: Returning direct policy excerpts (retrieval-only mode). Set `GROQ_API_KEY` in `.env` to enable synthesized Groq LLM answers.*",
        ]
    )
    return "\n".join(lines)


def generate_grounded_answer(
    question: str,
    results: list[RetrievedChunk],
    settings: Settings | None = None,
) -> tuple[str, str, str | None]:
    """Generate a grounded answer from retrieved policy chunks.

    Returns a tuple of ``(answer, mode, model)`` where ``mode`` is one of
    ``"groq"``, ``"retrieval_only"``, or ``"no_match"``.
    """
    cfg = settings or get_settings()

    if not results:
        return (
            "I could not find relevant information in the indexed HR/IT policy documents "
            "to answer this question. Please rephrase your question or contact HR/IT Support directly.",
            "no_match",
            None,
        )

    if not is_groq_configured(cfg):
        return _build_extractive_answer(results), "retrieval_only", None

    system_prompt = (
        "You are an enterprise HR/IT Helpdesk assistant. Answer the employee's question "
        "using ONLY the provided policy context. Cite sources inline using bracketed numbers "
        "like [1] or [2]. If the context does not contain enough information, state clearly "
        "that the policy documents do not cover the question."
    )
    user_prompt = (
        f"Policy Context:\n{_format_context(results)}\n\n"
        f"Employee Question: {question}"
    )

    url = f"{cfg.GROQ_API_BASE_URL.rstrip('/')}/chat/completions"
    headers = {
        "Authorization": f"Bearer {cfg.GROQ_API_KEY.strip()}",
        "Content-Type": "application/json",
    }
    payload = {
        "model": cfg.GROQ_MODEL,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
        "temperature": 0.1,
    }

    try:
        with httpx.Client(timeout=cfg.GROQ_TIMEOUT_SECONDS) as client:
            response = client.post(url, headers=headers, json=payload)
            response.raise_for_status()
            data = response.json()
            content = data["choices"][0]["message"]["content"].strip()
            return content, "groq", cfg.GROQ_MODEL
    except (httpx.HTTPError, KeyError, IndexError, ValueError) as exc:
        logger.warning("Groq API request failed (%s); falling back to retrieval-only mode.", type(exc).__name__)
        fallback = _build_extractive_answer(results)
        return (
            f"{fallback}\n\n*(Groq LLM call was unavailable; displayed direct policy excerpts instead.)*",
            "retrieval_only",
            None,
        )
