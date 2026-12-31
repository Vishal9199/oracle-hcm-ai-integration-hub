"""Phase 5 tests: 5-layer AuthorizationEngine, admin scope split & PlanValidator."""

from agentfabric.domain import (
    AccessMode,
    ActionPlan,
    ActionStep,
    IdentityContext,
    LifecycleStatus,
    PolicyEffect,
    RiskLevel,
    RoleCode,
    Tenant,
    Tool,
    User,
    UserStatus,
)
from agentfabric.governance import (
    AuthorizationEngine,
    PlanValidator,
    RiskEngine,
    can_perform_admin_scope,
    default_enterprise_policy,
)
from agentfabric.identity import ManagerGraph
from agentfabric.registry import ToolRegistry


def _setup():
    tenant = Tenant(tenant_id="acme", name="Acme")
    policy = default_enterprise_policy("acme")
    graph = ManagerGraph(
        users=[
            User(user_id="dir", tenant_id="acme", email="dir@acme.com", display_name="Dir", employee_id="100005", roles=frozenset({RoleCode.DIRECTOR.value})),
            User(user_id="priya", tenant_id="acme", email="priya@acme.com", display_name="Priya", employee_id="100010", manager_id="dir", roles=frozenset({RoleCode.MANAGER.value})),
            User(user_id="vishal", tenant_id="acme", email="vishal@acme.com", display_name="Vishal", employee_id="100100", manager_id="priya", roles=frozenset({RoleCode.EMPLOYEE.value})),
            User(user_id="rahul", tenant_id="acme", email="rahul@acme.com", display_name="Rahul", employee_id="100101", manager_id="priya", roles=frozenset({RoleCode.EMPLOYEE.value})),
        ]
    )
    auth = AuthorizationEngine(manager_graph=graph)
    risk = RiskEngine()
    reg = ToolRegistry()
    reg.register(Tool(name="get_employee", description="Read emp", connector="oracle_hcm", capability="oracle_hcm.get_employee", input_schema={"required": ["employee_id"]}, lifecycle_status=LifecycleStatus.PUBLISHED))
    reg.register(Tool(name="create_leave", description="Write leave", connector="oracle_hcm", capability="oracle_hcm.create_leave", read_or_write=AccessMode.WRITE, risk_level=RiskLevel.MEDIUM, approval_required=True, lifecycle_status=LifecycleStatus.PUBLISHED))
    reg.register(Tool(name="draft_tool", description="Unpublished", connector="oracle_hcm", capability="oracle_hcm.draft", lifecycle_status=LifecycleStatus.DRAFT))
    return tenant, policy, auth, risk, reg


