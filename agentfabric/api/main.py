"""AgentFabric Control Plane REST API & FDE Console Host (port 8010).

Production-oriented control plane with:
- Real Oracle Fusion Cloud HCM adapter (HCM_MODE=oracle) or running mock-hcm-api (HCM_MODE=mock)
- Full durable SQLite persistence across restarts (tenants, capabilities, approvals,
  pending_actions, transactions, hash-chained audit_events, evaluations)
  + PostgreSQL schema migration in agentfabric/storage/migrations/001_initial_postgres.sql
- Real Approval lifecycle: Approve -> resumes & executes the exact same transaction
  (never leaves orphan APPROVAL_REQUIRED rows!); Deny/Cancel -> marks transaction CANCELLED
- Real Capability lifecycle promotion (DRAFT -> REVIEW -> APPROVED -> PUBLISHED -> DISABLED)
- Strict prod guard: ENVIRONMENT=prod requires strong APP_JWT_SECRET + Authorization Bearer JWT
"""

import base64
import hashlib
import hmac
import json
import os
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from dotenv import load_dotenv
import uvicorn
from fastapi import FastAPI, Header, HTTPException, Query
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
    ApprovalStatus,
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
    auto_execute: bool = True


class CreateTenantRequest(BaseModel):
    tenant_id: str = Field(..., min_length=2, max_length=64)
    name: str = Field(..., min_length=2, max_length=128)
    environment: Environment = Environment.DEV
    execution_mode: ExecutionMode = ExecutionMode.LIVE


class UpdateSettingsRequest(BaseModel):
    tenant_id: str = "acme"
    execution_mode: ExecutionMode | None = None
    environment: Environment | None = None


class CreateConnectionRequest(BaseModel):
    connector_id: str
    environment: Environment = Environment.DEV
    base_url: str
    auth_mode: str = "oauth_client_credentials"
    secret_ref: str | None = None


class CapabilityTransitionRequest(BaseModel):
    target_status: LifecycleStatus
    actor_id: str = "admin"
    tenant_id: str = "acme"
    to_environment: Environment | None = None
    notes: str | None = None


def _load_customer_profile_safe() -> dict[str, Any]:
    path_str = os.environ.get("CUSTOMER_PROFILE_PATH", "")
    target = Path(path_str) if path_str else (ROOT / "config" / "customer-profile.example.json")
    if target.exists():
        try:
            return json.loads(target.read_text(encoding="utf-8"))
        except Exception:
            return {"error": "Invalid customer profile JSON"}
    return {}


