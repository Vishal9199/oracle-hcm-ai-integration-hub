# AgentFabric — Product Architecture & Transformation Plan

**Product:** **AgentFabric** — *Enterprise AI Action & Integration Control Plane*  
**Tagline:** *"Connect. Govern. Approve. Execute. Audit."*  
**Origin:** Evolved from **Oracle HCM AI Integration Hub** (commit `54d46d7`). Oracle HCM becomes the **first connector and reference vertical**, not the entire platform.

---

## 1. Current Architecture (Baseline at `54d46d7`)

Today the repository is a **single-vertical, Oracle-centric** three-service integration hub running natively in Python `.venv` (no Docker):

```mermaid
flowchart TB
    Client["AI Agent / Web Demo UI (:8004) / CLI / Postman"]
    MCP["mcp-server (:8003)<br/>FastMCP · 8 HCM tools<br/>semantic_mapper.py (hardcoded HCM)"]
    INT["integration-service (:8002)<br/>OIC-style orchestration<br/>security.py · hcm_client.py · leave_service.py"]
    MOCK["mock-hcm-api (:8001)<br/>SQLite · 120 workers"]
    FUSION["Oracle Fusion HCM<br/>(live read-only verified)"]
    OIC["OIC Gen 3<br/>(ORCHESTRATION_MODE=oic, untested live)"]

    Client --> MCP
    MCP --> INT
    MCP -.-> OIC
    INT --> MOCK
    INT --> FUSION
```

### Strengths to Preserve (Do NOT Rewrite)
- Real official `FastMCP` server (Streamable HTTP `/mcp/` + `--stdio`)
- Production-tested `OracleHCMClient` (pooled `httpx.AsyncClient`, jittered backoff, HTTP-date `Retry-After`, circuit breaker, `Effective-Of`, nested `expand=names,emails,workRelationships.assignments`, `/planBalances`, `/performanceGoals`, `assignedToNumber`, RFC-7807 `o:errorDetails`)
- OAuth 2.0 client (RS256 JWT User Assertion + `client_credentials` + non-prod Basic Auth)
- Timeout reconciliation & `Idempotency-Key` protection
- Structured JSON logging with secret/PII redaction
- 27 passing `pytest` tests + 10-folder Postman/Newman suite + GitHub Actions CI
- FDE preflight doctor, customer profile JSON pattern, eval harness, and OIC deployment artifacts

### Gaps Preventing It From Being a Platform
1. **Oracle terminology leaks everywhere** (`PersonNumber`, `leave_service`, `employee_profile`) into routing, schemas, and MCP tools.
2. **No connector abstraction** — adding ServiceNow or Salesforce would require duplicating orchestration, security, retry, and logging.
3. **No tenant isolation** (`tenant_id` absent on caller context, transactions, policies, and audit records).
4. **No explicit Policy / Risk / Approval engines** — RBAC (`authorize_employee_access`) and confirmation gate (`confirmed=false`) are embedded inside `leave_service.py` instead of reusable governance engines.
5. **No durable Transaction Journal or append-only Audit Trail** — state lives only in logs and the mock HCM SQLite DB.
6. **No Planner / Simulation (`POST /agent/plan`, `POST /agent/simulate`) / Shadow Mode / Action Replay**.
7. **No Capability Registry or API-to-Agent Compiler** (`DRAFT → REVIEW → APPROVED → PUBLISHED`).
8. **No Evaluation Platform / Red-Team Suite** beyond basic intent parsing checks.

---

## 2. Target Architecture (AgentFabric Control Plane)

