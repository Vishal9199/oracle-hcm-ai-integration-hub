# Complete Project Brief — AgentFabric (built on Oracle HCM AI Integration Hub)

> **Purpose of this document:** A self-contained, honest, end-to-end technical brief covering the entire codebase — both the **Oracle HCM AI Integration Hub** foundation (live-connected Oracle Fusion HCM REST + real FastMCP + OIC-style orchestration) and its evolution into **AgentFabric**, a multi-tenant **Enterprise AI Action & Integration Control Plane**. Upload or paste this document into ChatGPT for architecture reviews, interview prep, startup strategy critique, or resume tailoring.
>
> **Security note:** This document intentionally contains **NO** passwords, tokens, secrets, `.env` contents, live pod hostnames, or real employee PII. All employee IDs referenced below (e.g. `100100`, `100010`, `100001`) are synthetic offline mock personas.

---

## 1. Snapshot
- **Flagship Product:** **AgentFabric v2 — Enterprise AI Action & Integration Control Plane**
- **Tagline:** *"Connect. Govern. Approve. Execute. Audit."*
- **First Vertical / Preserved Foundation:** **Oracle HCM AI Integration Hub** (MCP-enabled Oracle HCM integration using enterprise API orchestration)
- **Target Roles:** **Oracle HCM API & MCP Integration Consultant**, **Forward Deployed Engineer (FDE)**, and **Enterprise AI / Agent Platform Architect**
- **GitHub Repository:** `https://github.com/Vishal9199/oracle-hcm-ai-integration-hub` (branch `main`, latest baseline **AgentFabric v2**, `68 / 68` pytest passing)
- **Runtime Model:** **No Docker** — runs natively in a single Python `>=3.12` virtual environment (`.venv`; tested on **Python 3.14.4** on Windows PowerShell 5.1)
- **Latest Verified Test Status:** **68 / 68 pytest PASSED** across 4 suites (`scripts/run-tests.ps1`: `mock-hcm-api`: 11, `integration-service`: 11, `mcp-server`: 5, `agentfabric`: 41)
- **Why It Is Non-Trivial:** It is **not** a chatbot or toy CRUD app. It is a governed, multi-tenant enterprise AI execution platform built via a **strangler-fig** evolution:
  - Preserves the full 3-layer Oracle HCM MCP hub (`:8001`–`:8004`)
  - Adds a connector-agnostic **AgentFabric Control Plane (`:8010`)** where **no AI agent can bypass Policy, Risk, Human Approval, Verification, or Audit** before touching an enterprise system.

---

## 2. Evolution Timeline (Git History)

| Commit | Milestone |
| --- | --- |
| `432f999` | Initial **Oracle HCM AI Integration Hub** (mock HCM API, OIC-style integration service, real FastMCP server, Postman 10-folder suite, OIC artifacts, Mermaid diagrams, docs) |
| `16d4bbb` | GitHub Actions CI + minimal Web Demo UI (`:8004`) |
| `85e9cf1` | Live **Oracle Fusion Cloud HCM** schema alignment (`expand=names,emails,workRelationships.assignments`, `/planBalances`, `/performanceGoals`, `assignedToNumber`, dual-casing mappers) |
| `c6eac70`–`e088104` | Root `.env` resolution, flexible `PersonNumber` regex, mode-aware UI (`ORACLE` / `MOCK`), anonymized live Fusion validation log |
| `54d46d7` | Strict audit hardening & FDE toolkit (pooled `httpx`, jittered backoff, HTTP-date `Retry-After`, circuit breaker, `withdraw_absence` 8th MCP tool, `fde-preflight.py`, `fde-eval.py`, 4-week playbook, ADRs) |
| `5fa3665` | **AgentFabric 16-phase platform** (`domain/`, `connectors/`, `registry/`, `semantic/`, `governance/`, `execution/`, `runtime/`, `evals/`, `storage/`, `observability/`, `api/`, `console/`, ServiceNow 2nd connector, PostgreSQL migration blueprint) |
| `ec99f20` | Wired AgentFabric Control Plane **directly to real Oracle Fusion HCM** (no stub by default when `HCM_MODE=oracle`; stub only when `AGENTFABRIC_USE_STUB=1`) |
| `0943f6a` | Added live `/settings`, durable SQLite hydration on startup, `POST /tenants`, `GET /traces`, `GET /health?deep=true`, Live Action Runner tab |
| `573debc` | Fixed **11 strict-audit bugs**: `Approve → Auto-Execute` resuming exact same `transaction_id`, full SQLite persistence for tenants/capabilities/approvals/pending_actions/evaluations, XSS escaping (`esc()`), `ENVIRONMENT=prod` Bearer JWT enforcement, capability promotion API + UI, live `describe()` |
| `d7d8c7c` | **End-to-end Multi-Tenant Isolation**: per-tenant `af_connections` & `af_policies` SQLite tables, strict `403` fail-closed isolation (`get_tenant_connection`), tenant-scoped traces/runs/approvals/transactions/audit/policies/settings, Console Active Tenant switcher, dedicated multi-tenant isolation test |
| `343f5d0` | Updated master brief (`PROJECT_OVERVIEW_FOR_CHATGPT.md`) |
| **AgentFabric v2 (Identity & Governance)** | **ADR-002** (`docs/adr/ADR-002-tenant-user-identity-model.md`) + `User`/`Role`/`Group`/`ManagerRelationship`/`AgentIdentity`/`ServiceIdentity`/`IdentityContext` domain, provider-agnostic `GenericOIDCProvider` (Entra ID / Okta / OCI IAM / Auth0) + dev-only `LocalDemoAuthProvider` blocked in `prod`, tenant-scoped SQLite identity tables + `002_identity_rls.sql` (PostgreSQL RLS), cycle-safe `ManagerGraph`, 5-layer `AuthorizationEngine`, `PlanValidator`, `ApprovalEngine` Separation of Duties (`requester != approver`), `/auth/demo-session`, `/me`, `/tenant/users`, `/tenant/org-hierarchy`, `/employee/dashboard`, `/manager/dashboard`, `/agent/review`, 5-tier `DataClassification` redaction, `SecretProvider` ABC, Role-Aware Console Portal, and `docs/production-readiness.md` (**68 / 68 tests passing**) |

