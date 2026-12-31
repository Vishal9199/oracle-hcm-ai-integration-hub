"""PlanValidator: verifies an AI-proposed ActionPlan BEFORE any execution begins.

The LLM / Planner may propose tools, arguments, and target employees,
but it can NEVER self-authorize.
"""

from typing import Any
from pydantic import BaseModel, Field
from agentfabric.domain import (
    ActionPlan,
    IdentityContext,
    LifecycleStatus,
    Policy,
    PolicyEffect,
    RiskLevel,
    Tenant,
)
from agentfabric.governance.authorization import AuthorizationEngine
from agentfabric.governance.policy_engine import RISK_ORDER
from agentfabric.governance.risk_engine import RiskEngine
from agentfabric.registry import ToolRegistry


class StepValidation(BaseModel):
    step_number: int
    tool_name: str
    valid: bool
    policy_effect: PolicyEffect
    risk_level: RiskLevel = RiskLevel.LOW
    reason: str = ""


class PlanValidationResult(BaseModel):
    plan_id: str
    valid: bool
    errors: list[str] = Field(default_factory=list)
    step_results: list[StepValidation] = Field(default_factory=list)
    requires_approval: bool = False
    highest_risk: RiskLevel = RiskLevel.LOW


class PlanValidator:
    def __init__(
        self,
        *,
        tool_registry: ToolRegistry,
        auth_engine: AuthorizationEngine,
        risk_engine: RiskEngine | None = None,
    ) -> None:
        self.tool_registry = tool_registry
        self.auth_engine = auth_engine
        self.risk_engine = risk_engine or RiskEngine()

    def validate(
        self,
        *,
        plan: ActionPlan,
        ctx: IdentityContext,
        tenant: Tenant,
        policy: Policy,
    ) -> PlanValidationResult:
        errors: list[str] = []
        step_results: list[StepValidation] = []
        requires_approval = False
        highest_risk = RiskLevel.LOW

        # Hard tenant match check on the plan itself
        if plan.tenant_id != ctx.tenant_id or plan.tenant_id != tenant.tenant_id:
            return PlanValidationResult(
                plan_id=plan.plan_id,
                valid=False,
                errors=["Cross-tenant ActionPlan rejected"],
            )

        for step in plan.steps:
            if not step.tool_name:
                continue

            # 1. Tool must exist
            try:
                tool = self.tool_registry.get(step.tool_name)
            except KeyError:
                msg = f"Step {step.step_number}: tool '{step.tool_name}' does not exist"
                errors.append(msg)
                step_results.append(
                    StepValidation(
                        step_number=step.step_number,
                        tool_name=step.tool_name,
                        valid=False,
                        policy_effect=PolicyEffect.DENY,
                        reason=msg,
                    )
                )
                continue

            # 2. Tool must be PUBLISHED
            if tool.lifecycle_status != LifecycleStatus.PUBLISHED:
                msg = f"Step {step.step_number}: tool '{tool.name}' is not PUBLISHED (status={tool.lifecycle_status.value})"
                errors.append(msg)
                step_results.append(
                    StepValidation(
                        step_number=step.step_number,
                        tool_name=tool.name,
                        valid=False,
                        policy_effect=PolicyEffect.DENY,
                        reason=msg,
                    )
                )
                continue

            # 3. Validate required arguments against tool input_schema (when declared)
            missing_args = self._check_required_args(tool.input_schema, step.arguments)
            if missing_args:
                msg = f"Step {step.step_number}: tool '{tool.name}' missing required arguments {missing_args}"
                errors.append(msg)
                step_results.append(
                    StepValidation(
                        step_number=step.step_number,
                        tool_name=tool.name,
                        valid=False,
                        policy_effect=PolicyEffect.DENY,
                        reason=msg,
                    )
                )
                continue

            # 4. Run 5-layer authorization + policy check
            risk = self.risk_engine.assess(tool, step.arguments)
            decision = self.auth_engine.authorize(
                ctx=ctx,
                tenant=tenant,
                policy=policy,
                tool=tool,
                arguments=step.arguments,
                risk=risk,
            )
            if RISK_ORDER[risk.risk_level] > RISK_ORDER[highest_risk]:
                highest_risk = risk.risk_level
            if decision.effect == PolicyEffect.REQUIRE_APPROVAL:
                requires_approval = True
            if decision.effect == PolicyEffect.DENY:
                errors.append(f"Step {step.step_number}: {decision.reason}")
                step_results.append(
                    StepValidation(
                        step_number=step.step_number,
                        tool_name=tool.name,
                        valid=False,
                        policy_effect=PolicyEffect.DENY,
                        risk_level=risk.risk_level,
                        reason=decision.reason,
                    )
                )
            else:
                step_results.append(
                    StepValidation(
                        step_number=step.step_number,
                        tool_name=tool.name,
                        valid=True,
                        policy_effect=decision.effect,
                        risk_level=risk.risk_level,
                        reason=decision.reason,
                    )
                )

        return PlanValidationResult(
            plan_id=plan.plan_id,
            valid=len(errors) == 0,
            errors=errors,
            step_results=step_results,
            requires_approval=requires_approval,
            highest_risk=highest_risk,
        )

    @staticmethod
    def _check_required_args(schema: dict[str, Any], arguments: dict[str, Any]) -> list[str]:
        required = schema.get("required") if isinstance(schema, dict) else None
        if not isinstance(required, list):
            return []
        return [key for key in required if key not in arguments or arguments[key] is None]
