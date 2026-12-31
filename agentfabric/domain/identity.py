"""Tenant, Identity, and Agent domain models."""

from datetime import datetime, timezone
from typing import Any
from pydantic import BaseModel, ConfigDict, Field
from agentfabric.domain.enums import Environment, ExecutionMode, LifecycleStatus


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class DomainModel(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)


class Tenant(DomainModel):
    tenant_id: str = Field(..., min_length=2, max_length=64)
    name: str = Field(..., min_length=2, max_length=128)
    environment: Environment = Environment.DEV
    status: LifecycleStatus = LifecycleStatus.APPROVED
    execution_mode: ExecutionMode = ExecutionMode.LIVE
    settings: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime = Field(default_factory=utc_now)


class Identity(DomainModel):
    user_id: str = Field(..., min_length=1, max_length=128)
    tenant_id: str = Field(..., min_length=2, max_length=64)
    subject: str = Field(..., min_length=1, max_length=256)
    roles: frozenset[str] = Field(default_factory=frozenset)
    scopes: frozenset[str] = Field(default_factory=frozenset)
    # Optional enterprise linkage (vendor-neutral external identifier, NOT trusted from LLM args)
    employee_ref: str | None = None
    managed_employee_refs: frozenset[str] = Field(default_factory=frozenset)
    department: str | None = None
    attributes: dict[str, Any] = Field(default_factory=dict)


class Agent(DomainModel):
    agent_id: str = Field(..., min_length=2, max_length=64)
    tenant_id: str = Field(..., min_length=2, max_length=64)
    name: str = Field(..., min_length=2, max_length=128)
    description: str = ""
    allowed_capabilities: frozenset[str] = Field(default_factory=frozenset)
    execution_mode: ExecutionMode = ExecutionMode.LIVE
    model_provider: str = "deterministic"
    status: LifecycleStatus = LifecycleStatus.DRAFT
    created_at: datetime = Field(default_factory=utc_now)