---

## 3. Target Architecture & Request Flow

```text
User / Copilot / FDE Operator / Browser Console (:8010/console) / MCP Client (:8003)
   │
   ▼
┌──────────────────────────────────────────────────────────────────────┐
│  AgentFabric Control Plane (:8010, version 1.2.0-multitenant)        │
│  ──────────────────────────────────────────────────────────────────  │
│  1. Tenant Context & Auth   (tenant_id isolation; prod Bearer check) │
│  2. Action Planner          (/agent/plan — never executes writes)    │
│  3. Simulator / Shadow Mode (/agent/simulate, SHADOW vs LIVE)        │
│  4. Capability & Tool Reg.  (DRAFT → REVIEW → APPROVED → PUBLISHED)  │
│  5. Semantic Layer          (11-entity canonical enterprise ontology)│
│  6. Policy Engine           (ALLOW / DENY / REQUIRE_APPROVAL)        │
│  7. Risk Engine             (LOW / MEDIUM / HIGH / CRITICAL score)   │
│  8. Approval Engine         (USER / MANAGER / DUAL / ADMIN; expiry)  │
│  9. Execution Engine        (idempotency, retry, circuit breaker)    │
│ 10. Reconciliation Engine   (timeout -> verify() before any retry)   │
│ 11. Transaction Journal     (PENDING → APPROVAL_REQUIRED →           │
│                              SUCCEEDED / VERIFIED / CANCELLED)       │
│ 12. Audit Trail             (append-oriented SHA-256 hash chain)     │
│ 13. Eval & Red-Team Engine  (7 metrics + 9 adversarial attack tests) │
│ 14. Observability           (OpenTelemetry-compatible trace spans)   │
└────────────────────────────────┬─────────────────────────────────────┘
                                 │
                    Universal Connector SDK (EnterpriseConnector ABC)
                                 │
          ┌──────────────────────┼───────────────────────┐
          ▼                      ▼                       ▼
   Oracle HCM Connector    OIC Gen 3 Connector    ServiceNow Connector
   (real Fusion client     (orchestration mode    (2nd connector;
    OR offline mock :8001)  routing blueprint)     local mock proving
                                                   platform generality)
```

### Preserved Legacy 3-Layer Stack (Still Fully Working)
```text
Demo UI (:8004) / CLI Demo / Postman
   → MCP Server (:8003, Official FastMCP: Streamable HTTP /mcp/ + --stdio, 8 tools)
      → ORCHESTRATION_MODE=local → Integration Service (:8002, OIC-style reference)
      → ORCHESTRATION_MODE=oic   → Live OIC Gen 3 REST Trigger URLs
         → HCM_MODE=oracle       → Real Oracle Fusion Cloud HCM REST API
         → HCM_MODE=mock         → Offline Mock HCM API (:8001, SQLite, 120 workers)
```

