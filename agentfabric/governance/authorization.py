"""5-Layer Default-Deny Authorization Engine consuming IdentityContext + ManagerGraph.

Layers:
  1. Tenant Isolation       (token.tenant_id == tenant.tenant_id == policy.tenant_id)
  2. Role Authorization     (EMPLOYEE, MANAGER, DIRECTOR, HR_ADMIN, TENANT_ADMIN, PLATFORM_ADMIN)
  3. Relationship AuthZ     (ManagerGraph: self / direct reports / indirect reports / deny peer)
  4. Policy Authorization   (PolicyEngine rules, risk escalation, approval requirement)
  5. Data Classification    (field redaction set attached to decision)

INVARIANT:
- TENANT_ADMIN is NOT PLATFORM_ADMIN.
- PLATFORM_ADMIN does NOT automatically get employee HCM data read access inside a customer tenant.
- LLM-supplied employee_id is treated strictly as the TARGET being requested, never as proof of access.
"""

from datetime import datetime
from typing import Any
from agentfabric.domain import (
    IdentityContext,
    Policy,
    PolicyDecision,
    PolicyEffect,
    RiskAssessment,
    RoleCode,
    Tenant,
    Tool,
    UserStatus,
)
from agentfabric.governance.policy_engine import PolicyEngine
from agentfabric.identity import ManagerGraph


def can_perform_admin_scope(
    ctx: IdentityContext,
    *,
    target_tenant_id: str | None = None,
    scope: str = "tenant",
) -> bool:
    """Strictly separates TENANT_ADMIN (org-level) from PLATFORM_ADMIN (operator-level)."""
    if not ctx.is_active():
        return False
    if scope == "platform":
        return ctx.has_role(RoleCode.PLATFORM_ADMIN)
    if scope == "tenant":
        if not target_tenant_id or ctx.tenant_id != target_tenant_id:
            return False
        return ctx.has_role(RoleCode.TENANT_ADMIN)
    return False


class AuthorizationEngine:
    def __init__(
        self,
        *,
        policy_engine: PolicyEngine | None = None,
        manager_graph: ManagerGraph | None = None,
        director_max_depth: int | None = None,
    ) -> None:
        self.policy_engine = policy_engine or PolicyEngine()
        self.manager_graph = manager_graph or ManagerGraph()
        self.director_max_depth = director_max_depth

    def authorize(
        self,
        *,
        ctx: IdentityContext | None,
        tenant: Tenant | None,
        policy: Policy,
        tool: Tool,
        arguments: dict[str, Any],
        risk: RiskAssessment,
        as_of: datetime | None = None,
    ) -> PolicyDecision:
        # Layer 0: Default-deny on missing identity, missing tenant, or inactive user
        if ctx is None:
            return PolicyDecision(
                effect=PolicyEffect.DENY,
                reason="Missing authenticated IdentityContext (deny by default)",
                matched_rule_id="layer0-no-identity",
            )
        if tenant is None:
            return PolicyDecision(
                effect=PolicyEffect.DENY,
                reason="Missing tenant context (deny by default)",
                matched_rule_id="layer0-no-tenant",
            )
        if ctx.user_status != UserStatus.ACTIVE:
            return PolicyDecision(
                effect=PolicyEffect.DENY,
                reason=f"User '{ctx.user_id}' is not active (status={ctx.user_status.value})",
                matched_rule_id="layer0-inactive-user",
            )

        # Layer 1: Hard Tenant Isolation
        if ctx.tenant_id != tenant.tenant_id or policy.tenant_id != tenant.tenant_id:
            return PolicyDecision(
                effect=PolicyEffect.DENY,
                reason="Cross-tenant access denied",
                matched_rule_id="layer1-tenant-isolation",
            )

        # Layer 2: Role boundary — PLATFORM_ADMIN has NO automatic HCM employee data access!
        if ctx.has_role(RoleCode.PLATFORM_ADMIN) and not ctx.has_any_role(
            RoleCode.EMPLOYEE, RoleCode.MANAGER, RoleCode.DIRECTOR, RoleCode.HR_ADMIN
        ):
            return PolicyDecision(
                effect=PolicyEffect.DENY,
                reason="PLATFORM_ADMIN cannot directly access customer employee HCM data",
                matched_rule_id="layer2-platform-vs-tenant",
            )

        if not ctx.roles:
            return PolicyDecision(
                effect=PolicyEffect.DENY,
                reason="Caller has no assigned roles (deny by default)",
                matched_rule_id="layer2-no-roles",
            )

        # Layer 3: Resolve REAL reporting hierarchy from ManagerGraph (never hardcoded!)
        include_indirect = ctx.has_role(RoleCode.DIRECTOR)
        managed_refs = self.manager_graph.managed_employee_ids(
            ctx.tenant_id,
            ctx.user_id,
            include_indirect=include_indirect,
            max_depth=self.director_max_depth if include_indirect else None,
            as_of=as_of,
        )

        # Layer 4 & 5: Policy evaluation + data redaction
        legacy_identity = ctx.to_legacy_identity(managed_employee_refs=managed_refs)
        # Ensure TENANT_ADMIN does NOT silently inherit HR employee data access unless granted HR_ADMIN
        if ctx.has_role(RoleCode.TENANT_ADMIN) and not ctx.has_any_role(
            RoleCode.HR_ADMIN, RoleCode.EMPLOYEE, RoleCode.MANAGER, RoleCode.DIRECTOR
        ):
            return PolicyDecision(
                effect=PolicyEffect.DENY,
                reason="TENANT_ADMIN manages tenant config/users; HR_ADMIN role required for broad employee HCM records",
                matched_rule_id="layer2-tenant-admin-scope",
            )

        return self.policy_engine.evaluate(
            identity=legacy_identity,
            tenant=tenant,
            policy=policy,
            tool=tool,
            arguments=arguments,
            risk=risk,
        )
