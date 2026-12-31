"""OpenTelemetry-compatible tracing span helper (no heavy SDK required)."""

import time
import uuid
from dataclasses import dataclass, field
from typing import Any


@dataclass
class TraceSpan:
    trace_id: str = field(default_factory=lambda: uuid.uuid4().hex)
    span_id: str = field(default_factory=lambda: uuid.uuid4().hex[:16])
    tenant_id: str = "default"
    agent_id: str = "default"
    tool: str | None = None
    connector: str | None = None
    policy_decision: str | None = None
    approval: str | None = None
    retry_count: int = 0
    result: str | None = None
    started_at: float = field(default_factory=time.perf_counter)
    latency_ms: float | None = None

    def finish(self, result: str) -> dict[str, Any]:
        self.result = result
        self.latency_ms = round((time.perf_counter() - self.started_at) * 1000, 2)
        return {
            "trace_id": self.trace_id,
            "span_id": self.span_id,
            "tenant_id": self.tenant_id,
            "agent_id": self.agent_id,
            "tool": self.tool,
            "connector": self.connector,
            "policy_decision": self.policy_decision,
            "approval": self.approval,
            "latency_ms": self.latency_ms,
            "retry_count": self.retry_count,
            "result": self.result,
        }