### Runtime Environment Switches (`.env`, zero code changes)
| Env Variable | Options | Behavior |
| --- | --- | --- |
| `HCM_MODE` | `oracle` \| `mock` | Switches both AgentFabric and legacy services between real Oracle Fusion Cloud HCM and offline SQLite mock |
| `ORCHESTRATION_MODE` | `local` \| `oic` | Routes MCP calls to local `integration-service` or live OIC Gen 3 Trigger URLs |
| `ORACLE_AUTH_MODE` | `oauth_jwt_assertion` \| `oauth_client_credentials` \| `basic` | Real Oracle IAM/IDCS OAuth 2.0 RS256 JWT User Assertion (prod recommended), Client Credentials, or Basic Auth (non-prod dev testing) |
| `ENVIRONMENT` | `dev` \| `staging` \| `prod` | When `prod`, enforces Bearer JWT check on mutating Control Plane endpoints and refuses default dev `APP_JWT_SECRET` |
| `AGENTFABRIC_USE_STUB` | `1` \| unset | Used **only** by unit tests to bypass live network calls; real Control Plane connects directly to live Oracle Fusion when `HCM_MODE=oracle` |

---

## 4. Honest Matrix: Real vs. Reference vs. Offline Mock

| Component | Classification | Exact Status |
| --- | --- | --- |
| **Oracle HCM Connector (`agentfabric/connectors/oracle_hcm/`) + `OracleHCMClient`** | **Real REST Client (Live-Verified Read-Only)** | Supports `REST-Framework-Version: 4`, `Effective-Of`, `onlyData=true`, nested `expand=names,emails,workRelationships.assignments`, `/planBalances`, `/performanceGoals`, `assignedToNumber`, RFC-7807 `o:errorDetails`, live `describe()` |
| **AgentFabric Governance & Execution Core (`governance/`, `execution/`)** | **Real Working Engine (SQLite-Persisted)** | Deterministic Policy Engine, Risk Engine, Approval Engine with expiry & `Approve → Auto-Execute` same-transaction resume, Transaction Journal, Timeout Reconciliation, SHA-256 tamper-aware Audit Chain |
| **Multi-Tenant Isolation (`agentfabric/api/main.py`, `sqlite_store.py`, `console/`)** | **Real App-Layer Multi-Tenancy** | Per-tenant `tenant_connections` & `policies` persisted in SQLite (`af_connections`, `af_policies`); missing tenant connection fails closed with **`403`**; tenant-scoped approvals, transactions, traces, runs, audit views, and Console switcher |
| **MCP Server (`mcp-server/`)** | **Real Protocol** | Official `mcp` Python SDK (`FastMCP`), real JSON-RPC `tools/list` & `tools/call` over Streamable HTTP (`/mcp/`) and `--stdio` (8 fine-grained tools) |
| **OAuth 2.0 Client (`integration-service/app/oauth_client.py`)** | **Real Protocol Client** | RS256 JWT User Assertion (`jwt-bearer`), `client_credentials` with 60s pre-expiry cache, and Basic Auth fallback (used in dev testing) |
| **API-to-Agent Compiler (`agentfabric/registry/api_compiler.py`)** | **Real Working Prototype** | Compiles exported real OpenAPI 3.0 spec into machine-readable `DRAFT` Capability Definitions (cannot auto-publish to `PROD`) |
| **Eval & AI Red-Team Suite (`agentfabric/evals/`)** | **Real Automated Suite** | 7 quantitative metrics + 9 adversarial attacks (prompt injection, privilege escalation, employee ID tampering, cross-tenant access, approval bypass, data exfiltration, etc.) |
| **FDE Console (`agentfabric/console/index.html`)** | **Real Single-File Web UI** | 13+ operational views (Dashboard, Tenants, Connectors, Capabilities, Tools, Policies, Approvals, Transactions, Live Action Runner, Agent Runs, Evaluations, Traces, Audit, Health, Settings) with XSS escaping (`esc()`) and live Active Tenant switcher |
| **ServiceNow Connector (`agentfabric/connectors/servicenow/`)** | **Local Mock (Real Interface)** | Implements full `EnterpriseConnector` ABC & canonical semantic mapping to prove AgentFabric is connector-agnostic; no live ServiceNow tenant connected |
| **OIC Gen 3 Connector (`agentfabric/connectors/orchestration/oic/`) & `ORCHESTRATION_MODE=oic`** | **Unit-Tested Blueprint / Client** | Routes to OIC Gen 3 REST Trigger URLs; local `integration-service` mirrors OIC patterns (Trigger, Invoke, XSLT Mapper, Scope/Fault, Business Identifiers). **No live OIC tenant tested.** |
| **Mock HCM API (`mock-hcm-api/`)** | **Offline Mock** | FastAPI + SQLite, 120 seeded workers, date-effective rows, fault injection (`timeout`, `500`, `503`, `429`, `invalid-data`), mock `/oauth/token` |
| **PostgreSQL Migration (`001_initial_postgres.sql`) & Cache ABC** | **Production-Ready Blueprint** | SQL migration schema + Redis-ready cache interface written; active local runtime uses SQLite (`agentfabric_control_plane.db`) |
| **LLM Provider Adapters (`agentfabric/runtime/providers.py`)** | **Deterministic Mode Active** | Interfaces for OpenAI-compatible, Anthropic-compatible, and local models exist; platform runs cleanly in deterministic mode without any paid LLM key |
| **Postman Collection (`postman/`)** | **Real Automated Suite** | 10 folders, 22 requests, 22 JS test scripts, 42 assertions (verified via Newman) |
| **GitHub Actions CI (`.github/workflows/ci.yml`)** | **Real Pipeline** | Runs preflight, eval harness, pytest suites, boots legacy services, runs CLI demo + Newman on push/PR |

