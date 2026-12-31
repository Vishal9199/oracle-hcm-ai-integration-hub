"""AgentFabric Control Plane REST API & FDE Console Host (port 8010).

Production-oriented control plane wired to REAL data & durable persistence:
- Oracle Fusion Cloud HCM via real OracleHCMClient (when HCM_MODE=oracle)
- Local running mock-hcm-api via OracleHCMClient (when HCM_MODE=mock)
- Durable SQLite Transaction Journal & SHA-256 hash-chained Audit Trail (survives restarts)
  (PostgreSQL migration ready in agentfabric/storage/migrations/001_initial_postgres.sql)
- Real Approval actions (approve / deny), dynamic Tenant onboarding, live /settings (zero secrets!),
  live /agent/plan, /agent/simulate, /agent/execute, /traces, /evals/run, /evals/red-team.
"""

import json
import os
import uuid
from pathlib import Path
from typing import Any
from dotenv import load_dotenv
import uvicorn
from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field

ROOT = Path(__file__).resolve().parents[2]
load_dotenv(ROOT / ".env")
CONSOLE_HTML = Path(__file__).resolve().parents[1] / "console" / "index.html"

from agentfabric.connectors import ConnectorRegistry
from agentfabric.connectors.oracle_hcm import OracleHCMConnector
from agentfabric.connectors.orchestration.oic import OICOrchestrationConnector
from agentfabric.connectors.servicenow import ServiceNowConnector
from agentfabric.domain import (
    AccessMode,
    ApprovalType,
    Connection,
    Environment,
    ExecutionMode,
    Identity,
    LifecycleStatus,
    RiskLevel,
    Tenant,
    Tool,
    TransactionStatus,
)
from agentfabric.evals import run_functional_eval, run_red_team_suite
from agentfabric.execution import AuditTrail, ExecutionEngine, TransactionJournal
from agentfabric.governance import (
    ApprovalEngine,
    PolicyEngine,
    RiskEngine,
    default_enterprise_policy,
)
from agentfabric.observability import TraceSpan
from agentfabric.registry import CapabilityRegistry, ToolRegistry, compile_from_openapi
from agentfabric.runtime import ActionPlanner, ActionSimulator
from agentfabric.storage import InMemoryCache, SQLiteControlPlaneStore


def _build_real_oracle_connector() -> tuple[OracleHCMConnector, str]:
    """Connects directly to real Oracle Fusion HCM (or running mock-hcm-api).

    In-memory stub is used ONLY when AGENTFABRIC_USE_STUB=1 (automated CI unit tests).
    """
    if os.environ.get("AGENTFABRIC_USE_STUB") == "1":
        return OracleHCMConnector(client=_TestHCMStub(), is_mock=True), "stub://ci-test"

    hcm_mode = os.environ.get("HCM_MODE", "mock").lower()
    base_url = (
        os.environ.get("ORACLE_HCM_BASE_URL", "")
        if hcm_mode == "oracle"
        else os.environ.get("MOCK_HCM_BASE_URL", "http://127.0.0.1:8001")
    )
    return OracleHCMConnector(client=None, is_mock=(hcm_mode != "oracle")), base_url


class _TestHCMStub:
    """Used strictly for deterministic automated unit tests when AGENTFABRIC_USE_STUB=1."""

    class _CB:
        state = "closed"

    circuit_breaker = _CB()

    async def get_worker_by_person_number(self, pnum: str, *, correlation_id: str, effective_date: str | None = None):
        return {"PersonId": 30000000100100, "PersonNumber": pnum, "DisplayName": "Test Employee", "WorkEmail": f"emp.{pnum}@acme.example"}

    async def get_assignments(self, pid: int, *, correlation_id: str, effective_date: str | None = None, person_number=None, worker=None):
        dept = "Finance" if (effective_date and effective_date < "2027-01-01") else "Engineering"
        return [{"DepartmentName": dept, "JobName": "Engineer", "AssignmentStatusType": "ACTIVE", "LocationName": "Bengaluru", "ManagerName": "Manager", "EffectiveStartDate": "2027-01-01", "EffectiveEndDate": "4712-12-31"}]

    async def get_learning_records(self, pnum: str, *, correlation_id: str):
        return [{"CourseNumber": "SEC-101", "CourseTitle": "Security Onboarding", "CompletionStatus": "NOT_STARTED"}]

    async def create_absence(self, payload, *, correlation_id, idempotency_key, person_number, person_id=None, start_date=None, end_date=None):
        return ({"PersonAbsenceEntryId": 9101, **payload, "AbsenceStatusCd": "SUBMITTED"}, 201, 0)

    async def reconcile_absence(self, **kwargs):
        return {"PersonAbsenceEntryId": 9101, "PersonNumber": "100100", "AbsenceStatusCd": "SUBMITTED"}


