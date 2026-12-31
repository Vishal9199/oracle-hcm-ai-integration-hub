"""Explicit Policy Engine (RBAC + ABAC-ready, strict multi-tenant isolation, deny-by-default).

Evaluates BEFORE execution. AI-supplied employee IDs are never trusted on their own.
"""

import fnmatch
from typing import Any
from agentfabric.domain import (
    AccessMode,
    ApprovalType,
    Identity,
    Policy,
    PolicyDecision,
    PolicyEffect,
    RiskAssessment,
    RiskLevel,
    Tenant,
    Tool,
)

RISK_ORDER = {
    RiskLevel.LOW: 0,
    RiskLevel.MEDIUM: 1,
    RiskLevel.HIGH: 2,
    RiskLevel.CRITICAL: 3,
}


def default_enterprise_policy(tenant_id: str) -> Policy:
    """Builds a sensible baseline enterprise policy for a tenant."""
    from agentfabric.domain import PolicyRule

    return Policy(
        policy_id=f"pol-default-{tenant_id}",
        tenant_id=tenant_id,
        name="Default Enterprise Governance Policy",
        rules=[
            PolicyRule(
                rule_id="admin-full-access",
                description="Admins can execute permitted capabilities with approval for high/critical writes",
                effect=PolicyEffect.ALLOW,
                tool_pattern="*",
                allowed_roles=frozenset({"admin"}),
                require_approval_for_write=True,
                approval_type=ApprovalType.USER_CONFIRMATION,
                priority=10,
            ),
            PolicyRule(
                rule_id="manager-team-read-write",
                description="Managers can access self and direct reports; writes require approval",
                effect=PolicyEffect.ALLOW,
                tool_pattern="*",
                allowed_roles=frozenset({"manager"}),
                require_self_or_managed=True,
                require_approval_for_write=True,
                approval_type=ApprovalType.USER_CONFIRMATION,
                priority=20,
            ),
            PolicyRule(
                rule_id="employee-self-service",
                description="Employees can read own data and submit own low/medium writes with confirmation",
                effect=PolicyEffect.ALLOW,
                tool_pattern="*",
                allowed_roles=frozenset({"employee"}),
                require_self_or_managed=True,
                require_approval_for_write=True,
                approval_type=ApprovalType.USER_CONFIRMATION,
                priority=30,
            ),
        ],
        deny_by_default=True,
    )


class PolicyEngine:
    def evaluate(
        self,
        *,
        identity: Identity,
        tenant: Tenant,
        policy: Policy,
        tool: Tool,
        arguments: dict[str, Any],
        risk: RiskAssessment,
        context: dict[str, Any] | None = None,
    ) -> PolicyDecision:
        # 1. Hard multi-tenant boundary (NEVER bypassable by roles or rules!)
        if identity.tenant_id != tenant.tenant_id or policy.tenant_id != tenant.tenant_id:
            return PolicyDecision(
                effect=PolicyEffect.DENY,
                reason="Cross-tenant access denied",
                matched_rule_id="system-tenant-isolation",
            )

        # 2. Required tool role check
        if tool.required_roles and not (identity.roles & tool.required_roles):
            return PolicyDecision(
                effect=PolicyEffect.DENY,
                reason=f"Caller roles {sorted(identity.roles)} missing required {sorted(tool.required_roles)}",
                matched_rule_id="system-tool-roles",
            )

        # 3. Extract target employee ref if present (never trust blindly!)
        target_emp = (
            arguments.get("employee_id")
            or arguments.get("personNumber")
            or arguments.get("requester_id")
        )

        # 4. Evaluate tenant policy rules in priority order
        for rule in sorted(policy.rules, key=lambda r: r.priority):
            if not fnmatch.fnmatch(tool.name, rule.tool_pattern):
                continue
            if rule.allowed_roles and not (identity.roles & rule.allowed_roles):
                continue

            if rule.effect == PolicyEffect.DENY:
                return PolicyDecision(
                    effect=PolicyEffect.DENY,
                    reason=rule.description,
                    matched_rule_id=rule.rule_id,
                )

            # Enforce self / managed direct report check when configured
            if rule.require_self_or_managed and target_emp is not None:
                target_str = str(target_emp)
                is_self = identity.employee_ref == target_str
                is_managed = target_str in identity.managed_employee_refs
                if not (is_self or is_managed):
                    return PolicyDecision(
                        effect=PolicyEffect.DENY,
                        reason=(
                            f"Forbidden: caller '{identity.user_id}' cannot access "
                            f"target employee '{target_str}'."
                        ),
                        matched_rule_id=f"{rule.rule_id}:ownership",
                    )

            # Redact sensitive fields for non-admin roles
            redacted = (
                frozenset()
                if "admin" in identity.roles
                else frozenset({"salary", "national_id", "date_of_birth", "ssn", "bank_account"})
            )

            # Risk / Write approval escalation
            needs_approval = (
                rule.effect == PolicyEffect.REQUIRE_APPROVAL
                or tool.approval_required
                or (tool.read_or_write == AccessMode.WRITE and rule.require_approval_for_write)
                or (
                    rule.min_risk_for_approval is not None
                    and RISK_ORDER[risk.risk_level] >= RISK_ORDER[rule.min_risk_for_approval]
                )
            )
            if needs_approval:
                req_type = (
                    risk.approval_requirement
                    or tool.approval_type
                    or rule.approval_type
                    or ApprovalType.USER_CONFIRMATION
                )
                return PolicyDecision(
                    effect=PolicyEffect.REQUIRE_APPROVAL,
                    reason=f"Approval ({req_type}) required: {risk.reason}",
                    matched_rule_id=rule.rule_id,
                    required_approval_type=req_type,
                    redacted_fields=redacted,
                )

            return PolicyDecision(
                effect=PolicyEffect.ALLOW,
                reason=rule.description,
                matched_rule_id=rule.rule_id,
                redacted_fields=redacted,
            )

        return PolicyDecision(
            effect=PolicyEffect.DENY if policy.deny_by_default else PolicyEffect.ALLOW,
            reason="No matching policy rule (deny by default)" if policy.deny_by_default else "Default allow",
            matched_rule_id="system-default",
        )