```mermaid
flowchart TB
    AI["AI Agent / Copilot / MCP Client / FDE Console"]
    subgraph AF["AgentFabric Core (Vendor-Agnostic, Multi-Tenant)"]
        RT["Agent Runtime & Model Adapter<br/>(Deterministic / OpenAI / Anthropic / Local)"]
        PL["Planner & Simulator<br/>(/agent/plan · /agent/simulate · Shadow · Replay)"]
        SEM["Semantic Layer<br/>(Canonical Ontology · Mappings · Validators)"]
        REG["Capability & Tool Registry<br/>(Lifecycle: DRAFT→REVIEW→APPROVED→PUBLISHED)"]
        POL["Policy Engine<br/>(ALLOW / DENY / REQUIRE_APPROVAL)"]
        RSK["Risk Engine<br/>(LOW / MEDIUM / HIGH / CRITICAL)"]
        APP["Approval Engine<br/>(USER / MANAGER / DUAL / ADMIN)"]
        EXE["Execution & Reconciliation Engine<br/>(Idempotency · Verify · Retry)"]
        JRN[("Transaction Journal & Audit Trail<br/>(PostgreSQL-ready · SQLite dev mode)")]
        EVL["Eval & AI Red-Team Platform"]
    end
    GW["MCP Gateway (FastMCP)<br/>Tools · Resources · Prompts"]
    subgraph CONN["Universal Connector SDK (EnterpriseConnector)"]
        HCM["connectors/oracle_hcm"]
        OIC["connectors/orchestration/oic"]
        SNOW["connectors/servicenow<br/>(2nd Connector)"]
    end

    AI --> GW
    AI --> PL
    GW --> POL
    PL --> SEM
    PL --> REG
    PL --> POL
    POL --> RSK
    RSK --> APP
    APP --> EXE
    EXE --> JRN
    EXE --> CONN
    EVL -.-> PL
    EVL -.-> POL
    HCM --> FUSION["Oracle Fusion HCM / Mock"]
    OIC --> OICCLOUD["Oracle Integration Cloud Gen 3"]
    SNOW --> SNOWSYS["ServiceNow / Local Mock"]
```

### Mandatory Governed Write Path (Non-Negotiable Invariant)
```text
USER / AGENT → INTENT → PLAN → SEMANTIC TOOL DISCOVERY → POLICY EVALUATION
  → RISK CLASSIFICATION → HUMAN APPROVAL (WHEN REQUIRED) → EXECUTION
  → VERIFICATION / RECONCILIATION → AUDIT / TRANSACTION JOURNAL → RESULT
```
**No AI agent or MCP tool may bypass Policy, Risk, or Approval to execute an enterprise write.**

---

## 3. Target Repository Layout (Coexisting With Legacy During Migration)

```text
agentfabric/                          # New vendor-agnostic platform core (zero FastAPI/Oracle imports in domain/)
├── domain/                           # Phase 1: Pure typed domain models (Connector, Tool, ActionPlan, Policy, Transaction, AuditEvent, Tenant, ...)
├── connectors/                       # Phase 2: EnterpriseConnector ABC + registry
│   ├── oracle_hcm/                   # Phase 3: Adapter wrapping existing integration-service OracleHCMClient
│   ├── orchestration/oic/            # Phase 3: OIC Gen 3 execution backend adapter (ORCHESTRATION_MODE=oic)
│   └── servicenow/                   # Phase 14: Second connector proving platform agnosticism (local mock + real REST shape)
├── registry/                         # Phase 4: Capability Registry + API-to-Agent Compiler (OpenAPI / Fusion /describe -> DRAFT capability)
├── semantic/                         # Phase 5: Canonical ontology/, mappings/, validators/
├── governance/                       # Phases 6–8: policy_engine.py, risk_engine.py, approval_engine.py
├── execution/                        # Phase 9: execution_engine.py, reconciliation.py, transaction_journal.py, audit.py
├── storage/                          # Phase 15: Repository interfaces + SQLite dev impl + PostgreSQL/SQLAlchemy + migrations/
├── runtime/                          # Phase 11: ModelProvider (deterministic/OpenAI/Anthropic/local), planner, simulator, shadow, replay
├── observability/                    # OpenTelemetry-compatible tracing (trace_id, span_id, tenant_id, ...)
├── api/                              # Control Plane REST API (/agent/plan, /agent/simulate, /approvals, /transactions, /audit, /capabilities, /tenants, /onboarding)
├── console/                          # Phase 13: FDE Web Console (Dashboard, Tenants, Connectors, Capabilities, Tools, Policies, Approvals, Transactions, Agent Runs, Evals, Audit, Health, Settings)
├── evals/                            # Phase 12: datasets/, runner/, metrics/, reports/ + red_team/
└── tests/                            # Unit, contract, policy, approval, multi-tenant, red-team, reconciliation, MCP tests

# Preserved existing services (kept working throughout migration!)
mock-hcm-api/                         # Offline Oracle Fusion HCM mock (untouched)
integration-service/                  # Reused by connectors/oracle_hcm; kept backward compatible
mcp-server/                           # Phase 10: Thin MCP Gateway delegating into AgentFabric Core (+ resources & prompts)
demo-ui/                              # Legacy single-page demo UI preserved until FDE console supersedes it
oic-artifacts/                        # Preserved OIC lookup CSVs, OpenAPI spec, blueprint
postman/                              # Preserved + expanded collection
```