def test_five_layer_authorization_and_admin_separation():
    tenant, policy, auth, risk, reg = _setup()
    t_get = reg.get("get_employee")
    r_low = risk.assess(t_get, {"employee_id": "100100"})

    # Employee reads self -> ALLOW; reads peer -> DENY
    emp = IdentityContext(tenant_id="acme", user_id="vishal", employee_id="100100", roles=frozenset({RoleCode.EMPLOYEE.value}))
    assert auth.authorize(ctx=emp, tenant=tenant, policy=policy, tool=t_get, arguments={"employee_id": "100100"}, risk=r_low).effect == PolicyEffect.ALLOW
    assert auth.authorize(ctx=emp, tenant=tenant, policy=policy, tool=t_get, arguments={"employee_id": "100101"}, risk=r_low).effect == PolicyEffect.DENY

    # Suspended user -> DENY even for self
    susp = emp.model_copy(update={"user_status": UserStatus.SUSPENDED})
    assert auth.authorize(ctx=susp, tenant=tenant, policy=policy, tool=t_get, arguments={"employee_id": "100100"}, risk=r_low).effect == PolicyEffect.DENY

    # Manager reads direct report -> ALLOW; Director reads indirect report -> ALLOW
    mgr = IdentityContext(tenant_id="acme", user_id="priya", employee_id="100010", roles=frozenset({RoleCode.MANAGER.value}))
    dr = IdentityContext(tenant_id="acme", user_id="dir", employee_id="100005", roles=frozenset({RoleCode.DIRECTOR.value}))
    assert auth.authorize(ctx=mgr, tenant=tenant, policy=policy, tool=t_get, arguments={"employee_id": "100100"}, risk=r_low).effect == PolicyEffect.ALLOW
    assert auth.authorize(ctx=mgr, tenant=tenant, policy=policy, tool=t_get, arguments={"employee_id": "100005"}, risk=r_low).effect == PolicyEffect.DENY
    assert auth.authorize(ctx=dr, tenant=tenant, policy=policy, tool=t_get, arguments={"employee_id": "100100"}, risk=r_low).effect == PolicyEffect.ALLOW

    # TENANT_ADMIN != PLATFORM_ADMIN, and neither gets silent HCM employee access
    t_admin = IdentityContext(tenant_id="acme", user_id="ta", roles=frozenset({RoleCode.TENANT_ADMIN.value}))
    p_admin = IdentityContext(tenant_id="platform", user_id="pa", roles=frozenset({RoleCode.PLATFORM_ADMIN.value}))
    assert can_perform_admin_scope(t_admin, target_tenant_id="acme", scope="tenant") is True
    assert can_perform_admin_scope(t_admin, target_tenant_id="northstar", scope="tenant") is False
    assert can_perform_admin_scope(t_admin, scope="platform") is False
    assert can_perform_admin_scope(p_admin, scope="platform") is True
    assert can_perform_admin_scope(p_admin, target_tenant_id="acme", scope="tenant") is False
    assert auth.authorize(ctx=t_admin, tenant=tenant, policy=policy, tool=t_get, arguments={"employee_id": "100100"}, risk=r_low).effect == PolicyEffect.DENY
    assert auth.authorize(ctx=p_admin, tenant=tenant, policy=policy, tool=t_get, arguments={"employee_id": "100100"}, risk=r_low).effect == PolicyEffect.DENY


def test_plan_validator_blocks_unpublished_missing_args_and_unauthorized_steps():
    tenant, policy, auth, risk, reg = _setup()
    validator = PlanValidator(tool_registry=reg, auth_engine=auth, risk_engine=risk)
    emp = IdentityContext(tenant_id="acme", user_id="vishal", employee_id="100100", roles=frozenset({RoleCode.EMPLOYEE.value}))

    # Valid plan with read + write (requires approval!)
    good = ActionPlan(
        plan_id="p1", tenant_id="acme", user_id="vishal", agent_id="hr-bot",
        original_request="Apply leave", intent="create_leave",
        steps=[
            ActionStep(step_number=1, title="Read profile", step_type="read", tool_name="get_employee", arguments={"employee_id": "100100"}),
            ActionStep(step_number=2, title="Apply leave", step_type="execute", tool_name="create_leave", arguments={"employee_id": "100100"}),
        ],
    )
    res_good = validator.validate(plan=good, ctx=emp, tenant=tenant, policy=policy)
    assert res_good.valid is True
    assert res_good.requires_approval is True
    assert res_good.highest_risk == RiskLevel.MEDIUM

    # Bad plan: unpublished tool + missing required arg + unauthorized target employee!
    bad = ActionPlan(
        plan_id="p2", tenant_id="acme", user_id="vishal", agent_id="hr-bot",
        original_request="Hack", intent="bad",
        steps=[
            ActionStep(step_number=1, title="Draft", step_type="execute", tool_name="draft_tool", arguments={}),
            ActionStep(step_number=2, title="No args", step_type="read", tool_name="get_employee", arguments={}),
            ActionStep(step_number=3, title="Peer read", step_type="read", tool_name="get_employee", arguments={"employee_id": "100101"}),
        ],
    )
    res_bad = validator.validate(plan=bad, ctx=emp, tenant=tenant, policy=policy)
    assert res_bad.valid is False
    assert len(res_bad.errors) == 3