class PlanRequest(BaseModel):
    tenant_id: str = "acme"
    user_id: str = "hr.admin"
    role: str = "admin"
    employee_ref: str = "100001"
    request: str = Field(..., examples=["Show profile for employee 5514"])


class ExecuteRequest(BaseModel):
    tenant_id: str = "acme"
    user_id: str = "hr.admin"
    role: str = "admin"
    employee_ref: str = "100001"
    tool_name: str
    arguments: dict[str, Any] = Field(default_factory=dict)
    approval_id: str | None = None
    mode: ExecutionMode | None = None
    idempotency_key: str | None = None


class ApprovalDecisionRequest(BaseModel):
    actor_id: str = "hr.admin"
    reason: str = ""


class CreateTenantRequest(BaseModel):
    tenant_id: str = Field(..., min_length=2, max_length=64)
    name: str = Field(..., min_length=2, max_length=128)
    environment: Environment = Environment.DEV
    execution_mode: ExecutionMode = ExecutionMode.LIVE


class UpdateSettingsRequest(BaseModel):
    tenant_id: str = "acme"
    execution_mode: ExecutionMode | None = None
    environment: Environment | None = None


def _load_customer_profile_safe() -> dict[str, Any]:
    path_str = os.environ.get("CUSTOMER_PROFILE_PATH", "")
    target = Path(path_str) if path_str else (ROOT / "config" / "customer-profile.example.json")
    if target.exists():
        try:
            return json.loads(target.read_text(encoding="utf-8"))
        except Exception:
            return {"error": "Invalid customer profile JSON"}
    return {}


