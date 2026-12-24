"""Safe structured security-event logging without leaking secrets or raw PII."""

from __future__ import annotations

import json
import logging
from datetime import datetime, timezone
from typing import Any

from app.security.schemas import RiskLevel, SecurityDecision

logger = logging.getLogger("app.security")


def log_security_event(
    *,
    event_type: str,
    decision: SecurityDecision,
    risk_level: RiskLevel,
    reason_code: str,
    stage: str,
    correlation_id: str = "",
    metadata: dict[str, Any] | None = None,
) -> None:
    """Record a structured security event without logging raw prompts, PII, or secrets.

    Ordinary allowed requests are not logged at INFO/WARNING to avoid log noise.
    """
    if decision == "allow" and risk_level == "none":
        return

    payload: dict[str, Any] = {
        "event_type": event_type,
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "decision": decision,
        "risk_level": risk_level,
        "reason_code": reason_code,
        "stage": stage,
        "correlation_id": correlation_id or "none",
    }
    if metadata:
        # Only allow safe non-sensitive scalar/list metadata fields.
        safe_meta = {
            k: v
            for k, v in metadata.items()
            if k in {"categories", "match_count", "score", "scope", "chunks_filtered"}
        }
        if safe_meta:
            payload["metadata"] = safe_meta

    level = logging.WARNING if decision == "block" else logging.INFO
    logger.log(level, "SECURITY_EVENT %s", json.dumps(payload, sort_keys=True))