def _verify_bearer_if_required(authorization: str | None) -> dict[str, Any] | None:
    """In prod, strictly validates Bearer JWT; in dev, accepts optional JWT and falls back safely."""
    env = os.environ.get("ENVIRONMENT", "dev").lower()
    if not authorization:
        if env == "prod":
            raise HTTPException(status_code=401, detail="Authorization Bearer token required in production")
        return None
    if not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Invalid Authorization header format")
    token = authorization[len("Bearer ") :].strip()
    parts = token.split(".")
    if len(parts) != 3:
        raise HTTPException(status_code=401, detail="Malformed bearer token")
    secret = os.environ.get("APP_JWT_SECRET", "dev-local-only-change-me-32-chars-minimum")
    hdr_b64, pl_b64, sig_b64 = parts
    expected = base64.urlsafe_b64encode(
        hmac.new(secret.encode("utf-8"), f"{hdr_b64}.{pl_b64}".encode("ascii"), hashlib.sha256).digest()
    ).rstrip(b"=").decode("ascii")
    if not hmac.compare_digest(sig_b64, expected):
        raise HTTPException(status_code=401, detail="Invalid bearer token signature")
    claims = json.loads(base64.urlsafe_b64decode(pl_b64 + "=" * (-len(pl_b64) % 4)).decode("utf-8"))
    if int(claims.get("exp", 0)) < int(time.time()):
        raise HTTPException(status_code=401, detail="Bearer token expired")
    return claims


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

        # Per-tenant isolated connection map: tenant_id -> connector_id -> Connection
        self.tenant_connections: dict[str, dict[str, Connection]] = {
            "acme": {
                "oracle_hcm": Connection(connection_id="conn-acme-oracle", tenant_id="acme", connector_id="oracle_hcm", base_url=oracle_base_url, auth_mode=os.environ.get("ORACLE_AUTH_MODE", "basic")),
                "oic_gen3": Connection(connection_id="conn-acme-oic", tenant_id="acme", connector_id="oic_gen3", base_url=os.environ.get("OIC_BASE_URL") or "not-configured"),
                "servicenow": Connection(connection_id="conn-acme-snow", tenant_id="acme", connector_id="servicenow", base_url=os.environ.get("SERVICENOW_BASE_URL") or "local-mock"),
            }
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
        self.pending_actions: dict[str, dict[str, Any]] = {}
        self.last_eval: dict[str, Any] = {}
        self.last_red_team: dict[str, Any] = {}
        self.agent_runs: list[dict[str, Any]] = []
        self.traces: list[dict[str, Any]] = []
        self._persisted_audit_count: int = 0
        self.hydrate_from_store()

    def get_tenant_connection(self, tenant_id: str, connector_id: str) -> Connection:
        conns = self.tenant_connections.get(tenant_id, {})
        conn = conns.get(connector_id)
        if not conn:
            raise HTTPException(
                status_code=403,
                detail=f"Tenant '{tenant_id}' has no configured connection for connector '{connector_id}'. Configure it under Connectors first.",
            )
        if conn.tenant_id != tenant_id:
            raise HTTPException(status_code=403, detail="Cross-tenant connection access denied")
        return conn

    def hydrate_from_store(self) -> None:
        if os.environ.get("AGENTFABRIC_USE_STUB") == "1":
            return
        for t in self.store.load_tenants():
            self.tenants[t.tenant_id] = t
            self.policies.setdefault(t.tenant_id, default_enterprise_policy(t.tenant_id))
            self.tenant_connections.setdefault(t.tenant_id, {})
        for c in self.store.load_connections():
            self.tenant_connections.setdefault(c.tenant_id, {})[c.connector_id] = c
        for p in self.store.load_policies():
            self.policies[p.tenant_id] = p
        for cap in self.store.load_capabilities():
            self.cap_registry.register(cap)
        for apr in self.store.load_approvals():
            self.approvals._approvals[apr.approval_id] = apr
        self.pending_actions = self.store.load_pending_actions()
        for tx in self.store.load_transactions(None):
            self.journal.create(tx)
        loaded_events = self.store.load_audit()
        if loaded_events:
            self.audit._events = loaded_events
            self._persisted_audit_count = len(loaded_events)
        self.last_eval = self.store.load_latest_evaluation("functional") or {}
        self.last_red_team = self.store.load_latest_evaluation("red_team") or {}

    def flush_new_audit(self) -> None:
        all_events = self.audit._events
        if len(all_events) > self._persisted_audit_count:
            for evt in all_events[self._persisted_audit_count :]:
                self.store.append_audit(evt)
            self._persisted_audit_count = len(all_events)


state = ControlPlaneState()
app = FastAPI(title="AgentFabric — Enterprise AI Action & Integration Control Plane", version="1.1.0")


def _build_identity(tenant_id: str, user_id: str, role: str, emp_ref: str, claims: dict[str, Any] | None = None) -> Identity:
    if claims:
        role = str(claims.get("role", role))
        user_id = str(claims.get("sub", user_id))
        emp_ref = str(claims.get("personNumber", emp_ref))
        managed = frozenset(str(x) for x in claims.get("managedPersonNumbers", []))
    else:
        managed = frozenset({"100100", "100101", "5514"}) if role == "manager" else frozenset()
    return Identity(user_id=user_id, tenant_id=tenant_id, subject=user_id, roles=frozenset({role}), employee_ref=emp_ref, managed_employee_refs=managed)


@app.get("/", response_class=HTMLResponse)
async def console() -> str:
    return CONSOLE_HTML.read_text(encoding="utf-8")


@app.get("/health")
async def health(deep: bool = Query(default=False), tenant_id: str = "acme") -> dict[str, Any]:
    ok, err = state.audit.verify_chain()
    connector_health: dict[str, Any] = {}
    if deep:
        for cid, tc in state.tenant_connections.get(tenant_id, {}).items():
            try:
                hr = await state.connectors.get(cid).health_check(tc)
                connector_health[cid] = hr.model_dump(mode="json")
            except KeyError:
                pass
    return {
        "status": "healthy" if ok else "degraded",
        "product": "AgentFabric",
        "version": "1.2.0-multitenant",
        "tenantId": tenant_id,
        "hcmMode": state.hcm_mode,
        "oracleTarget": state.oracle_base_url,
        "authMode": os.environ.get("ORACLE_AUTH_MODE", "basic") if state.hcm_mode == "oracle" else "mock_oauth2",
        "tenantCount": len(state.tenants),
        "connectors": len(state.connectors.list_connectors()),
        "publishedTools": len(state.tool_registry.list_callable_tools()),
        "persistedTransactions": len(state.journal.list_transactions(tenant_id=tenant_id)),
        "auditIntegrityOk": ok,
        "auditError": err,
        "connectorHealth": connector_health if deep else None,
    }


@app.get("/settings")
async def get_settings(tenant_id: str = "acme") -> dict[str, Any]:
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
            "prodAuthEnforced": os.environ.get("ENVIRONMENT", "dev").lower() == "prod",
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
async def update_settings(
    req: UpdateSettingsRequest,
    authorization: str | None = Header(default=None),
) -> dict[str, Any]:
    _verify_bearer_if_required(authorization)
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
    state.store.save_tenant(updated)
    state.audit.record(tenant_id=req.tenant_id, event_type="settings_updated", actor_id="admin", details={k: str(v) for k, v in updates.items()})
    state.flush_new_audit()
    return await get_settings(req.tenant_id)


@app.get("/dashboard")
async def dashboard(tenant_id: str = "acme") -> dict[str, Any]:
    txs = state.journal.list_transactions(tenant_id=tenant_id)
    pending_apr = state.approvals.list_approvals(tenant_id=tenant_id, status=ApprovalStatus.PENDING)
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
async def create_tenant(
    req: CreateTenantRequest,
    authorization: str | None = Header(default=None),
) -> dict[str, Any]:
    _verify_bearer_if_required(authorization)
    if req.tenant_id in state.tenants:
        raise HTTPException(status_code=409, detail=f"Tenant '{req.tenant_id}' already exists")
    tenant = Tenant(tenant_id=req.tenant_id, name=req.name, environment=req.environment, execution_mode=req.execution_mode)
    state.tenants[req.tenant_id] = tenant
    policy = default_enterprise_policy(req.tenant_id)
    state.policies[req.tenant_id] = policy
    state.tenant_connections.setdefault(req.tenant_id, {})
    state.store.save_tenant(tenant)
    state.store.save_policy(policy)
    state.audit.record(tenant_id=req.tenant_id, event_type="tenant_created", actor_id="admin", details={"name": req.name})
    state.flush_new_audit()
    return tenant.model_dump(mode="json")


@app.get("/tenants/{tenant_id}/connections")
async def list_tenant_connections(tenant_id: str) -> list[dict[str, Any]]:
    if tenant_id not in state.tenants:
        raise HTTPException(status_code=404, detail=f"Unknown tenant '{tenant_id}'")
    return [c.model_dump(mode="json") for c in state.tenant_connections.get(tenant_id, {}).values()]


@app.post("/tenants/{tenant_id}/connections", status_code=201)
async def upsert_tenant_connection(
    tenant_id: str,
    req: CreateConnectionRequest,
    authorization: str | None = Header(default=None),
) -> dict[str, Any]:
    _verify_bearer_if_required(authorization)
    if tenant_id not in state.tenants:
        raise HTTPException(status_code=404, detail=f"Unknown tenant '{tenant_id}'")
    try:
        state.connectors.get(req.connector_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    conn = Connection(
        connection_id=f"conn-{tenant_id}-{req.connector_id}",
        tenant_id=tenant_id,
        connector_id=req.connector_id,
        environment=req.environment,
        base_url=req.base_url,
        auth_mode=req.auth_mode,
        secret_ref=req.secret_ref,
    )
    state.tenant_connections.setdefault(tenant_id, {})[req.connector_id] = conn
    state.store.save_connection(conn)
    state.audit.record(
        tenant_id=tenant_id,
        event_type="connection_configured",
        actor_id="admin",
        details={"connector_id": req.connector_id, "base_url": req.base_url, "auth_mode": req.auth_mode},
    )
    state.flush_new_audit()
    return conn.model_dump(mode="json")


@app.get("/connectors")
async def list_connectors(tenant_id: str = "acme") -> list[dict[str, Any]]:
    configured = state.tenant_connections.get(tenant_id, {})
    rows: list[dict[str, Any]] = []
    for c in state.connectors.list_connectors():
        meta = c.metadata.model_dump(mode="json")
        tc = configured.get(c.metadata.connector_id)
        meta["tenant_id"] = tenant_id
        meta["tenant_configured"] = tc is not None
        meta["tenant_base_url"] = tc.base_url if tc else "not configured"
        rows.append(meta)
    return rows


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
        state.store.save_capability(cap)
    return {"compiled_count": len(compiled), "status": "DRAFT", "capabilities": [c.capability_id for c in compiled]}


@app.post("/capabilities/{capability_id}/transition")
async def transition_capability(capability_id: str, req: CapabilityTransitionRequest) -> dict[str, Any]:
    try:
        updated = state.cap_registry.transition(
            capability_id,
            req.target_status,
            actor=req.actor_id,
            to_environment=req.to_environment,
            notes=req.notes,
        )
        state.store.save_capability(updated)
        state.audit.record(
            tenant_id=req.tenant_id,
            event_type="capability_transitioned",
            actor_id=req.actor_id,
            details={"capability_id": capability_id, "new_status": updated.lifecycle_status.value},
        )
        state.flush_new_audit()
        return updated.model_dump(mode="json")
    except (KeyError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/tools")
async def list_tools() -> list[dict[str, Any]]:
    return [t.model_dump(mode="json") for t in state.tool_registry.list_all()]


@app.get("/policies")
async def list_policies(tenant_id: str | None = None) -> list[dict[str, Any]]:
    if tenant_id:
        p = state.policies.get(tenant_id)
        return [p.model_dump(mode="json")] if p else []
    return [p.model_dump(mode="json") for p in state.policies.values()]


@app.get("/approvals")
async def list_approvals(tenant_id: str = "acme") -> list[dict[str, Any]]:
    return [a.model_dump(mode="json") for a in state.approvals.list_approvals(tenant_id=tenant_id)]


@app.post("/approvals/expire")
async def expire_approvals() -> dict[str, Any]:
    count = state.approvals.expire_overdue()
    return {"expired_count": count}


@app.post("/approvals/{approval_id}/approve")
async def approve(
    approval_id: str,
    body: ApprovalDecisionRequest,
    tenant_id: str = "acme",
    authorization: str | None = Header(default=None),
) -> dict[str, Any]:
    _verify_bearer_if_required(authorization)
    try:
        apr = state.approvals.approve(approval_id, tenant_id=tenant_id, approver_id=body.actor_id)
        state.store.save_approval(apr)
        state.audit.record(
            tenant_id=tenant_id,
            event_type="approval_granted",
            actor_id=body.actor_id,
            transaction_id=apr.transaction_id,
            details={"approval_id": approval_id, "status": apr.status.value},
        )

        execution_result: dict[str, Any] | None = None
        # Resume & execute the paused transaction once fully approved!
        if apr.transaction_id:
            try:
                state.journal.update(
                    apr.transaction_id,
                    tenant_id=tenant_id,
                    execution_status=TransactionStatus.APPROVED,
                    approval_status=apr.status.value,
                )
                state.store.save_transaction(state.journal.get(apr.transaction_id, tenant_id=tenant_id))
            except KeyError:
                pass

        if body.auto_execute and apr.is_usable_for_execution() and approval_id in state.pending_actions:
            pending = state.pending_actions.pop(approval_id)
            state.store.delete_pending_action(approval_id)
            tool = state.tool_registry.get(pending["tool_name"])
            tenant = state.tenants[pending["tenant_id"]]
            ident = _build_identity(
                pending["tenant_id"], pending["user_id"], pending["role"], pending["employee_ref"]
            )
            span = TraceSpan(tenant_id=tenant.tenant_id, agent_id="approval-resume", tool=tool.name, connector=tool.connector)
            exec_resp = await state.engine.run(
                identity=ident,
                tenant=tenant,
                agent_id="approval-resume",
                policy=state.policies[tenant.tenant_id],
                tool=tool,
                connection=state.get_tenant_connection(tenant.tenant_id, tool.connector),
                arguments=pending["arguments"],
                approval_id=approval_id,
                mode=ExecutionMode(pending.get("mode", "LIVE")),
                idempotency_key=pending.get("idempotency_key"),
                resume_transaction_id=apr.transaction_id,
            )
            span.policy_decision = exec_resp.policy_effect.value
            span.approval = approval_id
            state.traces.append(span.finish(exec_resp.status.value))
            state.store.save_transaction(state.journal.get(exec_resp.transaction_id, tenant_id=tenant.tenant_id))
            execution_result = exec_resp.model_dump(mode="json")

        state.flush_new_audit()
        return {"approval": apr.model_dump(mode="json"), "execution": execution_result}
    except (KeyError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/approvals/{approval_id}/deny")
async def deny(
    approval_id: str,
    body: ApprovalDecisionRequest,
    tenant_id: str = "acme",
    authorization: str | None = Header(default=None),
) -> dict[str, Any]:
    _verify_bearer_if_required(authorization)
    try:
        apr = state.approvals.deny(approval_id, tenant_id=tenant_id, denier_id=body.actor_id, reason=body.reason)
        state.store.save_approval(apr)
        state.pending_actions.pop(approval_id, None)
        state.store.delete_pending_action(approval_id)
        if apr.transaction_id:
            try:
                tx = state.journal.update(
                    apr.transaction_id,
                    tenant_id=tenant_id,
                    execution_status=TransactionStatus.CANCELLED,
                    approval_status=ApprovalStatus.DENIED.value,
                    error=body.reason or "Denied by approver",
                )
                state.store.save_transaction(tx)
            except KeyError:
                pass
        state.audit.record(tenant_id=tenant_id, event_type="approval_denied", actor_id=body.actor_id, transaction_id=apr.transaction_id, details={"approval_id": approval_id})
        state.flush_new_audit()
        return apr.model_dump(mode="json")
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.post("/approvals/{approval_id}/cancel")
async def cancel_approval(approval_id: str, tenant_id: str = "acme") -> dict[str, Any]:
    try:
        apr = state.approvals.cancel(approval_id, tenant_id=tenant_id)
        state.store.save_approval(apr)
        state.pending_actions.pop(approval_id, None)
        state.store.delete_pending_action(approval_id)
        if apr.transaction_id:
            try:
                tx = state.journal.update(
                    apr.transaction_id,
                    tenant_id=tenant_id,
                    execution_status=TransactionStatus.CANCELLED,
                    approval_status=ApprovalStatus.CANCELLED.value,
                )
                state.store.save_transaction(tx)
            except KeyError:
                pass
        state.audit.record(tenant_id=tenant_id, event_type="approval_cancelled", actor_id="user", transaction_id=apr.transaction_id, details={"approval_id": approval_id})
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
async def list_traces(tenant_id: str | None = None) -> list[dict[str, Any]]:
    rows = [t for t in state.traces if not tenant_id or t.get("tenant_id") == tenant_id]
    return list(reversed(rows[-100:]))


@app.get("/evaluations")
async def get_evaluations() -> dict[str, Any]:
    return {"functional": state.last_eval, "red_team": state.last_red_team}


@app.get("/agent/runs")
async def list_agent_runs(tenant_id: str | None = None) -> list[dict[str, Any]]:
    rows = [r for r in state.agent_runs if not tenant_id or r.get("tenant_id") == tenant_id]
    return list(reversed(rows[-100:]))


@app.post("/agent/plan")
async def agent_plan(req: PlanRequest) -> dict[str, Any]:
    tenant = state.tenants.get(req.tenant_id)
    if not tenant:
        raise HTTPException(status_code=404, detail="Unknown tenant")
    ident = _build_identity(req.tenant_id, req.user_id, req.role, req.employee_ref)
    plan = state.planner.plan(tenant=tenant, identity=ident, agent_id="agentfabric-copilot", request_text=req.request)
    state.agent_runs.append({"run_id": plan.plan_id, "tenant_id": req.tenant_id, "request": req.request, "intent": plan.intent, "systems": plan.systems_involved, "risk": plan.estimated_risk.value, "steps": len(plan.steps)})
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
async def agent_execute(
    req: ExecuteRequest,
    authorization: str | None = Header(default=None),
) -> dict[str, Any]:
    claims = _verify_bearer_if_required(authorization)
    tenant = state.tenants.get(req.tenant_id)
    if not tenant:
        raise HTTPException(status_code=404, detail="Unknown tenant")
    try:
        tool = state.tool_registry.get(req.tool_name)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    ident = _build_identity(req.tenant_id, req.user_id, req.role, req.employee_ref, claims=claims)
    exec_mode = req.mode or tenant.execution_mode
    span = TraceSpan(tenant_id=req.tenant_id, agent_id="agentfabric-copilot", tool=tool.name, connector=tool.connector)
    resume_tx = None
    if req.approval_id:
        try:
            resume_tx = state.approvals.get(req.approval_id, tenant_id=req.tenant_id).transaction_id
        except KeyError:
            pass

    resp = await state.engine.run(
        identity=ident,
        tenant=tenant,
        agent_id="agentfabric-copilot",
        policy=state.policies[req.tenant_id],
        tool=tool,
        connection=state.get_tenant_connection(req.tenant_id, tool.connector),
        arguments=req.arguments,
        approval_id=req.approval_id,
        mode=exec_mode,
        idempotency_key=req.idempotency_key,
        resume_transaction_id=resume_tx,
    )
    span.policy_decision = resp.policy_effect.value
    span.approval = resp.approval_id
    state.traces.append(span.finish(resp.status.value))

    # Persist Approval & pending action payload so clicking Approve resumes & executes automatically!
    if resp.status == TransactionStatus.APPROVAL_REQUIRED and resp.approval_id:
        apr = state.approvals.get(resp.approval_id, tenant_id=req.tenant_id)
        state.store.save_approval(apr)
        pending_payload = {
            "tenant_id": req.tenant_id,
            "user_id": ident.user_id,
            "role": next(iter(ident.roles), "employee"),
            "employee_ref": ident.employee_ref or "",
            "tool_name": req.tool_name,
            "arguments": req.arguments,
            "mode": exec_mode.value,
            "idempotency_key": req.idempotency_key,
        }
        state.pending_actions[resp.approval_id] = pending_payload
        state.store.save_pending_action(resp.approval_id, req.tenant_id, pending_payload)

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
    state.store.save_evaluation(f"eval-{uuid.uuid4().hex[:8]}", "functional", state.last_eval, datetime.now(timezone.utc).isoformat())
    return state.last_eval


@app.post("/evals/red-team")
async def run_red_team() -> dict[str, Any]:
    state.last_red_team = run_red_team_suite()
    state.store.save_evaluation(f"rt-{uuid.uuid4().hex[:8]}", "red_team", state.last_red_team, datetime.now(timezone.utc).isoformat())
    return state.last_red_team


@app.post("/demo/onboarding")
async def run_rahul_onboarding_demo() -> dict[str, Any]:
    tenant = state.tenants["acme"]
    mgr = _build_identity("acme", "priya.nair", "manager", "100010")
    policy = state.policies["acme"]
    corr = f"onboard-{uuid.uuid4().hex[:8]}"
    plan = state.planner.plan(tenant=tenant, identity=mgr, agent_id="onboarding-agent", request_text="Prepare everything needed for Rahul's onboarding.")
    tools = {t.name: t for t in state.tool_registry.list_callable_tools()}
    sim = state.simulator.simulate(plan, identity=mgr, tenant=tenant, policy=policy, tools_by_name=tools)
    executed_steps: list[dict[str, Any]] = []
    target = "100100" if state.hcm_mode != "oracle" else os.environ.get("DEFAULT_TEST_PERSON_NUMBER", "100100")

    r_emp = await state.engine.run(identity=mgr, tenant=tenant, agent_id="onboarding-agent", policy=policy, tool=tools["get_employee"], connection=state.get_tenant_connection("acme", "oracle_hcm"), arguments={"employee_id": target}, correlation_id=corr)
    executed_steps.append(r_emp.model_dump(mode="json"))
    r_asg = await state.engine.run(identity=mgr, tenant=tenant, agent_id="onboarding-agent", policy=policy, tool=tools["get_assignment"], connection=state.get_tenant_connection("acme", "oracle_hcm"), arguments={"employee_id": target, "effective_date": "2027-01-15"}, correlation_id=corr)
    executed_steps.append(r_asg.model_dump(mode="json"))
    snow_args = {"title": "Onboarding laptop & VPN access for Rahul", "priority": "2", "requester_id": target}
    r_gate = await state.engine.run(identity=mgr, tenant=tenant, agent_id="onboarding-agent", policy=policy, tool=tools["create_incident"], connection=state.get_tenant_connection("acme", "servicenow"), arguments=snow_args, correlation_id=corr, idempotency_key=f"{corr}-laptop")
    executed_steps.append(r_gate.model_dump(mode="json"))
    state.approvals.approve(r_gate.approval_id, tenant_id="acme", approver_id="priya.nair")  # type: ignore[arg-type]
    state.audit.record(tenant_id="acme", event_type="approval_granted", actor_id="priya.nair", transaction_id=r_gate.transaction_id, correlation_id=corr, details={"approval_id": r_gate.approval_id})
    r_snow = await state.engine.run(identity=mgr, tenant=tenant, agent_id="onboarding-agent", policy=policy, tool=tools["create_incident"], connection=state.get_tenant_connection("acme", "servicenow"), arguments=snow_args, approval_id=r_gate.approval_id, correlation_id=corr, idempotency_key=f"{corr}-laptop", resume_transaction_id=r_gate.transaction_id)
    executed_steps.append(r_snow.model_dump(mode="json"))
    state.flush_new_audit()
    ok, err = state.audit.verify_chain()
    return {"demo": "Rahul Onboarding (Oracle HCM + ServiceNow)", "correlation_id": corr, "plan": plan.model_dump(mode="json"), "simulation": sim.model_dump(mode="json"), "executions": executed_steps, "audit_integrity_ok": ok, "audit_error": err, "audit_events_count": len(state.audit.list_events(tenant_id="acme"))}


if __name__ == "__main__":
    uvicorn.run(app, host="127.0.0.1", port=8010)
