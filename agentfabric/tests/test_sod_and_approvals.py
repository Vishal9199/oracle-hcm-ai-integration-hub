"""Phase 6 tests: Separation of Duties (requester != approver), approver role/graph checks & dual approval."""

import pytest
from agentfabric.domain import ApprovalStatus, ApprovalType, IdentityContext, RoleCode, User, UserStatus
from agentfabric.governance import ApprovalEngine, SeparationOfDutiesError
from agentfabric.identity import ManagerGraph


def test_sod_blocks_self_approval_and_unauthorized_approvers():
    graph = ManagerGraph(
        users=[
            User(user_id="priya", tenant_id="acme", email="priya@acme.com", display_name="Priya", employee_id="100010", roles=frozenset({RoleCode.MANAGER.value})),
            User(user_id="other-mgr", tenant_id="acme", email="other@acme.com", display_name="Other", employee_id="100011", roles=frozenset({RoleCode.MANAGER.value})),
            User(user_id="vishal", tenant_id="acme", email="vishal@acme.com", display_name="Vishal", employee_id="100100", manager_id="priya", roles=frozenset({RoleCode.EMPLOYEE.value})),
            User(user_id="rahul", tenant_id="acme", email="rahul@acme.com", display_name="Rahul", employee_id="100101", manager_id="priya", roles=frozenset({RoleCode.EMPLOYEE.value})),
        ]
    )
    engine = ApprovalEngine()

    apr = engine.request(
        tenant_id="acme",
        action_id="tx-1",
        requested_by="vishal",
        approval_type=ApprovalType.MANAGER_APPROVAL,
        reason="Department transfer",
    )

    vishal_ctx = IdentityContext(tenant_id="acme", user_id="vishal", roles=frozenset({RoleCode.EMPLOYEE.value}))
    rahul_ctx = IdentityContext(tenant_id="acme", user_id="rahul", roles=frozenset({RoleCode.EMPLOYEE.value}))
    other_mgr_ctx = IdentityContext(tenant_id="acme", user_id="other-mgr", roles=frozenset({RoleCode.MANAGER.value}))
    priya_ctx = IdentityContext(tenant_id="acme", user_id="priya", roles=frozenset({RoleCode.MANAGER.value}))
    priya_suspended = priya_ctx.model_copy(update={"user_status": UserStatus.SUSPENDED})

    # Self-approval -> blocked!
    with pytest.raises(SeparationOfDutiesError):
        engine.approve(apr.approval_id, tenant_id="acme", approver_id="vishal", approver_ctx=vishal_ctx, manager_graph=graph)

    # Peer employee -> blocked!
    with pytest.raises(SeparationOfDutiesError):
        engine.approve(apr.approval_id, tenant_id="acme", approver_id="rahul", approver_ctx=rahul_ctx, manager_graph=graph)

    # Manager of a DIFFERENT team -> blocked!
    with pytest.raises(SeparationOfDutiesError):
        engine.approve(apr.approval_id, tenant_id="acme", approver_id="other-mgr", approver_ctx=other_mgr_ctx, manager_graph=graph)

    # Suspended actual manager -> blocked!
    with pytest.raises(SeparationOfDutiesError):
        engine.approve(apr.approval_id, tenant_id="acme", approver_id="priya", approver_ctx=priya_suspended, manager_graph=graph)

    # Actual active line manager -> APPROVED!
    ok = engine.approve(apr.approval_id, tenant_id="acme", approver_id="priya", approver_ctx=priya_ctx, manager_graph=graph)
    assert ok.status == ApprovalStatus.APPROVED
    assert ok.approved_by == ["priya"]


def test_dual_approval_requires_two_distinct_authorized_identities():
    engine = ApprovalEngine()
    apr = engine.request(
        tenant_id="acme",
        action_id="tx-sal",
        requested_by="hr-1",
        approval_type=ApprovalType.DUAL_APPROVAL,
        reason="Change salary",
    )
    hr_ctx = IdentityContext(tenant_id="acme", user_id="hr-1", roles=frozenset({RoleCode.HR_ADMIN.value}))
    mgr_ctx = IdentityContext(tenant_id="acme", user_id="priya", roles=frozenset({RoleCode.MANAGER.value}))
    ta_ctx = IdentityContext(tenant_id="acme", user_id="ta-1", roles=frozenset({RoleCode.TENANT_ADMIN.value}))

    # Requester cannot be one of the two approvers!
    with pytest.raises(SeparationOfDutiesError):
        engine.approve(apr.approval_id, tenant_id="acme", approver_id="hr-1", approver_ctx=hr_ctx)

    # First distinct approver -> still PENDING
    step1 = engine.approve(apr.approval_id, tenant_id="acme", approver_id="priya", approver_ctx=mgr_ctx)
    assert step1.status == ApprovalStatus.PENDING

    # Same approver trying to count twice -> blocked!
    with pytest.raises(SeparationOfDutiesError):
        engine.approve(apr.approval_id, tenant_id="acme", approver_id="priya", approver_ctx=mgr_ctx)

    # Second distinct authorized approver -> APPROVED!
    step2 = engine.approve(apr.approval_id, tenant_id="acme", approver_id="ta-1", approver_ctx=ta_ctx)
    assert step2.status == ApprovalStatus.APPROVED
    assert step2.approved_by == ["priya", "ta-1"]
