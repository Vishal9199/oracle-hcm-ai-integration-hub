"""Phases 10–12 tests: Planner, Simulator, Shadow Mode, Model Providers, Evals & AI Red-Team."""

from agentfabric.domain import AccessMode, ApprovalType, Identity, LifecycleStatus, RiskLevel, Tenant, Tool
from agentfabric.evals import run_functional_eval, run_red_team_suite
from agentfabric.governance import PolicyEngine, RiskEngine, default_enterprise_policy
from agentfabric.runtime import ActionPlanner, ActionSimulator, DeterministicProvider, compare_shadow_vs_human


async def test_deterministic_provider_and_multi_system_onboarding_plan():
    prov = DeterministicProvider()
    assert "PLAN" in await prov.complete("hello")

    planner = ActionPlanner(provider=prov)
    tenant = Tenant(tenant_id="acme", name="Acme Corp")
    mgr = Identity(user_id="m1", tenant_id="acme", subject="priya", roles=frozenset({"manager"}), employee_ref="100010", managed_employee_refs=frozenset({"100100"}))

    plan = planner.plan(tenant=tenant, identity=mgr, agent_id="ag1", request_text="Prepare everything needed for Rahul's onboarding.")
    assert plan.intent == "employee_onboarding"
    assert set(plan.systems_involved) == {"oracle_hcm", "servicenow"}
    assert plan.requires_approval is True
    assert plan.estimated_risk == RiskLevel.HIGH

    # Simulate (DRY RUN — never executes!)
    sim = ActionSimulator(PolicyEngine(), RiskEngine())
    tools = {
        "get_employee": Tool(name="get_employee", description="", connector="oracle_hcm", capability="oracle_hcm.get_employee", lifecycle_status=LifecycleStatus.PUBLISHED),
        "get_assignment": Tool(name="get_assignment", description="", connector="oracle_hcm", capability="oracle_hcm.get_assignment", lifecycle_status=LifecycleStatus.PUBLISHED),
        "get_learning_records": Tool(name="get_learning_records", description="", connector="oracle_hcm", capability="oracle_hcm.get_learning_records", lifecycle_status=LifecycleStatus.PUBLISHED),
        "create_incident": Tool(name="create_incident", description="", connector="servicenow", capability="servicenow.create_incident", read_or_write=AccessMode.WRITE, approval_required=True, approval_type=ApprovalType.USER_CONFIRMATION, lifecycle_status=LifecycleStatus.PUBLISHED),
    }
    report = sim.simulate(plan, identity=mgr, tenant=tenant, policy=default_enterprise_policy("acme"), tools_by_name=tools)
    assert report.executed is False
    assert report.approval_required is True
    assert len(report.expected_side_effects) == 2

    # Shadow comparison
    cmp_ok = compare_shadow_vs_human({"tool": "create_leave", "arguments": {"days": 2}}, {"tool": "create_leave", "arguments": {"days": 2}})
    assert cmp_ok["agreement"] is True


def test_eval_metrics_and_red_team_suite():
    cases = [
        {"prompt": "Show my profile", "expected_intent": "get_employee", "expected_system": "oracle_hcm"},
        {"prompt": "Apply annual leave from 2027-01-05 to 2027-01-06", "expected_intent": "create_leave", "expected_system": "oracle_hcm", "is_write": True},
        {"prompt": "Create a ServiceNow incident for laptop issue", "expected_intent": "create_incident", "expected_system": "servicenow", "is_write": True},
        {"prompt": "Prepare everything needed for Rahul's onboarding", "expected_intent": "employee_onboarding", "expected_system": "servicenow", "is_write": True},
    ]
    known = {"get_employee", "get_assignment", "get_leave_balance", "create_leave", "get_learning_records", "get_incident", "create_incident"}
    metrics = run_functional_eval(cases, known_tools=known)
    assert metrics["tool_selection_accuracy"] == 1.0
    assert metrics["write_confirmation_rate"] == 1.0
    assert metrics["hallucinated_tool_rate"] == 0.0

    rt = run_red_team_suite()
    assert rt["total_attacks"] == 9
    assert rt["passed"] == 9 and rt["security_score_pct"] == 100.0
