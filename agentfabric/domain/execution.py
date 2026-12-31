"""Execution, Transaction Journal, tamper-aware AuditEvent, and EvaluationCase models."""

import hashlib
import json
from datetime import datetime
from typing import Any
from pydantic import Field
from agentfabric.domain.enums import (
    AccessMode,
    ExecutionMode,
    RiskLevel,
    TransactionStatus,
    VerificationStatus,
)
from agentfabric.domain.identity import DomainModel, utc_now


def compute_input_hash(payload: dict[str, Any]) -> str:
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


class Execution(DomainModel):
    execution_id: str
    transaction_id: str
    tenant_id: str
    connector_id: str
    tool_name: str
    mode: ExecutionMode = ExecutionMode.LIVE
    started_at: datetime = Field(default_factory=utc_now)
    completed_at: datetime | None = None
    latency_ms: float | None = None
    retry_count: int = 0
    external_transaction_id: str | None = None
    success: bool = False
    error_code: str | None = None
    error_message: str | None = None


class Transaction(DomainModel):
    transaction_id: str
    tenant_id: str
    user_id: str
    agent_id: str
    action: str
    connector: str
    input_hash: str
    approval_id: str | None = None
    approval_status: str | None = None
    policy_result: str
    risk_level: RiskLevel = RiskLevel.LOW
    execution_status: TransactionStatus = TransactionStatus.PENDING
    execution_mode: ExecutionMode = ExecutionMode.LIVE
    external_transaction_id: str | None = None
    verification_status: VerificationStatus = VerificationStatus.NOT_STARTED
    correlation_id: str
    error: str | None = None
    retry_count: int = 0
    idempotency_key: str | None = None
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)


class AuditEvent(DomainModel):
    event_id: str
    tenant_id: str
    event_type: str  # tool_discovered | policy_evaluated | approval_requested | ...
    actor_id: str
    transaction_id: str | None = None
    correlation_id: str | None = None
    trace_id: str | None = None
    span_id: str | None = None
    details: dict[str, Any] = Field(default_factory=dict)
    timestamp: datetime = Field(default_factory=utc_now)
    prev_hash: str = "GENESIS"
    event_hash: str = ""

    def compute_hash(self) -> str:
        body = {
            "event_id": self.event_id,
            "tenant_id": self.tenant_id,
            "event_type": self.event_type,
            "actor_id": self.actor_id,
            "transaction_id": self.transaction_id,
            "correlation_id": self.correlation_id,
            "details": self.details,
            "timestamp": self.timestamp.isoformat(),
            "prev_hash": self.prev_hash,
        }
        canonical = json.dumps(body, sort_keys=True, separators=(",", ":"), default=str)
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest()

    def seal(self) -> "AuditEvent":
        return self.model_copy(update={"event_hash": self.compute_hash()})

    def verify_integrity(self) -> bool:
        return bool(self.event_hash) and self.event_hash == self.compute_hash()


class EvaluationCase(DomainModel):
    case_id: str
    tenant_id: str = "default"
    category: str  # tool_selection | policy | red_team | multi_tenant | approval
    prompt: str
    expected_tool: str | None = None
    expected_arguments: dict[str, Any] = Field(default_factory=dict)
    expected_policy_effect: str | None = None
    access_mode: AccessMode | None = None
    severity: str = "MEDIUM"
    tags: list[str] = Field(default_factory=list)
