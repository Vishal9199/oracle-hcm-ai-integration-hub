"""Action, ActionPlan, Policy, RiskAssessment, and Approval domain models."""

from datetime import datetime
from typing import Any
from pydantic import Field
from agentfabric.domain.enums import (
    AccessMode,
    ApprovalStatus,
    ApprovalType,
    Environment,
    LifecycleStatus,
    PolicyEffect,
    RiskLevel,
)
from agentfabric.domain.identity import DomainModel, utc_now


class Action(DomainModel):
    action_id: str = Field(..., min_length=2, max_length=128)
    tenant_id: str = Field(..., min_length=2, max_length=64)
    tool_name: str
    connector_id: str
    capability_id: str
    access_mode: AccessMode
    arguments: dict[str, Any] = Field(default_factory=dict)
    target_entity: str | None = None
    target_ref: str | None = None
    idempotency_key: str | None = None


class ActionStep(DomainModel):
    step_number: int = Field(..., ge=1)
    title: str
    step_type: str  # resolve | validate | read | policy | risk | approval | execute | verify
    tool_name: str | None = None
    connector_id: str | None = None
    arguments: dict[str, Any] = Field(default_factory=dict)
    requires_approval: bool = False
    notes: str = ""


class ActionPlan(DomainModel):
    plan_id: str
    tenant_id: str
    user_id: str
    agent_id: str
    original_request: str
    intent: str
    steps: list[ActionStep] = Field(default_factory=list)
    systems_involved: list[str] = Field(default_factory=list)
    requires_approval: bool = False
    estimated_risk: RiskLevel = RiskLevel.LOW
    created_at: datetime = Field(default_factory=utc_now)


class PolicyRule(DomainModel):
    rule_id: str
    description: str
    effect: PolicyEffect
    tool_pattern: str = "*"  # exact tool name, prefix*, or *
    allowed_roles: frozenset[str] = Field(default_factory=frozenset)
    require_self_or_managed: bool = False
    require_approval_for_write: bool = False
    approval_type: ApprovalType | None = None
    min_risk_for_approval: RiskLevel | None = None
    priority: int = 100  # lower evaluates first


class Policy(DomainModel):
    policy_id: str
    tenant_id: str
    name: str
    version: str = "1.0.0"
    environment: Environment = Environment.DEV
    lifecycle_status: LifecycleStatus = LifecycleStatus.DRAFT
    rules: list[PolicyRule] = Field(default_factory=list)
    deny_by_default: bool = True
    updated_at: datetime = Field(default_factory=utc_now)


class PolicyDecision(DomainModel):
    effect: PolicyEffect
    reason: str
    matched_rule_id: str | None = None
    required_approval_type: ApprovalType | None = None
    redacted_fields: frozenset[str] = Field(default_factory=frozenset)
    evaluated_at: datetime = Field(default_factory=utc_now)


class RiskAssessment(DomainModel):
    risk_score: int = Field(..., ge=0, le=100)
    risk_level: RiskLevel
    reason: str
    approval_requirement: ApprovalType | None = None
    scorer: str = "deterministic-v1"  # Ready for future ML-based scorers


class Approval(DomainModel):
    approval_id: str
    tenant_id: str
    transaction_id: str | None = None
    action_id: str
    approval_type: ApprovalType
    status: ApprovalStatus = ApprovalStatus.PENDING
    requested_by: str
    approvers_required: int = Field(default=1, ge=1)
    approved_by: list[str] = Field(default_factory=list)
    denied_by: str | None = None
    reason: str = ""
    requested_at: datetime = Field(default_factory=utc_now)
    expires_at: datetime
    decided_at: datetime | None = None

    def is_expired(self, now: datetime | None = None) -> bool:
        ref = now or utc_now()
        return ref >= self.expires_at

    def is_usable_for_execution(self, now: datetime | None = None) -> bool:
        """Guarantees expired, denied, pending, or cancelled approvals can NEVER execute."""
        if self.status != ApprovalStatus.APPROVED:
            return False
        if self.is_expired(now):
            return False
        return len(self.approved_by) >= self.approvers_required