---

## 5. Complete Repository Structure

```text
Oracle HCM AI Integration Hub/
├── PROJECT_OVERVIEW_FOR_CHATGPT.md     # This master brief
├── README.md                           # Portfolio README, CI badge, JD mapping, Known Limitations
├── .env.example                        # Safe env template (zero secrets)
├── .gitignore                          # Ignores .env, *.pem, *.key, *.db, .venv, logs
├── pyproject.toml                      # Shared pytest config (asyncio_mode=auto)
├── .github/workflows/ci.yml            # GitHub Actions CI pipeline
├── config/customer-profile.example.json# Zero-code FDE customer profile template
│
├── agentfabric/                        # ★ FLAGSHIP CONTROL PLANE (Port 8010)
│   ├── domain/                         # Pure typed domain models (zero FastAPI/vendor imports)
│   │   └── (enums.py, identity.py, connector.py, governance.py, execution.py)
│   ├── connectors/                     # Universal Connector SDK
│   │   ├── base.py, registry.py
│   │   ├── oracle_hcm/adapter.py       # Real Fusion / Mock adapter (lowerCamelCase POST, describe)
│   │   ├── orchestration/oic/adapter.py# OIC Gen 3 backend connector
│   │   └── servicenow/adapter.py       # 2nd connector (mock) proving platform generality
│   ├── registry/                       # Capability lifecycle, Tool Registry & API-to-Agent Compiler
│   │   └── (capability_registry.py, tool_registry.py, api_compiler.py)
│   ├── semantic/                       # Canonical 11-entity Enterprise Ontology
│   │   ├── ontology/entities.py
│   │   ├── mappings/ (mapper.py, oracle_hcm.json, servicenow.json)
│   │   └── validators/validator.py
│   ├── governance/                     # Policy, Risk & Approval Engines
│   │   └── (policy_engine.py, risk_engine.py, approval_engine.py)
│   ├── execution/                      # Execution, Reconciliation, Journal & Audit Trail
│   │   └── (execution_engine.py, reconciliation.py, transaction_journal.py, audit.py)
│   ├── runtime/                        # Model-independent Planner, Providers & Simulator
│   │   └── (planner.py, providers.py, simulator.py)
│   ├── evals/                          # Tool Selection Metrics & AI Red-Team Suite
│   │   └── (metrics.py, red_team.py)
│   ├── observability/tracing.py        # OpenTelemetry-compatible span/trace collector
│   ├── storage/                        # Durable Persistence
│   │   ├── sqlite_store.py             # SQLite tables incl. af_connections, af_policies
│   │   ├── cache.py                    # Redis-ready cache abstraction
│   │   └── migrations/001_initial_postgres.sql
│   ├── api/main.py                     # FastAPI Control Plane API (v1.2.0-multitenant)
│   ├── console/index.html              # Multi-tenant FDE Web Console
│   └── tests/                          # 21 pytest tests across 7 files
│       ├── test_domain.py
│       ├── test_connectors.py
│       ├── test_registry_and_semantic.py
│       ├── test_governance_and_execution.py
│       ├── test_runtime_and_evals.py
│       ├── test_platform_e2e.py
│       └── test_multitenant_isolation.py
│
├── mock-hcm-api/                       # Port 8001 — Offline Mock Oracle HCM REST API (11 tests)
├── integration-service/                # Port 8002 — OIC-style Orchestration + Fusion Client (11 tests)
├── mcp-server/                         # Port 8003 — Official FastMCP Server, 8 tools (5 tests)
├── demo-ui/app.py                      # Port 8004 — Mode-aware Web Demo UI (no paid LLM key)
├── oic-artifacts/                      # OIC blueprint, DVM CSV lookups, exported OpenAPI 3.0
├── postman/                            # 10-folder Postman collection + dev environment
├── architecture/                       # Mermaid architecture & 6 sequence diagrams
├── docs/                               # 19 technical, strategy & interview docs
│   ├── adr/ADR-001-transform-to-agentfabric.md
│   ├── product-architecture.md, product-strategy.md, runbook.md
│   ├── api-specification.md, hcm-business-object-mapping.md, mcp-tool-design.md
│   ├── oic-implementation-guide.md, fde-deployment-playbook.md, architecture-decisions.md
│   ├── error-handling.md, security.md, deployment.md, troubleshooting.md
│   ├── sit-test-cases.md (22 cases), uat-scenarios.md (10 scenarios)
│   └── demo-script.md, interview-questions.md (55 Q&As), resume-project.md
└── scripts/
    ├── run-local.ps1, run-local.sh     # Native launchers
    ├── run-tests.ps1                   # Single command running all 4 pytest suites (48 tests)
    ├── seed-data.py                    # Seeds 120 offline mock workers
    ├── validate-oracle-endpoints.py    # Fusion /describe validator
    ├── chat-demo.py                    # No-API-key MCP CLI demo
    ├── demo-onboarding.py              # Multi-system onboarding demo ("Rahul's onboarding")
    ├── fde-preflight.py                # Pre-Flight Readiness Doctor (--check-live)
    └── fde-eval.py                     # AI/MCP Eval Harness
```