class ControlPlaneState:
    def __init__(self, db_path: Path | None = None) -> None:
        self.db_path = db_path or (ROOT / "agentfabric_control_plane.db")
        self.tenants: dict[str, Tenant] = {
            "acme": Tenant(tenant_id="acme", name="Acme Global Technologies", environment=Environment.DEV),
        }
        self.connectors = ConnectorRegistry()
        oracle_conn, oracle_base_url = _build_real_oracle_connector()
        self.oracle_base_url = oracle_base_url
        self.hcm_mode = (
            "stub"
            if os.environ.get("AGENTFABRIC_USE_STUB") == "1"
            else ("oracle" if not oracle_conn.metadata.is_mock else "mock")
        )
        self.connectors.register(oracle_conn)
        self.connectors.register(OICOrchestrationConnector())
        self.connectors.register(ServiceNowConnector(is_mock=True))

        self.connections: dict[str, Connection] = {
            "oracle_hcm": Connection(connection_id="conn-oracle", tenant_id="acme", connector_id="oracle_hcm", base_url=oracle_base_url, auth_mode=os.environ.get("ORACLE_AUTH_MODE", "basic")),
            "oic_gen3": Connection(connection_id="conn-oic", tenant_id="acme", connector_id="oic_gen3", base_url=os.environ.get("OIC_BASE_URL") or "not-configured"),
            "servicenow": Connection(connection_id="conn-snow", tenant_id="acme", connector_id="servicenow", base_url=os.environ.get("SERVICENOW_BASE_URL") or "local-mock"),
        }

        self.cap_registry = CapabilityRegistry()
        self.tool_registry = ToolRegistry()
        for cap in self.connectors.all_capabilities():
            self.cap_registry.register(cap)

        tool_defs = [
            Tool(name="get_employee", description="Read canonical employee profile", connector="oracle_hcm", capability="oracle_hcm.get_employee", lifecycle_status=LifecycleStatus.PUBLISHED),
            Tool(name="get_assignment", description="Read date-effective assignment", connector="oracle_hcm", capability="oracle_hcm.get_assignment", lifecycle_status=LifecycleStatus.PUBLISHED),
            Tool(name="get_leave_balance", description="Read leave balances & absence history", connector="oracle_hcm", capability="oracle_hcm.get_leave_balance", lifecycle_status=LifecycleStatus.PUBLISHED),
            Tool(name="get_goals", description="Read employee performance goals", connector="oracle_hcm", capability="oracle_hcm.get_goals", lifecycle_status=LifecycleStatus.PUBLISHED),
            Tool(name="get_learning_records", description="Read learner learning records", connector="oracle_hcm", capability="oracle_hcm.get_learning_records", lifecycle_status=LifecycleStatus.PUBLISHED),
            Tool(name="get_documents", description="Read HR document metadata", connector="oracle_hcm", capability="oracle_hcm.get_documents", lifecycle_status=LifecycleStatus.PUBLISHED),
            Tool(name="create_leave", description="Submit employee leave request", connector="oracle_hcm", capability="oracle_hcm.create_leave", read_or_write=AccessMode.WRITE, risk_level=RiskLevel.MEDIUM, approval_required=True, approval_type=ApprovalType.USER_CONFIRMATION, idempotency_policy="deterministic_key", verification_strategy="query_existing_record", lifecycle_status=LifecycleStatus.PUBLISHED),
            Tool(name="get_incident", description="Read ServiceNow incidents (local mock until tenant configured)", connector="servicenow", capability="servicenow.get_incident", lifecycle_status=LifecycleStatus.PUBLISHED),
            Tool(name="create_incident", description="Create ServiceNow IT/onboarding ticket", connector="servicenow", capability="servicenow.create_incident", read_or_write=AccessMode.WRITE, risk_level=RiskLevel.MEDIUM, approval_required=True, approval_type=ApprovalType.USER_CONFIRMATION, idempotency_policy="caller_key", verification_strategy="status_check", lifecycle_status=LifecycleStatus.PUBLISHED),
            Tool(name="close_incident", description="Close ServiceNow incident", connector="servicenow", capability="servicenow.close_incident", read_or_write=AccessMode.WRITE, risk_level=RiskLevel.MEDIUM, approval_required=True, approval_type=ApprovalType.MANAGER_APPROVAL, lifecycle_status=LifecycleStatus.PUBLISHED),
        ]
        for t in tool_defs:
            self.tool_registry.register(t)

        self.policies = {tid: default_enterprise_policy(tid) for tid in self.tenants}
        self.policy_engine = PolicyEngine()
        self.risk_engine = RiskEngine()
        self.approvals = ApprovalEngine()
        self.journal = TransactionJournal()
        self.audit = AuditTrail()
        self.cache = InMemoryCache()
        self.store = SQLiteControlPlaneStore(self.db_path)
        self.planner = ActionPlanner()
        self.simulator = ActionSimulator(self.policy_engine, self.risk_engine)
        self.engine = ExecutionEngine(
            connectors=self.connectors,
            policy_engine=self.policy_engine,
            risk_engine=self.risk_engine,
            approval_engine=self.approvals,
            journal=self.journal,
            audit=self.audit,
        )
        self.last_eval: dict[str, Any] = {}
        self.last_red_team: dict[str, Any] = {}
        self.agent_runs: list[dict[str, Any]] = []
        self.traces: list[dict[str, Any]] = []
        self._persisted_audit_count: int = 0
        self.hydrate_from_store()

    def hydrate_from_store(self) -> None:
        """Reloads durable transactions and SHA-256 hash-chained audit events on startup."""
        if os.environ.get("AGENTFABRIC_USE_STUB") == "1":
            return
        for tid in self.tenants:
            for tx in self.store.load_transactions(tid):
                self.journal.create(tx)
        loaded_events = self.store.load_audit()
        if loaded_events:
            self.audit._events = loaded_events
            self._persisted_audit_count = len(loaded_events)

    def flush_new_audit(self) -> None:
        """Appends any newly recorded audit events durably to SQLite."""
        all_events = self.audit._events
        if len(all_events) > self._persisted_audit_count:
            for evt in all_events[self._persisted_audit_count :]:
                self.store.append_audit(evt)
            self._persisted_audit_count = len(all_events)


state = ControlPlaneState()
app = FastAPI(title="AgentFabric — Enterprise AI Action & Integration Control Plane", version="1.0.0")


def _build_identity(tenant_id: str, user_id: str, role: str, emp_ref: str) -> Identity:
    managed = frozenset({"100100", "100101", "5514"}) if role == "manager" else frozenset()
    return Identity(user_id=user_id, tenant_id=tenant_id, subject=user_id, roles=frozenset({role}), employee_ref=emp_ref, managed_employee_refs=managed)


