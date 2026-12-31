"""Phase 1 unit tests for AgentFabric core domain models & architectural invariants."""

import ast
from datetime import datetime, timedelta, timezone
from pathlib import Path
from agentfabric.domain import (
    AccessMode,
    ActionPlan,
    ActionStep,
    Agent,
    Approval,
    ApprovalStatus,
    ApprovalType,
    AuditEvent,
    Capability,
    Environment,
    LifecycleStatus,
    RiskLevel,
    Tenant,
    Tool,
    Transaction,
    TransactionStatus,
    VerificationStatus,
    compute_input_hash,
)

DOMAIN_DIR = Path(__file__).resolve().parents[1] / "domain"
FORBIDDEN_IMPORTS = {"fastapi", "httpx", "mcp", "oracle", "servicenow", "salesforce", "sqlite3"}


def test_domain_has_zero_framework_or_vendor_imports():
    for py_file in DOMAIN_DIR.glob("*.py"):
        tree = ast.parse(py_file.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    root = alias.name.split(".")[0].lower()
                    assert root not in FORBIDDEN_IMPORTS, f"{py_file.name} imports {alias.name}"
            elif isinstance(node, ast.ImportFrom) and node.module:
                root = node.module.split(".")[0].lower()
                assert root not in FORBIDDEN_IMPORTS, f"{py_file.name} imports from {node.module}"


def test_approval_rejects_expired_or_incomplete_approvals():
    now = datetime.now(timezone.utc)
    future = now + timedelta(minutes=15)
    past = now - timedelta(minutes=1)

    valid = Approval(
        approval_id="a1",
        tenant_id="acme",
        action_id="act-1",
        approval_type=ApprovalType.USER_CONFIRMATION,
        status=ApprovalStatus.APPROVED,
        requested_by="u1",
        approved_by=["u1"],
        expires_at=future,
    )
    assert valid.is_usable_for_execution(now) is True

    expired = valid.model_copy(update={"expires_at": past})
    assert expired.is_usable_for_execution(now) is False

    dual_incomplete = valid.model_copy(
        update={"approval_type": ApprovalType.DUAL_APPROVAL, "approvers_required": 2}
    )
    assert dual_incomplete.is_usable_for_execution(now) is False

    denied = valid.model_copy(update={"status": ApprovalStatus.DENIED})
    assert denied.is_usable_for_execution(now) is False


def test_audit_event_hash_chain_tamper_detection():
    e1 = AuditEvent(
        event_id="evt-1",
        tenant_id="acme",
        event_type="policy_evaluated",
        actor_id="u1",
        details={"effect": "ALLOW"},
    ).seal()
    assert e1.verify_integrity() is True

    e2 = AuditEvent(
        event_id="evt-2",
        tenant_id="acme",
        event_type="execution_completed",
        actor_id="u1",
        prev_hash=e1.event_hash,
        details={"status": "VERIFIED"},
    ).seal()
    assert e2.verify_integrity() is True
    assert e2.prev_hash == e1.event_hash

    tampered = e2.model_copy(update={"details": {"status": "TAMPERED"}})
    assert tampered.verify_integrity() is False


def test_transaction_and_input_hash_determinism():
    h1 = compute_input_hash({"b": 2, "a": 1})
    h2 = compute_input_hash({"a": 1, "b": 2})
    assert h1 == h2

    tx = Transaction(
        transaction_id="tx-1",
        tenant_id="acme",
        user_id="u1",
        agent_id="ag-1",
        action="create_leave",
        connector="oracle_hcm",
        input_hash=h1,
        policy_result="REQUIRE_APPROVAL",
        risk_level=RiskLevel.MEDIUM,
        execution_status=TransactionStatus.APPROVAL_REQUIRED,
        verification_status=VerificationStatus.NOT_STARTED,
        correlation_id="corr-1",
    )
    assert tx.tenant_id == "acme"
    assert tx.execution_status == TransactionStatus.APPROVAL_REQUIRED


def test_capability_defaults_to_draft_and_plan_model():
    cap = Capability(
        capability_id="oracle_hcm.create_leave",
        connector_id="oracle_hcm",
        name="create_leave",
        description="Submit employee leave request",
        entity="Leave",
        access_mode=AccessMode.WRITE,
    )
    assert cap.lifecycle_status == LifecycleStatus.DRAFT

    tool = Tool(
        name="create_leave",
        description="Submit leave",
        risk_level=RiskLevel.MEDIUM,
        connector="oracle_hcm",
        capability=cap.capability_id,
        read_or_write=AccessMode.WRITE,
        approval_required=True,
        approval_type=ApprovalType.USER_CONFIRMATION,
        idempotency_policy="deterministic_key",
        verification_strategy="query_existing_record",
    )
    assert tool.approval_required is True

    tenant = Tenant(tenant_id="acme", name="Acme Global", environment=Environment.DEV)
    agent = Agent(agent_id="hr-copilot", tenant_id=tenant.tenant_id, name="HR Copilot")
    plan = ActionPlan(
        plan_id="plan-1",
        tenant_id=tenant.tenant_id,
        user_id="u1",
        agent_id=agent.agent_id,
        original_request="Apply leave from 2027-01-05 to 2027-01-06",
        intent="create_leave",
        steps=[ActionStep(step_number=1, title="Resolve employee", step_type="resolve")],
        systems_involved=["oracle_hcm"],
        requires_approval=True,
        estimated_risk=RiskLevel.MEDIUM,
    )
    assert plan.requires_approval is True and len(plan.steps) == 1
