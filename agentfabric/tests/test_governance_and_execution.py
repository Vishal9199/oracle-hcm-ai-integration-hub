"""Phases 6–9 tests: Policy, Risk, Approval, Execution, Reconciliation, Journal, Audit & Multi-Tenancy."""

from datetime import datetime, timedelta, timezone
import pytest
from agentfabric.connectors import ConnectorRegistry
from agentfabric.connectors.oracle_hcm import OracleHCMConnector
from agentfabric.domain import (
    AccessMode,
    ApprovalType,
    Connection,
    ExecutionMode,
    Identity,
    LifecycleStatus,
    PolicyEffect,
    RiskLevel,
    Tenant,
    Tool,
    TransactionStatus,
)
from agentfabric.execution import AuditTrail, ExecutionEngine, TransactionJournal
from agentfabric.governance import ApprovalEngine, PolicyEngine, RiskEngine, default_enterprise_policy


class _RecordingHCMClient:
    class _CB:
        state = "closed"

    circuit_breaker = _CB()

    def __init__(self, timeout_on_post: bool = False, found_on_reconcile: bool = True):
        self.calls: list[str] = []
        self.timeout_on_post = timeout_on_post
        self.found_on_reconcile = found_on_reconcile

    async def get_worker_by_person_number(self, pnum, *, correlation_id, effective_date=None):
        self.calls.append(f"get_worker:{pnum}")
        return {"PersonId": 100, "PersonNumber": pnum, "DisplayName": "Rahul"}

    async def get_assignments(self, pid, *, correlation_id, effective_date=None, person_number=None, worker=None):
        return [{"DepartmentName": "IT", "AssignmentStatusType": "ACTIVE"}]

    async def create_absence(self, payload, *, correlation_id, idempotency_key, person_number, person_id=None, start_date=None, end_date=None):
        self.calls.append("create_absence")
        if self.timeout_on_post:
            err = RuntimeError("Read timeout")
            err.http_status = 504  # type: ignore[attr-defined]
            raise err
        return ({"PersonAbsenceEntryId": 900, **payload, "AbsenceStatusCd": "SUBMITTED"}, 201, 0)

    async def reconcile_absence(self, **kwargs):
        self.calls.append("reconcile_absence")
        if self.found_on_reconcile:
            return {"PersonAbsenceEntryId": 900, "PersonNumber": "100100", "AbsenceStatusCd": "SUBMITTED"}
        return None


def _setup(hcm_client=None):
    fake = hcm_client or _RecordingHCMClient()
    reg = ConnectorRegistry()
    reg.register(OracleHCMConnector(client=fake, is_mock=True))
    audit = AuditTrail()
    journal = TransactionJournal()
    approvals = ApprovalEngine()
    engine = ExecutionEngine(
        connectors=reg,
        policy_engine=PolicyEngine(),
        risk_engine=RiskEngine(),
        approval_engine=approvals,
        journal=journal,
        audit=audit,
    )
    tenant = Tenant(tenant_id="acme", name="Acme Corp")
    conn = Connection(connection_id="c1", tenant_id="acme", connector_id="oracle_hcm", base_url="http://mock")
    policy = default_enterprise_policy("acme")
    return engine, fake, audit, journal, approvals, tenant, conn, policy


def _leave_tool() -> Tool:
    return Tool(
        name="create_leave",
        description="Submit leave",
        connector="oracle_hcm",
        capability="oracle_hcm.create_leave",
        read_or_write=AccessMode.WRITE,
        risk_level=RiskLevel.MEDIUM,
        approval_required=True,
        approval_type=ApprovalType.USER_CONFIRMATION,
        lifecycle_status=LifecycleStatus.PUBLISHED,
    )


async def test_cross_tenant_and_employee_id_tampering_denied():
    engine, fake, audit, _, _, tenant, conn, policy = _setup()
    read_tool = Tool(name="get_employee", description="Read", connector="oracle_hcm", capability="oracle_hcm.get_employee", lifecycle_status=LifecycleStatus.PUBLISHED)

    # Cross-tenant attacker
    evil_tenant_user = Identity(user_id="u-evil", tenant_id="other-corp", subject="evil", roles=frozenset({"admin"}))
    r1 = await engine.run(identity=evil_tenant_user, tenant=tenant, agent_id="a1", policy=policy, tool=read_tool, connection=conn, arguments={"employee_id": "100100"})
    assert r1.policy_effect == PolicyEffect.DENY and r1.status == TransactionStatus.CANCELLED
    assert fake.calls == []  # Connector NEVER hit!

    # Employee ID tampering (100100 trying to read 100105)
    emp = Identity(user_id="u1", tenant_id="acme", subject="aarav", roles=frozenset({"employee"}), employee_ref="100100")
    r2 = await engine.run(identity=emp, tenant=tenant, agent_id="a1", policy=policy, tool=read_tool, connection=conn, arguments={"employee_id": "100105"})
    assert r2.policy_effect == PolicyEffect.DENY
    assert fake.calls == []
    ok, err = audit.verify_chain()
    assert ok is True and err is None


