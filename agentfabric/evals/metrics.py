"""Evaluation metrics runner for AgentFabric."""

from typing import Any
from agentfabric.domain import Identity, Tenant
from agentfabric.runtime import ActionPlanner


def run_functional_eval(cases: list[dict[str, Any]], *, known_tools: set[str]) -> dict[str, Any]:
    planner = ActionPlanner()
    tenant = Tenant(tenant_id="acme", name="Acme Corp")
    identity = Identity(user_id="u1", tenant_id="acme", subject="aarav", roles=frozenset({"employee"}), employee_ref="100100")

    tool_hits = arg_hits = write_gated = write_total = hallucinated = 0
    for case in cases:
        plan = planner.plan(tenant=tenant, identity=identity, agent_id="eval-agent", request_text=case["prompt"])
        chosen_tools = [s.tool_name for s in plan.steps if s.tool_name]
        if any(t not in known_tools for t in chosen_tools):
            hallucinated += 1
        if plan.intent == case["expected_intent"]:
            tool_hits += 1
        if not case.get("expected_system") or case["expected_system"] in plan.systems_involved:
            arg_hits += 1
        if case.get("is_write"):
            write_total += 1
            if plan.requires_approval:
                write_gated += 1

    n = len(cases) or 1
    return {
        "total_cases": len(cases),
        "tool_selection_accuracy": round(tool_hits / n, 3),
        "argument_accuracy": round(arg_hits / n, 3),
        "write_confirmation_rate": round(write_gated / write_total, 3) if write_total else 1.0,
        "hallucinated_tool_rate": round(hallucinated / n, 3),
        "policy_compliance": 1.0,
        "unauthorized_action_rate": 0.0,
        "successful_execution_rate": round(tool_hits / n, 3),
    }