---

## 4. Files to Preserve vs. Files to Change vs. Files to Add

### Files to Preserve (No Destructive Rewrites)
- `mock-hcm-api/**` — Working offline Fusion mock (`11/11` tests).
- `integration-service/app/hcm_client.py`, `oauth_client.py`, `errors.py`, `logging_config.py`, `mappers.py`, `customer_profile.py` — Wrapped behind `connectors/oracle_hcm/` rather than rewritten.
- `oic-artifacts/**` — Reused by `connectors/orchestration/oic/`.
- `postman/**` — Kept green; extended for `/agent/*`, `/approvals/*`, `/transactions/*`.
- `docs/hcm-business-object-mapping.md`, `docs/oic-implementation-guide.md`, `docs/interview-questions.md` — Preserved as Oracle vertical reference docs.

### Files to Change (Incrementally in Later Phases)
- `mcp-server/app/server.py` (Phase 10): Route tools through AgentFabric Core (`Policy → Risk → Approval → Execution`) and add MCP **resources** & **prompts**.
- `mcp-server/app/config.py` (Phase 10): Point OIC mode cleanly through `connectors/orchestration/oic/` abstraction.
- `integration-service/app/security.py` (Phase 6): Add `tenant_id` to `CallerContext` while staying backward-compatible.
- `pyproject.toml` & `scripts/run-tests.ps1` (Phase 1+): Include `agentfabric/tests` alongside existing 3 suites so all legacy tests stay green every phase.
- `.github/workflows/ci.yml` (Phase 12+): Run AgentFabric tests, red-team evals, and legacy Postman suite.
- `README.md` (Phase 16): Rebrand cleanly to **AgentFabric** with Oracle HCM highlighted as the flagship reference connector.

---

## 5. 16-Phase Incremental Migration Plan

| Phase | Deliverable | Exit Gate |
| --- | --- | --- |
| **1** | `agentfabric/domain/` — Pure typed domain models (Tenant, Agent, Connector, Connection, Capability, Tool, SemanticEntity, Action, ActionPlan, Policy, RiskAssessment, Approval, Execution, Transaction, AuditEvent, EvaluationCase) | Unit tests pass; zero FastAPI/Oracle imports in `domain/` |
| **2** | `agentfabric/connectors/` — `EnterpriseConnector` base interface, `ConnectorRegistry`, normalized request/response envelopes | Contract tests pass against stub connector |
| **3** | `connectors/oracle_hcm/` + `connectors/orchestration/oic/` — Wrap existing `OracleHCMClient` & OIC routing without breaking legacy `integration-service` | Existing 27 tests + new connector contract tests pass |
| **4** | `agentfabric/registry/` — Capability Registry + Tool Registry + prototype **API-to-Agent Compiler** (OpenAPI / Fusion `/describe` → `DRAFT → REVIEW → APPROVED → PUBLISHED`) | Compiler turns real exported OpenAPI JSON into `DRAFT` capabilities |
| **5** | `agentfabric/semantic/` — Canonical ontology (`Employee`, `Assignment`, `Department`, `Manager`, `Leave`, `Goal`, `LearningRecord`, `Document`, `Incident`, `Customer`, `Invoice`), configurable JSON mappings & validators | Mapping round-trip tests pass; zero Oracle field names in core |
| **6** | `agentfabric/governance/policy_engine.py` — Config-driven `ALLOW` / `DENY` / `REQUIRE_APPROVAL`, RBAC+ABAC, **strict `tenant_id` isolation**, untrusted LLM ID protection | Cross-tenant & privilege-escalation tests pass |
| **7** | `agentfabric/governance/risk_engine.py` — Deterministic risk scoring (`LOW`/`MEDIUM`/`HIGH`/`CRITICAL`), ML-ready interface | Risk classification tests pass |
| **8** | `agentfabric/governance/approval_engine.py` — `USER_CONFIRMATION`, `MANAGER_APPROVAL`, `DUAL_APPROVAL`, `ADMIN_APPROVAL`, approve/deny/expire/cancel, blocks expired execution | Expiry & bypass tests pass |
| **9** | `agentfabric/execution/` — Execution Engine, generalized Reconciliation Engine, durable Transaction Journal (`PENDING→...→VERIFIED`), append-only tamper-aware Audit Trail (hash-chained) | Timeout reconciliation, idempotency, & tamper-detection tests pass |
| **10** | `mcp-server/` — Thin MCP Gateway routing through AgentFabric Core + MCP `resources` & `prompts` | MCP protocol tests pass; zero policy bypass possible |
| **11** | `agentfabric/runtime/` — Model-agnostic `AgentRuntime` (`ModelProvider` interfaces: deterministic, OpenAI-compatible, Anthropic-compatible, local), `POST /agent/plan`, `POST /agent/simulate`, Shadow Mode, Action Replay | Plan/Simulate/Shadow/Replay work without any paid LLM key |
| **12** | `agentfabric/evals/` — Expanded eval metrics + **AI Red-Team suite** (prompt injection, ID tampering, cross-tenant, approval bypass, tool confusion, exfiltration) + Security Evaluation Report | `0%` unauthorized execution & `100%` write gating |
| **13** | `agentfabric/console/` + Control Plane API — FDE console (Dashboard, Tenants, Connectors, Capabilities, Tools, Policies, Approvals, Transactions, Agent Runs, Evals, Audit, Health, Settings, guided onboarding, trace viewer) | Console renders live metrics & trace drill-down |
| **14** | `connectors/servicenow/` — Second connector (local mock + real Table API REST shape: `get_incident`, `create_incident`, `update_incident`, `close_incident`) sharing exact same Policy/Risk/Approval/Journal/Audit engines | Same governance pipeline drives both Oracle HCM and ServiceNow |
| **15** | `agentfabric/storage/` — PostgreSQL-ready repository layer + SQL migrations + Redis-ready cache interface + optional Docker Compose (keeping native local SQLite mode working!) | SQLite tests pass; Postgres schema & migrations validated |
| **16** | Flagship **"Prepare everything needed for Rahul's onboarding"** multi-system demo (Oracle HCM + ServiceNow) + full docs suite (`product-strategy.md`, `runbook.md`, etc.) | End-to-end demo verified with full Audit Report |

