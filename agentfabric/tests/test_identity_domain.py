"""Phase 1 unit tests for AgentFabric v2 Identity, Role, Group, Hierarchy & Delegation domain."""

from datetime import datetime, timedelta, timezone
import pytest
from pydantic import ValidationError
from agentfabric.domain import (
    AgentIdentity,
    ApprovalType,
    DataClassification,
    EmployeeIdentity,
    Group,
    IdentityContext,
    ManagerRelationship,
    OperationType,
    Role,
    RoleCode,
    ServiceIdentity,
    User,
    UserStatus,
)


def test_user_lifecycle_and_self_manager_guard():
    u = User(
        user_id="user-101",
        tenant_id="acme",
        email="vishal@acme.com",
        display_name="Vishal",
        employee_id="100100",
        manager_id="user-010",
        roles=frozenset({RoleCode.EMPLOYEE.value}),
        status=UserStatus.ACTIVE,
    )
    assert u.is_active() is True
    assert u.model_copy(update={"status": UserStatus.SUSPENDED}).is_active() is False
    assert u.model_copy(update={"status": UserStatus.DEPROVISIONED}).is_active() is False

    with pytest.raises(ValidationError):
        User(
            user_id="user-101",
            tenant_id="acme",
            email="vishal@acme.com",
            display_name="Vishal",
            manager_id="user-101",
        )


def test_manager_relationship_self_ref_and_effective_window():
    now = datetime.now(timezone.utc)
    rel = ManagerRelationship(
        tenant_id="acme",
        user_id="user-101",
        manager_user_id="user-010",
        effective_from=now - timedelta(days=5),
        effective_to=now + timedelta(days=5),
    )
    assert rel.is_effective(now) is True
    assert rel.is_effective(now + timedelta(days=10)) is False

    with pytest.raises(ValidationError):
        ManagerRelationship(tenant_id="acme", user_id="u1", manager_user_id="u1")

    with pytest.raises(ValidationError):
        ManagerRelationship(
            tenant_id="acme",
            user_id="u1",
            manager_user_id="u2",
            effective_from=now,
            effective_to=now - timedelta(hours=1),
        )


def test_identity_context_immutability_delegation_and_legacy_adapter():
    ctx = IdentityContext(
        tenant_id="acme",
        user_id="user-101",
        employee_id="100100",
        email="vishal@acme.com",
        roles=frozenset({RoleCode.EMPLOYEE.value}),
        groups=frozenset({"grp-eng"}),
        manager_id="user-010",
        authentication_method="oidc",
        session_id="sess-1",
        agent_id="hr-assistant",
    )
    assert ctx.is_active() is True
    assert ctx.is_delegated() is True
    assert ctx.has_role(RoleCode.EMPLOYEE) is True
    assert ctx.has_role("HR_ADMIN") is False

    # Immutable — cannot be mutated downstream!
    with pytest.raises(ValidationError):
        ctx.tenant_id = "northstar"  # type: ignore[misc]

    legacy = ctx.to_legacy_identity()
    assert legacy.tenant_id == "acme"
    assert legacy.employee_ref == "100100"
    assert "employee" in legacy.roles
    assert legacy.attributes["agent_id"] == "hr-assistant"

    # Distinct Role, Group, EmployeeIdentity, AgentIdentity, ServiceIdentity models
    role = Role(role_code=RoleCode.TENANT_ADMIN.value, tenant_id="acme", display_name="Tenant Admin")
    grp = Group(group_id="grp-eng", tenant_id="acme", name="Engineering")
    emp_id = EmployeeIdentity(tenant_id="acme", user_id="user-101", employee_id="100100")
    agent = AgentIdentity(agent_id="hr-assistant", tenant_id="acme", name="HR Assistant")
    svc = ServiceIdentity(service_id="sync-worker", tenant_id="acme", name="Sync Worker")
    assert role.role_code == "TENANT_ADMIN" and grp.group_id == "grp-eng"
    assert emp_id.source_system == "oracle_hcm" and agent.agent_id == "hr-assistant"
    assert svc.is_platform_service is False
    assert ApprovalType.HR_APPROVAL == "HR_APPROVAL"
    assert OperationType.ADMINISTRATIVE == "ADMINISTRATIVE"
    assert DataClassification.RESTRICTED == "RESTRICTED"
