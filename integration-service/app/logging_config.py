"""Structured JSON logging with automatic secret/PII redaction."""

import json
import logging
from datetime import datetime, timezone
from typing import Any

REDACTED_KEYS = {
    "authorization",
    "access_token",
    "client_secret",
    "password",
    "private_key",
    "secret",
    "token",
    "dateofbirth",
}


def _sanitize(obj: Any) -> Any:
    if isinstance(obj, dict):
        return {
            k: ("[REDACTED]" if k.lower() in REDACTED_KEYS else _sanitize(v))
            for k, v in obj.items()
        }
    if isinstance(obj, list):
        return [_sanitize(item) for item in obj]
    return obj


def log_event(
    logger: logging.Logger,
    event: str,
    *,
    correlation_id: str | None = None,
    operation: str | None = None,
    person_number: str | None = None,
    status: int | str | None = None,
    duration_ms: float | None = None,
    retry_count: int = 0,
    level: int = logging.INFO,
    extra: dict[str, Any] | None = None,
) -> None:
    record: dict[str, Any] = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "service": "integration-service",
        "event": event,
    }
    if correlation_id:
        record["correlationId"] = correlation_id
    if operation:
        record["operation"] = operation
    if person_number:
        record["personNumber"] = person_number
    if status is not None:
        record["status"] = status
    if duration_ms is not None:
        record["durationMs"] = round(duration_ms, 2)
    if retry_count:
        record["retryCount"] = retry_count
    if extra:
        record.update(_sanitize(extra))
    logger.log(level, json.dumps(record))
