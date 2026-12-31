"""Tenant, User, Role, Group, Hierarchy, Agent, Service, and IdentityContext domain models."""

from datetime import datetime, timezone
from typing import Any
from pydantic import BaseModel, ConfigDict, Field, model_validator
from agentfabric.domain.enums import Environment, ExecutionMode, LifecycleStatus, RoleCode, UserStatus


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


class Role(DomainModel):
    role_code: str = Field(..., min_length=2, max_length=64)
    tenant_id: str = Field(..., min_length=2, max_length=64)
    display_name: str = Field(..., min_length=2, max_length=128)
    description: str = ""
    permissions: frozenset[str] = Field(default_factory=frozenset)
    is_system_role: bool = False
    created_at: datetime = Field(default_factory=utc_now)


class Group(DomainModel):
    group_id: str = Field(..., min_length=2, max_length=64)
    tenant_id: str = Field(..., min_length=2, max_length=64)
    name: str = Field(..., min_length=2, max_length=128)
    description: str = ""
    idp_group_ref: str | None = None
    roles: frozenset[str] = Field(default_factory=frozenset)
    created_at: datetime = Field(default_factory=utc_now)


class EmployeeIdentity(DomainModel):
    """Links an authenticated Tenant User to an external enterprise HR employee record."""

    tenant_id: str = Field(..., min_length=2, max_length=64)
    user_id: str = Field(..., min_length=1, max_length=128)
    employee_id: str = Field(..., min_length=1, max_length=64)
    source_system: str = "oracle_hcm"
    department: str | None = None
    job_title: str | None = None
    location: str | None = None
    verified: bool = True


class User(DomainModel):
    """Individual human principal belonging to exactly ONE organization (Tenant)."""

    user_id: str = Field(..., min_length=1, max_length=128)
    tenant_id: str = Field(..., min_length=2, max_length=64)
    email: str = Field(..., min_length=3, max_length=256)
    display_name: str = Field(..., min_length=1, max_length=128)
    idp_subject: str | None = None
    employee_id: str | None = None
    manager_id: str | None = None
    department: str | None = None
    roles: frozenset[str] = Field(default_factory=lambda: frozenset({RoleCode.EMPLOYEE.value}))
    groups: frozenset[str] = Field(default_factory=frozenset)
    status: UserStatus = UserStatus.ACTIVE
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)

    def is_active(self) -> bool:
        return self.status == UserStatus.ACTIVE

    @model_validator(mode="after")
    def _no_self_manager(self) -> "User":
        if self.manager_id and self.manager_id == self.user_id:
            raise ValueError("A user cannot be their own manager")
        return self


class ManagerRelationship(DomainModel):
    """Directed reporting edge inside a single tenant (user_id reports to manager_user_id)."""

    tenant_id: str = Field(..., min_length=2, max_length=64)
    user_id: str = Field(..., min_length=1, max_length=128)
    manager_user_id: str = Field(..., min_length=1, max_length=128)
    effective_from: datetime = Field(default_factory=utc_now)
    effective_to: datetime | None = None
    relationship_type: str = "LINE_MANAGER"

    @model_validator(mode="after")
    def _validate_edge(self) -> "ManagerRelationship":
        if self.user_id == self.manager_user_id:
            raise ValueError("ManagerRelationship cannot be self-referential")
        if self.effective_to and self.effective_to <= self.effective_from:
            raise ValueError("effective_to must be after effective_from")
        return self

    def is_effective(self, now: datetime | None = None) -> bool:
        ref = now or utc_now()
        if ref < self.effective_from:
            return False
        if self.effective_to is not None and ref >= self.effective_to:
            return False
        return True


class AgentIdentity(DomainModel):
    """Non-human AI agent identity — always distinct from the delegating human principal."""

    agent_id: str = Field(..., min_length=2, max_length=64)
    tenant_id: str = Field(..., min_length=2, max_length=64)
    name: str = Field(..., min_length=2, max_length=128)
    allowed_capabilities: frozenset[str] = Field(default_factory=frozenset)
    execution_mode: ExecutionMode = ExecutionMode.LIVE
    model_provider: str = "deterministic"
    status: LifecycleStatus = LifecycleStatus.PUBLISHED


class ServiceIdentity(DomainModel):
    """Machine-to-machine workload identity (e.g. scheduler, webhook receiver, connector runner)."""

    service_id: str = Field(..., min_length=2, max_length=64)
    tenant_id: str | None = None  # None ONLY for global platform system services
    name: str = Field(..., min_length=2, max_length=128)
    scopes: frozenset[str] = Field(default_factory=frozenset)
    is_platform_service: bool = False


class IdentityContext(DomainModel):
    """Canonical immutable identity context produced by AuthN middleware.

    Downstream authorization, policy, approval, execution, and audit engines MUST
    consume this context rather than untrusted request parameters or LLM arguments.
    """

    model_config = ConfigDict(extra="forbid", frozen=True, populate_by_name=True)

    tenant_id: str = Field(..., min_length=2, max_length=64)
    user_id: str = Field(..., min_length=1, max_length=128)
    employee_id: str | None = None
    email: str | None = None
    roles: frozenset[str] = Field(default_factory=frozenset)
    groups: frozenset[str] = Field(default_factory=frozenset)
    manager_id: str | None = None
    claims: dict[str, Any] = Field(default_factory=dict)
    authentication_method: str = "oidc"  # oidc | local_demo_auth | service_token
    session_id: str | None = None
    agent_id: str | None = None
    service_identity: str | None = None
    user_status: UserStatus = UserStatus.ACTIVE

    def is_active(self) -> bool:
        return self.user_status == UserStatus.ACTIVE

    def normalized_roles(self) -> frozenset[str]:
        return frozenset(r.upper() for r in self.roles)

    def has_role(self, role: str | RoleCode) -> bool:
        target = role.value if isinstance(role, RoleCode) else role
        return target.upper() in self.normalized_roles()

    def has_any_role(self, *roles: str | RoleCode) -> bool:
        norm = self.normalized_roles()
        return any((r.value if isinstance(r, RoleCode) else r).upper() in norm for r in roles)

    def is_delegated(self) -> bool:
        """True when an AI agent is acting on behalf of a human principal."""
        return bool(self.agent_id)

    def to_legacy_identity(
        self, *, managed_employee_refs: frozenset[str] = frozenset(), department: str | None = None
    ) -> Identity:
        """Backwards-compatible adapter for existing v1 PolicyEngine / ExecutionEngine callers."""
        legacy_roles = set(r.lower() for r in self.roles)
        if self.has_any_role(RoleCode.HR_ADMIN, RoleCode.TENANT_ADMIN, RoleCode.PLATFORM_ADMIN):
            legacy_roles.add("admin")
        if self.has_any_role(RoleCode.MANAGER, RoleCode.DIRECTOR):
            legacy_roles.add("manager")
        if self.has_role(RoleCode.EMPLOYEE):
            legacy_roles.add("employee")
        return Identity(
            user_id=self.user_id,
            tenant_id=self.tenant_id,
            subject=self.email or self.user_id,
            roles=frozenset(legacy_roles),
            employee_ref=self.employee_id,
            managed_employee_refs=managed_employee_refs,
            department=department,
            attributes={
                "groups": sorted(self.groups),
                "manager_id": self.manager_id,
                "authentication_method": self.authentication_method,
                "session_id": self.session_id,
                "agent_id": self.agent_id,
                "service_identity": self.service_identity,
            },
        )