---

## 6. Deep Dive: AgentFabric Control Plane (`:8010`)

### Multi-Tenant Isolation Model (Added in `d7d8c7c`)
- **Isolated per-tenant connections:** `tenant_connections: dict[str, dict[str, Connection]]` stored in SQLite table `af_connections`. If tenant `beta-corp` attempts to execute a tool without configuring its own connection for that connector, `get_tenant_connection()` fails closed with **`403`** — it **never** falls back to `acme`'s credentials or backend.
- **Isolated per-tenant policies & settings:** Stored in `af_policies` and `af_tenants` (`LIVE` vs `SHADOW` mode, environment `DEV`/`SIT`/`UAT`/`PROD` are independent per tenant).
- **Scoped read & action endpoints:** `?tenant_id=` scopes `/health`, `/dashboard`, `/connectors`, `/policies`, `/approvals`, `/transactions`, `/traces`, `/agent/runs`, `/audit`, and `/settings`. Cross-tenant approval attempts (e.g. `beta-corp` trying to approve `acme`'s `approval_id`) are rejected with **`400`**.
- **Console Tenant Switcher:** Top-right dropdown lists all persisted tenants, reloads every tab under the active tenant context, and exposes a per-tenant **Configure Connection** form in the **Connectors** tab.

### Core Execution, Approval & Audit Lifecycle
1. **`POST /agent/plan`** — Parses natural-language intent into a multi-step `ActionPlan` without executing any write.
2. **`POST /agent/simulate`** — Dry-run preview showing target systems, tools, inputs, risk, policy decisions, side effects, and approval requirements.
3. **`POST /agent/execute`** — Runs the full governed pipeline:
   - Tenant connection lookup (`403` if missing) → Tool lookup (must be `PUBLISHED`)
   - Policy evaluation (`ALLOW` / `DENY` / `REQUIRE_APPROVAL`; employee ID tampering & cross-tenant access blocked **before** calling any backend)
   - Risk scoring (`LOW` / `MEDIUM` / `HIGH` / `CRITICAL`)
   - If write requires approval: stores pending action in SQLite, creates `Approval` record with expiration, records transaction as `APPROVAL_REQUIRED`, returns `approval_id` and `transaction_id`
   - If `SHADOW` mode: records planned action without mutating the target system
4. **`POST /approvals/{approval_id}/approve`** (with `auto_execute=true` default) — Marks approval granted, loads persisted pending action, and **resumes execution under the exact same `transaction_id`** (`resume_transaction_id`). Supports `/deny`, `/cancel` (sets tx to `CANCELLED`), and `/expire` (plus auto-expiring overdue approvals on read).
5. **Reconciliation on Timeout:** On uncertain `POST` outcome, **never blindly retries** — runs `connector.verify()` first. Marks `VERIFIED` if found, retries only when safe, else `RECONCILIATION_REQUIRED`.
6. **SHA-256 Hash-Chained Audit Trail:** Every event links `prev_hash → event_hash`, persisted to SQLite and verified via `GET /audit/verify`.

### Key Control Plane Endpoints (`:8010`)
- `GET /console` — Multi-tenant FDE Operations Console
- `GET /health?deep=true&tenant_id=...` — Health, active mode, audit integrity, optional live connector health check
- `GET /dashboard?tenant_id=...` — Tenant KPIs (connected systems, published tools, pending approvals, failed tx, policy denials)
- `GET /tenants`, `POST /tenants` — List/create tenants (auto-provisions default policy, persisted to SQLite)
- `GET /tenants/{id}/connections`, `POST /tenants/{id}/connections` — Manage tenant-isolated connector bindings
- `GET /connectors?tenant_id=...` — List connectors with per-tenant configured status & base URL
- `GET /capabilities`, `POST /capabilities/{id}/transition` — Enforce lifecycle (`DRAFT → REVIEW → APPROVED → PUBLISHED → DISABLED`)
- `GET /tools`, `GET /policies?tenant_id=...`, `GET /settings?tenant_id=...`, `PATCH /settings`
- `GET /approvals?tenant_id=...`, `POST /approvals/{id}/{approve|deny|cancel}`, `POST /approvals/expire`
- `GET /transactions?tenant_id=...`, `GET /traces?tenant_id=...`, `GET /agent/runs?tenant_id=...`
- `GET /audit?tenant_id=...`, `GET /audit/verify`
- `POST /agent/plan`, `POST /agent/simulate`, `POST /agent/execute`
- `GET /evaluations`, `POST /evaluations/run`, `POST /evaluations/red-team`
- `POST /demo/onboarding` — Multi-system onboarding workflow ("Prepare everything needed for Rahul's onboarding": Oracle HCM read + ServiceNow write gated by approval + resume + SHA-256 audit check)

---

## 7. Deep Dive: Preserved Oracle HCM Integration Hub (`:8001`–`:8004`)

- **Mock Oracle HCM API (`:8001`):** Base path `/hcmRestApi/resources/11.13.18.05/`. 120 seeded workers (`100001` admin, `100010` manager, `100100` employee with date-effective transfer from **Finance** in 2026 to **IT** in 2027). Supports `GET`/`POST`/`PATCH`, `q=`, `limit`/`offset`, `expand=`, `Effective-Of` header, `/oauth/token`, and `/mock/failure-mode`.
- **Integration Service (`:8002`):** OIC-style APIs (`employee-profile`, `employee-assignment`, `employee-leave`, `leave-request`, `absences/{id}/withdraw`, `employee-goals`, `employee-learning`, `employee-documents`, `workers/summary`). Features pooled async `httpx`, full-jitter retry (`429`/`503` only), RFC 7231 `Retry-After` HTTP-date parsing, circuit breaker (`closed → open → half-open`), deterministic idempotency (`LEAVE-{personNumber}-{YYYYMMDD}-{YYYYMMDD}`), `POST` timeout reconciliation, RFC-7807 `o:errorDetails` parsing, two-boundary AuthN (`401`) / AuthZ (`403`), PII-redacted JSON logging, and zero-code customer profiles.
- **Official MCP Server (`:8003`):** `FastMCP` over Streamable HTTP (`/mcp/`) + `--stdio`. Exposes **8 fine-grained tools**: `get_employee_profile`, `get_employee_assignment`, `get_employee_leave_information`, `create_employee_absence` (write, requires `confirmed=true`), `withdraw_employee_absence` (write, `PATCH`), `get_employee_goals`, `get_employee_learning_records`, `get_employee_documents`. Implements **3-layer semantic mapping** (`Oracle HCM → Integration Canonical → MCP Semantic`).
- **Demo UI (`:8004`) & CLI (`scripts/chat-demo.py`):** No-API-key natural-language clients talking over real `mcp.ClientSession`.

### OIC Gen 3 Mapping (`docs/oic-implementation-guide.md`)
| Local Reference Component | Real Oracle Integration Cloud (Gen 3) Equivalent |
| --- | --- |
| FastAPI Trigger (`/integrations/...`) | REST Adapter Trigger (import `oic-artifacts/openapi/integration-service.openapi.json`) |
| `OracleHCMClient` (`httpx`) | REST Adapter Invoke or Oracle HCM Cloud Adapter |
| `mappers.py` (Pydantic) | OIC Data Mapper (XSLT) |
| Retry + backoff + circuit breaker | Scope + Fault Handler + Bounded Retry Loop |
| `X-Correlation-Id` | Business Identifiers (Observability Tracking) |
| `HCM_ABSENCE_TYPE_MAP.csv` | OIC Lookup (DVM) |
| Paginated traversal | `While` Loop (`hasMore = true`) |
| Bulk file sync (future) | FTP Adapter + Stage File |

---

## 8. Real-World Bugs Caught & Fixed (Strong Interview Stories)

1. **Live Oracle Fusion Schema Discovery:** On a real non-prod Fusion dev pod, `/workRelationships`, `/absenceBalances`, and `/goals` returned **`404`**. Real `200 OK` endpoints are `workers` (with `expand=names,emails,workRelationships.assignments`), `emps`, `absences`, **`planBalances`**, **`performanceGoals`**, `goalPlans`, `learnerLearningRecords`, and `documentRecords`. Also discovered mixed casing (`PascalCase` vs `lowerCamelCase`) and dict-wrapped child arrays under `onlyData=true` → fixed via `_extract_items()`.
2. **Working-Directory `.env` Resolution:** Starting `uvicorn` from a service subdir missed the root `.env` and caused `401 INT-AUTH-003` mismatches. Fixed all 3 `config.py` files to resolve `Path(__file__).resolve().parents[2] / ".env"`.
3. **Flexible `PersonNumber` Parsing & Eval-Caught Write-Gate Bug:** `scripts/fde-eval.py` caught `"Apply annual leave..."` falling through to a read-only tool (`83.3%` accuracy, `0%` write gate). Fixed regex priority and arbitrary ID matching (ignoring ISO date years) → **`12/12 (100%)` accuracy, `2/2 (100%)` write gate**.
4. **11 Strict-Audit Bugs Fixed in AgentFabric (`573debc`):**
   - Approving a request previously didn't automatically execute or preserve the original transaction → wired `Approve → Auto-Execute` with `resume_transaction_id` so the exact same `transaction_id` moves `APPROVAL_REQUIRED → APPROVED → SUCCEEDED/VERIFIED`.
   - Deny/Cancel now transitions transactions to `CANCELLED`; overdue approvals auto-expire on read.
   - Closed SQLite hydration gaps across tenants, capabilities, approvals, pending actions, and evaluations (so restarts don't lose state).
   - Fixed `OracleHCMConnector.create_leave()` to send lowerCamelCase payloads in `oracle` mode and wired `describe()` to a live call.
   - Escaped all Console HTML rendering (`esc()`) against stored XSS, added `ENVIRONMENT=prod` Bearer JWT checks on mutating endpoints, and added capability promotion API + UI buttons.
5. **Preventing Cross-Tenant Connection Fallback (`d7d8c7c`):** Previously all tenants shared one global `connections` dict (a new tenant could silently hit `acme`'s Oracle backend). Replaced with `tenant_connections` and fail-closed `403` enforcement backed by `test_multitenant_isolation.py`.

---

## 9. Verified Test & Execution Evidence

- **All 4 Pytest Suites (`scripts/run-tests.ps1`): `48 / 48 PASSED`**
  - `mock-hcm-api`: **11 passed** (health, OAuth2, 401, 120-worker pagination, date-effective 2026/2027 + `Effective-Of`, idempotency + 409 overlap, `PATCH`, faults `503`/`500`/`429`/`invalid-data`)
  - `integration-service`: **11 passed** (RFC-7807 `o:errorDetails`, AuthN `401` vs AuthZ `403`, manager scope, `503`/`429` retry + no retry on `400`, `POST` timeout reconcile found & `504` not-found, pagination truncation, leave 2-step gate, real Fusion nested `expand` + lowerCamelCase POST, circuit breaker, `Retry-After` HTTP-date parser, withdraw `PATCH`)
  - `mcp-server`: **5 passed** (tool discovery, semantic mapping, dual `local`/`oic` routing, error wrapping, `withdraw_employee_absence`)
  - `agentfabric`: **21 passed** (domain purity with zero framework/vendor imports, hash-chain tamper detection, connector registry, OIC adapter, ServiceNow 2nd connector lifecycle, capability lifecycle guard, OpenAPI-to-DRAFT compiler, semantic layer + PII redaction, cross-tenant & employee ID tampering denial, expired approval blocking, timeout reconciliation, shadow mode + dual approval, deterministic multi-system planner, eval metrics + 9-attack red-team suite, SQLite store + cache, Control Plane E2E + Rahul onboarding demo, **strict multi-tenant isolation test**)
- **Existing DB Hydration Smoke Check (`agentfabric_control_plane.db`):** Auto-created `af_connections` and `af_policies`, hydrated `['acme', 'beta-corp', 'northstar']` with isolated connections; `/tenants`, `/tenants/acme/connections`, `/connectors?tenant_id=acme`, `/dashboard?tenant_id=acme`, `/policies?tenant_id=acme` all returned `200`.
- **Postman / Newman (10 folders):** **22 / 22 requests, 22 / 22 scripts, 42 / 42 assertions PASSED** *(updated `toolCount` assertion to `>= 7` after adding the 8th tool `withdraw_employee_absence`)*.
- **FDE Pre-Flight Doctor (`--check-live`):** **`0 FAIL, 4 WARN`** (`live Fusion /workers/describe → HTTP 200 OK`; warnings are expected dev Basic Auth + active local ports).
- **FDE AI/MCP Eval Harness:** **`12 / 12 (100.0%)` accuracy**, **`2 / 2 (100.0%)` write confirmation gate**.
- **Live Oracle Fusion Cloud HCM Read-Only Validation:** `8 / 8` `/describe` endpoints `OK`, `5 / 5` live orchestration flows `OK`, live MCP Streamable HTTP read + `confirmed=false` preview `OK`, and live AgentFabric Control Plane verified (`ALLOW` read succeeded, `DENY` cross-employee blocked before Fusion, `REQUIRE_APPROVAL` write stopped before Fusion, SHA-256 audit chain verified). **Zero writes were executed on the live Fusion pod.**

---

## 10. Honest Production Gaps (Never Overclaim!)
See the full status matrix in `docs/production-readiness.md` (`Implemented` / `Prototype` / `Blueprint` / `Not tested`):
1. **Live Enterprise IdP Not Yet Connected:** `GenericOIDCProvider` (RS256/JWKS, Entra/Okta/OCI IAM/Auth0 presets) is unit-tested, while local dev uses `LocalDemoAuthProvider` (blocked in `ENVIRONMENT=prod`). Some legacy v1 endpoints still accept optional dev context when no Bearer token is provided.
2. **Per-Tenant Secret Vault Blueprints:** `SecretProvider` ABC + `LocalEnvironmentSecretProvider` work locally; `AzureKeyVaultProvider` / `AWSSecretsManagerProvider` / `OCIVaultProvider` intentionally raise `NotImplementedError` until wired to live Vault SDKs.
3. **Database-Level Isolation Blueprint:** Active local store is SQLite with composite `(tenant_id, ...)` PKs and app-layer filtering. Production SaaS requires live PostgreSQL executing `001_initial_postgres.sql` + `002_identity_rls.sql` (**Row-Level Security**).
4. **Per-Tenant Audit Chains:** The SHA-256 hash chain is currently verified globally across all tenants; production SaaS should split into independent per-tenant chains exported to immutable WORM storage.
5. **Untested Live External Systems:** Live **ServiceNow**, live **OIC Gen 3** (`ORCHESTRATION_MODE=oic`), live **PostgreSQL**, live **Redis**, and live **Fusion `POST /absences` (`confirmed=true`)** (mandatory DFF/reason codes vary per tenant) have **not** yet been executed against real instances.
6. **Auth & Platform Hardening for Prod:** Dev pod testing used **Basic Auth** by explicit choice; production requires OAuth 2.0 (`oauth_jwt_assertion`), secret rotation, API Gateway rate limiting, mTLS, HA/backups/DR, and migrating the single-file Console to a React/TypeScript SPA with PKCE.
7. **README Screenshots:** Image placeholders (`docs/images/*.png`) are still ready to capture.

---

## 11. Suggested Prompts to Paste Into ChatGPT With This Doc
- *"Act as a strict principal architect reviewing AgentFabric. Challenge my multi-tenant isolation, approval-resume flow, and SQLite→PostgreSQL migration path based on Sections 6 and 10."*
- *"Act as a hiring panel for an Oracle HCM API & MCP Integration Consultant + FDE role. Ask me 10 tough scenario questions using Sections 7–8 and grade each answer."*
- *"Turn the real bugs in Section 8 (live Fusion schema mismatch, eval-caught write gate bug, and the 11 strict-audit fixes) into 4 crisp STAR-method interview stories."*
- *"Evaluate `AgentFabric` as a B2B SaaS startup idea. Based on what is actually built vs. Section 10 gaps, what should my first paid pilot offer and ICP be?"*
- *"Rewrite my resume bullets, LinkedIn summary, and 60-second pitch strictly without exaggerating anything in Section 10."*