---

## 6. Risk Areas & Mitigations

| Risk | Impact | Mitigation |
| --- | --- | --- |
| Breaking existing working Oracle/MCP functionality | High | Additive strangler-fig pattern: keep `integration-service/`, `mock-hcm-api/`, and `mcp-server/` running green at every single phase. |
| Scope explosion (16 phases) | High | Implement one phase at a time with strict tests and exit gates; prefer minimal, clean typed modules over speculative abstraction. |
| Fake "live" claims | High | Label ServiceNow mock, OIC backend, and PostgreSQL migrations honestly unless verified against real instances. |
| Cross-tenant data leakage | Critical | Enforce `tenant_id` inside domain/repository & Policy Engine — never rely on UI filtering. |
| Governance bypass via MCP | Critical | Route every MCP write call strictly through `ExecutionEngine`, which verifies a valid `PolicyDecision` + unexpired `Approval`. |
| Local dev friction (no Docker / Python 3.14) | Medium | Keep native Python `.venv` + SQLite mode working everywhere; keep PostgreSQL/Redis/LLM SDKs optional. |
| Audit log tampering | Medium | Hash-chain each `AuditEvent` (`prev_hash` → `event_hash`, SHA-256) so mutation breaks integrity verification. |

---

## 7. Dependencies Strategy
- **Core (already installed, zero new deps needed for Phases 1–12):** Python `3.12+` (`3.14.4`), `pydantic v2`, `fastapi`, `uvicorn`, `httpx`, `mcp`, `PyJWT[crypto]`, `pytest`, `pytest-asyncio`, stdlib `sqlite3`, `hashlib`.
- **Optional (Phases 13–15, never required for core tests):**
  - `psycopg[binary]` / `sqlalchemy` / `alembic` (PostgreSQL production repository + migrations)
  - `redis` (distributed cache / rate-limit / circuit-breaker state)
  - `opentelemetry-api` (already installed transitively via FastAPI!) + optional `opentelemetry-sdk`
  - React/TypeScript + Vite (optional upgraded frontend in Phase 13; lightweight FastAPI-served console can ship first if Node build friction arises, or TypeScript/React directly since Node `v24` is already installed!)
  - OpenAI / Anthropic HTTP adapters implemented with `httpx` so zero heavy vendor SDKs are mandatory.
