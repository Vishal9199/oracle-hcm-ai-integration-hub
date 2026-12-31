"""Connector, Connection, Capability, Tool, and SemanticEntity domain models."""

from datetime import datetime
from typing import Any
from pydantic import Field
from agentfabric.domain.enums import (
    AccessMode,
    ApprovalType,
    ConnectionStatus,
    Environment,
    LifecycleStatus,
    RiskLevel,
)
from agentfabric.domain.identity import DomainModel, utc_now


class PromotionMetadata(DomainModel):
    from_environment: Environment | None = None
    to_environment: Environment = Environment.DEV
    promoted_by: str | None = None
    promoted_at: datetime | None = None
    notes: str | None = None


class Connector(DomainModel):
    connector_id: str = Field(..., min_length=2, max_length=64)
    vendor: str = Field(..., min_length=2, max_length=64)
    display_name: str
    version: str = "1.0.0"
    supported_entities: list[str] = Field(default_factory=list)
    supported_operations: list[str] = Field(default_factory=list)
    is_mock: bool = False


class Connection(DomainModel):
    connection_id: str = Field(..., min_length=2, max_length=64)
    tenant_id: str = Field(..., min_length=2, max_length=64)
    connector_id: str = Field(..., min_length=2, max_length=64)
    environment: Environment = Environment.DEV
    base_url: str
    auth_mode: str = "oauth_client_credentials"
    secret_ref: str | None = None  # Reference to secret store key — never raw secret!
    status: ConnectionStatus = ConnectionStatus.UNKNOWN
    last_checked_at: datetime | None = None
    config: dict[str, Any] = Field(default_factory=dict)


class Capability(DomainModel):
    capability_id: str = Field(..., min_length=2, max_length=128)
    connector_id: str = Field(..., min_length=2, max_length=64)
    name: str = Field(..., min_length=2, max_length=128)
    description: str
    entity: str = Field(..., min_length=2, max_length=64)  # Canonical entity (e.g. Employee, Leave, Incident)
    access_mode: AccessMode = AccessMode.READ
    input_schema: dict[str, Any] = Field(default_factory=dict)
    output_schema: dict[str, Any] = Field(default_factory=dict)
    lifecycle_status: LifecycleStatus = LifecycleStatus.DRAFT
    version: str = "1.0.0"
    source: str = "manual"  # manual | openapi | describe | connector_metadata
    validation_rules: list[str] = Field(default_factory=list)
    policy_template: dict[str, Any] = Field(default_factory=dict)
    generated_test_cases: list[dict[str, Any]] = Field(default_factory=list)
    promotion: PromotionMetadata = Field(default_factory=PromotionMetadata)


class Tool(DomainModel):
    name: str = Field(..., min_length=2, max_length=128)
    description: str
    input_schema: dict[str, Any] = Field(default_factory=dict)
    output_schema: dict[str, Any] = Field(default_factory=dict)
    risk_level: RiskLevel = RiskLevel.LOW
    required_roles: frozenset[str] = Field(default_factory=frozenset)
    connector: str = Field(..., min_length=2, max_length=64)
    capability: str = Field(..., min_length=2, max_length=128)
    read_or_write: AccessMode = AccessMode.READ
    approval_required: bool = False
    approval_type: ApprovalType | None = None
    idempotency_policy: str = "none"  # none | deterministic_key | caller_key
    timeout_policy_seconds: float = 15.0
    verification_strategy: str = "none"  # none | query_existing_record | status_check
    lifecycle_status: LifecycleStatus = LifecycleStatus.DRAFT


class SemanticEntity(DomainModel):
    entity_name: str = Field(..., min_length=2, max_length=64)
    description: str
    fields: dict[str, str] = Field(default_factory=dict)  # field_name -> canonical type/description
    primary_key: str
    sensitive_fields: frozenset[str] = Field(default_factory=frozenset)
    updated_at: datetime = Field(default_factory=utc_now)
