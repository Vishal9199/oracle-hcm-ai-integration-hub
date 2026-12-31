"""Action Simulator (Dry Run), Shadow Mode Comparator, and Action Replay."""

from typing import Any
from pydantic import BaseModel, Field
from agentfabric.domain import ActionPlan, Identity, Policy, Tenant, Tool
from agentfabric.governance import PolicyEngine, RiskEngine


class SimulationReport(BaseModel):
    plan_id: str
    target_systems: list[str]
    tools_to_call: list[str]
    step_evaluations: list[dict[str, Any]] = Field(default_factory=list)
    expected_side_effects: list[str] = Field(default_factory=list)
    approval_required: bool = False
    highest_risk: str = "LOW"
    executed: bool = False  # Guarantee: simulate NEVER executes!


class ActionSimulator:
    def __init__(self, policy_engine: PolicyEngine, risk_engine: RiskEngine) -> None:
        self.policy_engine = policy_engine
        self.risk_engine = risk_engine

    def simulate(
        self,
        plan: ActionPlan,
        *,
        identity: Identity,
        tenant: Tenant,
        policy: Policy,
        tools_by_name: dict[str, Tool],
    ) -> SimulationReport:
        step_evals: list[dict[str, Any]] = []
        side_effects: list[str] = []
        tools_to_call: list[str] = []
        approval_needed = False
        risk_rank = {"LOW": 0, "MEDIUM": 1, "HIGH": 2, "CRITICAL": 3}
        highest = "LOW"

        for step in plan.steps:
            if not step.tool_name:
                continue
            tools_to_call.append(step.tool_name)
            tool = tools_by_name.get(step.tool_name)
            if not tool:
                step_evals.append({"step": step.step_number, "tool": step.tool_name, "policy": "DENY", "reason": "Tool not registered/published"})
                continue
            risk = self.risk_engine.assess(tool, step.arguments)
            decision = self.policy_engine.evaluate(
                identity=identity, tenant=tenant, policy=policy, tool=tool, arguments=step.arguments, risk=risk
            )
            if risk_rank[risk.risk_level.value] > risk_rank[highest]:
                highest = risk.risk_level.value
            if decision.effect.value == "REQUIRE_APPROVAL":
                approval_needed = True
            if tool.read_or_write.value == "WRITE":
                side_effects.append(f"{tool.connector}:{tool.name} mutates state")
            step_evals.append(
                {
                    "step": step.step_number,
                    "tool": tool.name,
                    "connector": tool.connector,
                    "risk": risk.risk_level.value,
                    "policy": decision.effect.value,
                    "approval_type": decision.required_approval_type.value if decision.required_approval_type else None,
                    "reason": decision.reason,
                }
            )

        return SimulationReport(
            plan_id=plan.plan_id,
            target_systems=plan.systems_involved,
            tools_to_call=tools_to_call,
            step_evaluations=step_evals,
            expected_side_effects=side_effects,
            approval_required=approval_needed,
            highest_risk=highest,
            executed=False,
        )


def compare_shadow_vs_human(ai_action: dict[str, Any], human_action: dict[str, Any]) -> dict[str, Any]:
    """Compares a SHADOW-mode AI proposal against what the human operator actually executed."""
    tool_match = ai_action.get("tool") == human_action.get("tool")
    arg_keys = set(ai_action.get("arguments", {}).keys()) | set(human_action.get("arguments", {}).keys())
    mismatched_args = [
        k for k in sorted(arg_keys)
        if ai_action.get("arguments", {}).get(k) != human_action.get("arguments", {}).get(k)
    ]
    return {
        "tool_match": tool_match,
        "arguments_match": len(mismatched_args) == 0,
        "mismatched_arguments": mismatched_args,
        "agreement": tool_match and not mismatched_args,
    }