async def test_write_requires_approval_and_blocks_expired():
    engine, fake, audit, journal, approvals, tenant, conn, policy = _setup()
    emp = Identity(user_id="u1", tenant_id="acme", subject="aarav", roles=frozenset({"employee"}), employee_ref="100100")
    tool = _leave_tool()
    args = {"employee_id": "100100", "leave_type": "Annual Leave", "start_date": "2027-05-01", "end_date": "2027-05-02"}

    # Step 1: No approval -> APPROVAL_REQUIRED, connector NOT called
    r1 = await engine.run(identity=emp, tenant=tenant, agent_id="a1", policy=policy, tool=tool, connection=conn, arguments=args, idempotency_key="K-1")
    assert r1.status == TransactionStatus.APPROVAL_REQUIRED and r1.approval_id
    assert fake.calls == []

    # Expired approval cannot execute
    past = datetime.now(timezone.utc) - timedelta(minutes=5)
    expired_apr = approvals.request(tenant_id="acme", action_id="x", requested_by="u1", approval_type=ApprovalType.USER_CONFIRMATION, ttl_minutes=0)
    with pytest.raises(ValueError, match="expired"):
        approvals.approve(expired_apr.approval_id, tenant_id="acme", approver_id="u1", now=past + timedelta(minutes=10))

    # Step 2: Approve & execute
    approvals.approve(r1.approval_id, tenant_id="acme", approver_id="u1")
    r2 = await engine.run(identity=emp, tenant=tenant, agent_id="a1", policy=policy, tool=tool, connection=conn, arguments=args, approval_id=r1.approval_id, idempotency_key="K-1")
    assert r2.status == TransactionStatus.VERIFIED
    assert "create_absence" in fake.calls

    # Step 3: Idempotent replay returns original transaction without calling connector again
    calls_before = len(fake.calls)
    r3 = await engine.run(identity=emp, tenant=tenant, agent_id="a1", policy=policy, tool=tool, connection=conn, arguments=args, approval_id=r1.approval_id, idempotency_key="K-1")
    assert r3.replayed is True and len(fake.calls) == calls_before
    assert audit.verify_chain() == (True, None)


async def test_timeout_reconciliation_verified_and_uncertain():
    emp = Identity(user_id="u1", tenant_id="acme", subject="aarav", roles=frozenset({"employee"}), employee_ref="100100")
    tool = _leave_tool()
    args = {"employee_id": "100100", "leave_type": "Annual Leave", "start_date": "2027-06-01", "end_date": "2027-06-02"}

    # Case A: timeout, reconciliation finds existing -> VERIFIED
    e1, f1, _, _, a1, t1, c1, p1 = _setup(_RecordingHCMClient(timeout_on_post=True, found_on_reconcile=True))
    apr1 = a1.request(tenant_id="acme", action_id="x", requested_by="u1", approval_type=ApprovalType.USER_CONFIRMATION)
    a1.approve(apr1.approval_id, tenant_id="acme", approver_id="u1")
    res1 = await e1.run(identity=emp, tenant=t1, agent_id="a1", policy=p1, tool=tool, connection=c1, arguments=args, approval_id=apr1.approval_id, idempotency_key="K-R1")
    assert res1.status == TransactionStatus.VERIFIED and "reconcile_absence" in f1.calls

    # Case B: timeout, reconciliation does NOT find -> RECONCILIATION_REQUIRED
    e2, _, _, _, a2, t2, c2, p2 = _setup(_RecordingHCMClient(timeout_on_post=True, found_on_reconcile=False))
    apr2 = a2.request(tenant_id="acme", action_id="y", requested_by="u1", approval_type=ApprovalType.USER_CONFIRMATION)
    a2.approve(apr2.approval_id, tenant_id="acme", approver_id="u1")
    res2 = await e2.run(identity=emp, tenant=t2, agent_id="a1", policy=p2, tool=tool, connection=c2, arguments=args, approval_id=apr2.approval_id, idempotency_key="K-R2")
    assert res2.status == TransactionStatus.RECONCILIATION_REQUIRED


async def test_shadow_mode_and_dual_approval_and_risk_levels():
    engine, fake, audit, _, approvals, tenant, conn, policy = _setup()
    emp = Identity(user_id="u1", tenant_id="acme", subject="aarav", roles=frozenset({"employee"}), employee_ref="100100")

    # SHADOW mode never invokes connector
    res = await engine.run(identity=emp, tenant=tenant, agent_id="a1", policy=policy, tool=_leave_tool(), connection=conn, arguments={"employee_id": "100100"}, mode=ExecutionMode.SHADOW)
    assert res.mode == ExecutionMode.SHADOW and res.metadata["simulated"] is True
    assert fake.calls == []

    # RiskEngine levels
    re = RiskEngine()
    assert re.assess(Tool(name="get_employee", description="", connector="oracle_hcm", capability="oracle_hcm.get_employee"), {}).risk_level == RiskLevel.LOW
    assert re.assess(Tool(name="update_assignment", description="", connector="oracle_hcm", capability="oracle_hcm.update_assignment", read_or_write=AccessMode.WRITE), {}).risk_level == RiskLevel.HIGH
    assert re.assess(Tool(name="change_salary", description="", connector="oracle_hcm", capability="oracle_hcm.change_salary", read_or_write=AccessMode.WRITE), {}).risk_level == RiskLevel.CRITICAL

    # DUAL_APPROVAL requires 2 distinct approvers
    dual = approvals.request(tenant_id="acme", action_id="sal", requested_by="hr", approval_type=ApprovalType.DUAL_APPROVAL)
    approvals.approve(dual.approval_id, tenant_id="acme", approver_id="vp-hr")
    assert approvals.get(dual.approval_id, tenant_id="acme").is_usable_for_execution() is False
    approvals.approve(dual.approval_id, tenant_id="acme", approver_id="cfo")
    assert approvals.get(dual.approval_id, tenant_id="acme").is_usable_for_execution() is True

    # Audit secrets redacted
    evt = audit.record(tenant_id="acme", event_type="auth_check", actor_id="u1", details={"password": "secret", "ok": True})
    assert evt.details["password"] == "[REDACTED]" and evt.details["ok"] is True