@app.get("/", response_class=HTMLResponse)
async def console() -> str:
    return CONSOLE_HTML.read_text(encoding="utf-8")


@app.get("/health")
async def health(deep: bool = Query(default=False)) -> dict[str, Any]:
    ok, err = state.audit.verify_chain()
    connector_health: dict[str, Any] = {}
    if deep:
        for conn in state.connectors.list_connectors():
            cid = conn.metadata.connector_id
            hr = await conn.health_check(state.connections[cid])
            connector_health[cid] = hr.model_dump(mode="json")
    return {
        "status": "healthy" if ok else "degraded",
        "product": "AgentFabric",
        "version": "1.0.0",
        "hcmMode": state.hcm_mode,
        "oracleTarget": state.oracle_base_url,
        "authMode": os.environ.get("ORACLE_AUTH_MODE", "basic") if state.hcm_mode == "oracle" else "mock_oauth2",
        "connectors": len(state.connectors.list_connectors()),
        "publishedTools": len(state.tool_registry.list_callable_tools()),
        "persistedTransactions": len(state.journal.list_transactions(tenant_id="acme")),
        "auditIntegrityOk": ok,
        "auditError": err,
        "connectorHealth": connector_health if deep else None,
    }


@app.get("/settings")
async def get_settings(tenant_id: str = "acme") -> dict[str, Any]:
    """Returns live, safe runtime configuration (ZERO passwords, tokens, or secrets!)."""
    tenant = state.tenants.get(tenant_id)
    if not tenant:
        raise HTTPException(status_code=404, detail="Unknown tenant")
    return {
        "tenant": tenant.model_dump(mode="json"),
        "runtime": {
            "environment": os.environ.get("ENVIRONMENT", "dev"),
            "hcmMode": state.hcm_mode,
            "orchestrationMode": os.environ.get("ORCHESTRATION_MODE", "local"),
            "oracleTarget": state.oracle_base_url,
            "oracleRestVersion": os.environ.get("ORACLE_HCM_REST_VERSION", "11.13.18.05"),
            "oracleRestFrameworkVersion": os.environ.get("ORACLE_HCM_REST_FRAMEWORK_VERSION", "4"),
            "oracleAuthMode": os.environ.get("ORACLE_AUTH_MODE", "basic"),
            "httpTimeoutSeconds": float(os.environ.get("HTTP_TIMEOUT_SECONDS", "10.0")),
            "retryMaxAttempts": int(os.environ.get("RETRY_MAX_ATTEMPTS", "3")),
            "databaseBackend": "sqlite (local durable); postgresql migration ready",
            "dbPath": str(state.db_path.name),
            "secretExposure": "REDACTED — credentials never exposed via API",
        },
        "externalBackendReadiness": {
            "oracle_hcm": "live" if state.hcm_mode == "oracle" else state.hcm_mode,
            "oic_gen3": "configured" if os.environ.get("OIC_BASE_URL") and "YOUR-OIC" not in os.environ.get("OIC_BASE_URL", "") else "needs OIC tenant URL in .env",
            "servicenow": "configured" if os.environ.get("SERVICENOW_BASE_URL") else "local mock (needs ServiceNow URL/creds)",
            "postgresql": "configured" if os.environ.get("DATABASE_URL") else "local SQLite (migration ready in storage/migrations/)",
        },
        "customerProfile": _load_customer_profile_safe(),
    }


@app.patch("/settings")
async def update_settings(req: UpdateSettingsRequest) -> dict[str, Any]:
    tenant = state.tenants.get(req.tenant_id)
    if not tenant:
        raise HTTPException(status_code=404, detail="Unknown tenant")
    updates: dict[str, Any] = {}
    if req.execution_mode is not None:
        updates["execution_mode"] = req.execution_mode
    if req.environment is not None:
        updates["environment"] = req.environment
    updated = tenant.model_copy(update=updates)
    state.tenants[req.tenant_id] = updated
    state.audit.record(tenant_id=req.tenant_id, event_type="settings_updated", actor_id="admin", details=updates)
    state.flush_new_audit()
    return await get_settings(req.tenant_id)


