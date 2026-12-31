"""Append-only, SHA-256 hash-chained tamper-aware Audit Trail (never logs secrets)."""

import uuid
from typing import Any
from agentfabric.domain import AuditEvent

REDACTED_KEYS = {
    "authorization",
    "password",
    "secret",
    "client_secret",
    "access_token",
    "private_key",
    "token",
    "api_key",
}


def _redact(obj: Any) -> Any:
    if isinstance(obj, dict):
        return {
            k: ("[REDACTED]" if k.lower() in REDACTED_KEYS else _redact(v))
            for k, v in obj.items()
        }
    if isinstance(obj, list):
        return [_redact(x) for x in obj]
    return obj


class AuditTrail:
    def __init__(self) -> None:
        self._events: list[AuditEvent] = []

    def record(
        self,
        *,
        tenant_id: str,
        event_type: str,
        actor_id: str,
        transaction_id: str | None = None,
        correlation_id: str | None = None,
        trace_id: str | None = None,
        span_id: str | None = None,
        details: dict[str, Any] | None = None,
    ) -> AuditEvent:
        prev_hash = self._events[-1].event_hash if self._events else "GENESIS"
        event = AuditEvent(
            event_id=f"evt-{uuid.uuid4().hex[:12]}",
            tenant_id=tenant_id,
            event_type=event_type,
            actor_id=actor_id,
            transaction_id=transaction_id,
            correlation_id=correlation_id,
            trace_id=trace_id,
            span_id=span_id,
            details=_redact(details or {}),
            prev_hash=prev_hash,
        ).seal()
        self._events.append(event)
        return event

    def list_events(
        self, *, tenant_id: str | None = None, transaction_id: str | None = None
    ) -> list[AuditEvent]:
        rows = self._events
        if tenant_id:
            rows = [e for e in rows if e.tenant_id == tenant_id]
        if transaction_id:
            rows = [e for e in rows if e.transaction_id == transaction_id]
        return list(rows)

    def verify_chain(self) -> tuple[bool, str | None]:
        """Verifies every event hash and chain link from GENESIS to head."""
        expected_prev = "GENESIS"
        for evt in self._events:
            if evt.prev_hash != expected_prev:
                return False, f"Broken chain link at {evt.event_id}"
            if not evt.verify_integrity():
                return False, f"Tampered payload detected at {evt.event_id}"
            expected_prev = evt.event_hash
        return True, None