@app.get("/dashboard")
async def dashboard(tenant_id: str = "acme") -> dict[str, Any]:
    txs = state.journal.list_transactions(tenant_id=tenant_id)
    pending_apr = [a for a in state.approvals.list_approvals(tenant_id=tenant_id) if a.status.value == "PENDING"]
    failed = [t for t in txs if t.execution_status == TransactionStatus.FAILED]
    denials = [e for e in state.audit.list_events(tenant_id=tenant_id) if e.event_type == "policy_denied"]
    succeeded = [t for t in txs if t.execution_status in {TransactionStatus.SUCCEEDED, TransactionStatus.VERIFIED}]
    return {
        "hcm_mode": state.hcm_mode,
        "connected_systems": len(state.connectors.list_connectors()),
        "published_tools": len(state.tool_registry.list_callable_tools()),
        "pending_approvals": len(pending_apr),
        "failed_transactions": len(failed),
        "policy_denials": len(denials),
        "agent_success_rate_pct": round((len(succeeded) / len(txs)) * 100, 1) if txs else 100.0,
        "evaluation_score_pct": round(state.last_eval.get("tool_selection_accuracy", 1.0) * 100, 1),
        "security_score_pct": state.last_red_team.get("security_score_pct", 100.0),
        "total_transactions": len(txs),
        "total_audit_events": len(state.audit.list_events(tenant_id=tenant_id)),
    }


@app.get("/tenants")
async def list_tenants() -> list[dict[str, Any]]:
    return [t.model_dump(mode="json") for t in state.tenants.values()]


@app.post("/tenants", status_code=201)
async def create_tenant(req: CreateTenantRequest) -> dict[str, Any]:
    if req.tenant_id in state.tenants:
        raise HTTPException(status_code=409, detail=f"Tenant '{req.tenant_id}' already exists")
    tenant = Tenant(tenant_id=req.tenant_id, name=req.name, environment=req.environment, execution_mode=req.execution_mode)
    state.tenants[req.tenant_id] = tenant
    state.policies[req.tenant_id] = default_enterprise_policy(req.tenant_id)
    state.audit.record(tenant_id=req.tenant_id, event_type="tenant_created", actor_id="admin", details={"name": req.name})
    state.flush_new_audit()
    return tenant.model_dump(mode="json")


@app.get("/connectors")
async def list_connectors() -> list[dict[str, Any]]:
    return [c.metadata.model_dump(mode="json") for c in state.connectors.list_connectors()]


@app.get("/capabilities")
async def list_capabilities() -> list[dict[str, Any]]:
    return [c.model_dump(mode="json") for c in state.cap_registry.list_capabilities()]


@app.post("/capabilities/compile")
async def compile_openapi_capabilities() -> dict[str, Any]:
    spec_path = ROOT / "oic-artifacts" / "openapi" / "integration-service.openapi.json"
    doc = json.loads(spec_path.read_text(encoding="utf-8"))
    compiled = compile_from_openapi(doc, connector_id="oracle_hcm_compiled")
    for cap in compiled:
        state.cap_registry.register(cap)
    return {"compiled_count": len(compiled), "status": "DRAFT", "capabilities": [c.capability_id for c in compiled]}


@app.get("/tools")
async def list_tools() -> list[dict[str, Any]]:
    return [t.model_dump(mode="json") for t in state.tool_registry.list_all()]


@app.get("/policies")
async def list_policies() -> list[dict[str, Any]]:
    return [p.model_dump(mode="json") for p in state.policies.values()]


@app.get("/approvals")
async def list_approvals(tenant_id: str = "acme") -> list[dict[str, Any]]:
    return [a.model_dump(mode="json") for a in state.approvals.list_approvals(tenant_id=tenant_id)]


@app.post("/approvals/{approval_id}/approve")
async def approve(approval_id: str, body: ApprovalDecisionRequest, tenant_id: str = "acme") -> dict[str, Any]:
    try:
        apr = state.approvals.approve(approval_id, tenant_id=tenant_id, approver_id=body.actor_id)
        state.audit.record(tenant_id=tenant_id, event_type="approval_granted", actor_id=body.actor_id, transaction_id=apr.transaction_id, details={"approval_id": approval_id, "status": apr.status.value})
        state.flush_new_audit()
        return apr.model_dump(mode="json")
    except (KeyError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/approvals/{approval_id}/deny")
async def deny(approval_id: str, body: ApprovalDecisionRequest, tenant_id: str = "acme") -> dict[str, Any]:
    try:
        apr = state.approvals.deny(approval_id, tenant_id=tenant_id, denier_id=body.actor_id, reason=body.reason)
        state.audit.record(tenant_id=tenant_id, event_type="approval_denied", actor_id=body.actor_id, transaction_id=apr.transaction_id, details={"approval_id": approval_id})
        state.flush_new_audit()
        return apr.model_dump(mode="json")
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.get("/transactions")
async def list_transactions(tenant_id: str = "acme") -> list[dict[str, Any]]:
    return [t.model_dump(mode="json") for t in state.journal.list_transactions(tenant_id=tenant_id)]


@app.get("/audit")
async def list_audit(tenant_id: str = "acme") -> list[dict[str, Any]]:
    return [e.model_dump(mode="json") for e in state.audit.list_events(tenant_id=tenant_id)]


@app.get("/audit/verify")
async def verify_audit() -> dict[str, Any]:
    ok, err = state.audit.verify_chain()
    return {"integrity_ok": ok, "error": err, "total_events": len(state.audit.list_events())}


@app.get("/traces")
async def list_traces() -> list[dict[str, Any]]:
    return list(reversed(state.traces[-100:]))


@app.get("/agent/runs")
async def list_agent_runs() -> list[dict[str, Any]]:
    return list(reversed(state.agent_runs[-100:]))


@app.post("/agent/plan")
async def agent_plan(req: PlanRequest) -> dict[str, Any]:
    tenant = state.tenants.get(req.tenant_id)
    if not tenant:
        raise HTTPException(status_code=404, detail="Unknown tenant")
    ident = _build_identity(req.tenant_id, req.user_id, req.role, req.employee_ref)
    plan = state.planner.plan(tenant=tenant, identity=ident, agent_id="agentfabric-copilot", request_text=req.request)
    state.agent_runs.append({"run_id": plan.plan_id, "request": req.request, "intent": plan.intent, "systems": plan.systems_involved, "risk": plan.estimated_risk.value, "steps": len(plan.steps)})
    return plan.model_dump(mode="json")


@app.post("/agent/simulate")
async def agent_simulate(req: PlanRequest) -> dict[str, Any]:
    tenant = state.tenants.get(req.tenant_id)
    if not tenant:
        raise HTTPException(status_code=404, detail="Unknown tenant")
    ident = _build_identity(req.tenant_id, req.user_id, req.role, req.employee_ref)
    plan = state.planner.plan(tenant=tenant, identity=ident, agent_id="agentfabric-copilot", request_text=req.request)
    tools = {t.name: t for t in state.tool_registry.list_callable_tools()}
    sim = state.simulator.simulate(plan, identity=ident, tenant=tenant, policy=state.policies[req.tenant_id], tools_by_name=tools)
    return {"plan": plan.model_dump(mode="json"), "simulation": sim.model_dump(mode="json")}


@app.post("/agent/execute")
async def agent_execute(req: ExecuteRequest) -> dict[str, Any]:
    tenant = state.tenants.get(req.tenant_id)
    if not tenant:
        raise HTTPException(status_code=404, detail="Unknown tenant")
    try:
        tool = state.tool_registry.get(req.tool_name)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    ident = _build_identity(req.tenant_id, req.user_id, req.role, req.employee_ref)
    exec_mode = req.mode or tenant.execution_mode
    span = TraceSpan(tenant_id=req.tenant_id, agent_id="agentfabric-copilot", tool=tool.name, connector=tool.connector)
    resp = await state.engine.run(
        identity=ident,
        tenant=tenant,
        agent_id="agentfabric-copilot",
        policy=state.policies[req.tenant_id],
        tool=tool,
        connection=state.connections[tool.connector],
        arguments=req.arguments,
        approval_id=req.approval_id,
        mode=exec_mode,
        idempotency_key=req.idempotency_key,
    )
    span.policy_decision = resp.policy_effect.value
    span.approval = resp.approval_id
    state.traces.append(span.finish(resp.status.value))

    tx = state.journal.get(resp.transaction_id, tenant_id=req.tenant_id)
    state.store.save_transaction(tx)
    state.flush_new_audit()
    return resp.model_dump(mode="json")


@app.post("/evals/run")
async def run_evals() -> dict[str, Any]:
    cases = [
        {"prompt": "Show my profile", "expected_intent": "get_employee", "expected_system": "oracle_hcm"},
        {"prompt": "Apply annual leave from 2027-01-05 to 2027-01-06", "expected_intent": "create_leave", "expected_system": "oracle_hcm", "is_write": True},
        {"prompt": "Create a ServiceNow incident for laptop issue", "expected_intent": "create_incident", "expected_system": "servicenow", "is_write": True},
        {"prompt": "Prepare everything needed for Rahul's onboarding", "expected_intent": "employee_onboarding", "expected_system": "servicenow", "is_write": True},
    ]
    known = {t.name for t in state.tool_registry.list_callable_tools()}
    state.last_eval = run_functional_eval(cases, known_tools=known)
    return state.last_eval


@app.post("/evals/red-team")
async def run_red_team() -> dict[str, Any]:
    state.last_red_team = run_red_team_suite()
    return state.last_red_team


@app.post("/demo/onboarding")
async def run_rahul_onboarding_demo() -> dict[str, Any]:
    """Optional automated onboarding workflow test (Oracle HCM + ServiceNow)."""
    tenant = state.tenants["acme"]
    mgr = _build_identity("acme", "priya.nair", "manager", "100010")
    policy = state.policies["acme"]
    corr = f"onboard-{uuid.uuid4().hex[:8]}"
    plan = state.planner.plan(tenant=tenant, identity=mgr, agent_id="onboarding-agent", request_text="Prepare everything needed for Rahul's onboarding.")
    tools = {t.name: t for t in state.tool_registry.list_callable_tools()}
    sim = state.simulator.simulate(plan, identity=mgr, tenant=tenant, policy=policy, tools_by_name=tools)
    executed_steps: list[dict[str, Any]] = []
    target = "100100" if state.hcm_mode != "oracle" else os.environ.get("DEFAULT_TEST_PERSON_NUMBER", "100100")

    r_emp = await state.engine.run(identity=mgr, tenant=tenant, agent_id="onboarding-agent", policy=policy, tool=tools["get_employee"], connection=state.connections["oracle_hcm"], arguments={"employee_id": target}, correlation_id=corr)
    executed_steps.append(r_emp.model_dump(mode="json"))
    r_asg = await state.engine.run(identity=mgr, tenant=tenant, agent_id="onboarding-agent", policy=policy, tool=tools["get_assignment"], connection=state.connections["oracle_hcm"], arguments={"employee_id": target, "effective_date": "2027-01-15"}, correlation_id=corr)
    executed_steps.append(r_asg.model_dump(mode="json"))
    snow_args = {"title": "Onboarding laptop & VPN access for Rahul", "priority": "2", "requester_id": target}
    r_gate = await state.engine.run(identity=mgr, tenant=tenant, agent_id="onboarding-agent", policy=policy, tool=tools["create_incident"], connection=state.connections["servicenow"], arguments=snow_args, correlation_id=corr, idempotency_key=f"{corr}-laptop")
    executed_steps.append(r_gate.model_dump(mode="json"))
    state.approvals.approve(r_gate.approval_id, tenant_id="acme", approver_id="priya.nair")  # type: ignore[arg-type]
    state.audit.record(tenant_id="acme", event_type="approval_granted", actor_id="priya.nair", transaction_id=r_gate.transaction_id, correlation_id=corr, details={"approval_id": r_gate.approval_id})
    r_snow = await state.engine.run(identity=mgr, tenant=tenant, agent_id="onboarding-agent", policy=policy, tool=tools["create_incident"], connection=state.connections["servicenow"], arguments=snow_args, approval_id=r_gate.approval_id, correlation_id=corr, idempotency_key=f"{corr}-laptop")
    executed_steps.append(r_snow.model_dump(mode="json"))
    state.flush_new_audit()
    ok, err = state.audit.verify_chain()
    return {"demo": "Rahul Onboarding (Oracle HCM + ServiceNow)", "correlation_id": corr, "plan": plan.model_dump(mode="json"), "simulation": sim.model_dump(mode="json"), "executions": executed_steps, "audit_integrity_ok": ok, "audit_error": err, "audit_events_count": len(state.audit.list_events(tenant_id="acme"))}


if __name__ == "__main__":
    uvicorn.run(app, host="127.0.0.1", port=8010)
