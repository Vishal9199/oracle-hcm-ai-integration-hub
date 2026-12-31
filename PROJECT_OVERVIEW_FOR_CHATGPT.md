# Complete Project Brief — Oracle HCM AI Integration Hub

> **Purpose of this document:** A self-contained, honest, end-to-end technical brief covering every layer, file, design decision, real-world Oracle Fusion discovery, test result, FDE tool, and known limitation of **Oracle HCM AI Integration Hub**. Paste or upload this file directly into ChatGPT for interview prep, mock interviews, resume tailoring, or architecture review.
>
> **Security note:** This document intentionally contains **NO** passwords, tokens, secrets, `.env` contents, live pod hostnames, or real employee PII. All employee IDs referenced below (e.g. `100100`, `100010`, `100001`) are synthetic offline mock personas.

---

## 1. Snapshot
- **Project Name:** Oracle HCM AI Integration Hub
- **Subtitle:** MCP-enabled Oracle HCM integration using enterprise API orchestration
- **Target Roles:** **Oracle HCM API & MCP Integration Consultant** and **Forward Deployed Engineer (FDE)**
- **GitHub Repository:** `https://github.com/Vishal9199/oracle-hcm-ai-integration-hub` (branch `main`, latest commit `54d46d7`)
- **Runtime Model:** **No Docker** — runs natively in a single Python `>=3.12` virtual environment (`.venv`; tested on **Python 3.14.4** on Windows)
- **What Makes It Non-Trivial:** It is **not** a toy `Frontend → FastAPI → DB` CRUD app. It implements an enterprise three-layer integration architecture with dual live/mock switching, real official MCP protocol (`FastMCP`), OIC-style orchestration, real Oracle Fusion Cloud HCM REST schema alignment, resilience patterns, security boundaries, Postman automation, CI, and an FDE customer-onboarding toolkit.

---

## 2. Target Architecture & Dual Runtime Modes

```text
AI User / Browser Demo UI (:8004) / CLI Demo / Postman / SIT Runner
   │
   ▼
AI Agent / MCP Client
   │  (Real MCP Protocol: JSON-RPC over Streamable HTTP /mcp/ or stdio)
   ▼
MCP Server (:8003) — Official mcp Python SDK (FastMCP)
   │  8 fine-grained business tools + Semantic Mapping + Structured JSON logs
   ▼
Orchestration Layer  [ORCHESTRATION_MODE = local | oic]
   ├── local → Enterprise Integration Service (:8002)  [OIC-style reference layer]
   └── oic   → Live Oracle Integration Cloud (OIC Gen 3) REST Triggers
   │
   ▼
Oracle Fusion HCM Layer  [HCM_MODE = oracle | mock]
   ├── oracle → Real Oracle Fusion Cloud HCM (/hcmRestApi/resources/11.13.18.05/*)
   │            with OAuth 2.0 (JWT User Assertion / Client Credentials) or Basic Auth (dev)
   └── mock   → Offline Mock HCM API (:8001, SQLite, 120 workers, fault injection)
```

### Dual-Mode Switches (in `.env`, zero code changes needed)
| Env Variable | Options | Behavior |
| --- | --- | --- |
| `HCM_MODE` | `oracle` \| `mock` | Switch between a real Oracle Fusion Cloud HCM pod and the offline SQLite mock API |
| `ORCHESTRATION_MODE` | `local` \| `oic` | Switch MCP Server routing between local `integration-service` and live OIC Gen 3 REST Trigger URLs |
| `ORACLE_AUTH_MODE` | `oauth_jwt_assertion` \| `oauth_client_credentials` \| `basic` | Choose real Oracle IAM/IDCS OAuth 2.0 RS256 JWT User Assertion (recommended for prod), Client Credentials, or Basic Auth (non-prod dev checks only) |
| `ENVIRONMENT` | `dev` \| `staging` \| `prod` | When `prod`, `validate_production_safety()` refuses to start with default dev `APP_JWT_SECRET` |

---

## 3. Honest Matrix: Real vs. Reference vs. Offline Mock

| Component | Classification | Exact Detail |
| --- | --- | --- |
| **MCP Server (`mcp-server/`)** | **Real Protocol** | Official `mcp` Python SDK (`FastMCP`), real JSON-RPC `tools/list` and `tools/call` over **Streamable HTTP (`/mcp/`)** and **`--stdio`** |
| **Oracle Fusion HCM Adapter (`integration-service/app/hcm_client.py`)** | **Real REST Client (Live-Verified Read-Only)** | Supports `REST-Framework-Version: 4`, `Effective-Of`, `onlyData=true`, nested `expand=names,emails,workRelationships.assignments`, `/planBalances`, `/performanceGoals`, `assignedToNumber`, RFC-7807 `o:errorDetails` parsing, and `/describe` validator |
| **OAuth 2.0 Client (`integration-service/app/oauth_client.py`)** | **Real Protocol Client** | Implements RS256 JWT User Assertion (`urn:ietf:params:oauth:grant-type:jwt-bearer`), `client_credentials` with 60s pre-expiry cache, and Basic Auth fallback (used in dev testing) |
| **OIC Routing (`mcp-server/app/client.py`)** | **Real HTTP Client (Unit-Tested)** | Routes directly to `/ic/api/integration/v1/flows/rest/...` URLs when `ORCHESTRATION_MODE=oic` (not yet executed against a live OIC tenant) |
| **Local Integration Service (`integration-service/`)** | **Reference Implementation** | Python/FastAPI mirroring OIC Gen 3 patterns (Trigger, Invoke, Mapper, Scope/Fault Handling, Retry, Business Identifiers). **Explicitly NOT Oracle Integration Cloud itself.** |
| **Mock HCM API (`mock-hcm-api/`)** | **Offline Mock** | Behaviorally representative local FastAPI + SQLite API for dev/SIT without a live pod (120 seeded workers, date-effective rows, fault injection, mock OAuth2 `/oauth/token`) |
| **Postman Collection (`postman/`)** | **Real Automated Suite** | 10 folders, 22 requests, 22 JS test scripts, 42 assertions (verified via Newman) |
| **GitHub Actions CI (`.github/workflows/ci.yml`)** | **Real Pipeline** | Runs FDE preflight, FDE eval harness, all 3 pytest suites, boots all 3 services, runs CLI demo + Newman on push/PR to `main` |

---

## 4. Complete Repository Structure

```text
Oracle HCM AI Integration Hub/
├── PROJECT_OVERVIEW_FOR_CHATGPT.md   # This master brief
├── README.md                         # Portfolio README, CI badge, JD mapping, Known Limitations
├── .env.example                      # Safe env template (zero secrets)
├── .gitignore                        # Ignores .env, *.pem, *.key, *.db, .venv, logs
├── pyproject.toml                    # Shared pytest config (asyncio_mode=auto)
├── .github/workflows/ci.yml          # GitHub Actions CI pipeline
├── config/
│   └── customer-profile.example.json # Zero-code FDE customer customization template
├── architecture/
│   ├── architecture.md
│   ├── architecture.mmd
│   ├── sequence-get-worker.mmd
│   ├── sequence-leave-request.mmd
│   ├── sequence-mcp-orchestration.mmd
│   ├── sequence-error-retry.mmd
│   ├── sequence-unauthorized.mmd
│   └── sequence-postman-e2e.mmd
├── mock-hcm-api/                     # Port 8001 — Offline Mock Oracle HCM REST API
│   ├── app/
│   │   ├── main.py, config.py, db.py, seed.py, auth.py, errors.py, fault_injection.py, schemas.py
│   │   └── routers/ (workers.py, absences.py, goals.py, learning.py, documents.py, admin.py)
│   ├── tests/ (test_mock_hcm_api.py, test_patch_and_faults.py)
│   └── requirements.txt
├── integration-service/              # Port 8002 — OIC-style Orchestration + Real Fusion Adapter
│   ├── app/
│   │   ├── main.py, config.py, logging_config.py, errors.py, security.py
│   │   ├── oauth_client.py, hcm_client.py, idempotency.py, mappers.py
│   │   ├── customer_profile.py, schemas.py
│   │   └── services/ (employee_service.py, leave_service.py)
│   ├── tests/ (test_integration_service.py, test_fusion_and_resilience.py)
│   └── requirements.txt
├── mcp-server/                       # Port 8003 — Official MCP Server (FastMCP)
│   ├── app/ (server.py, config.py, client.py, semantic_mapper.py)
│   ├── tools/ (employee_tools.py, leave_tools.py, talent_tools.py, document_tools.py)
│   ├── schemas/ (tool_models.py)
│   ├── tests/ (test_mcp_server.py)
│   └── requirements.txt
├── demo-ui/                          # Port 8004 — Mode-aware Web Demo UI (no paid LLM key)
│   └── app.py
├── oic-artifacts/
│   ├── oic-integration-blueprint.md
│   ├── lookups/ (HCM_ABSENCE_TYPE_MAP.csv, HCM_ERROR_CLASSIFICATION.csv)
│   └── openapi/ (integration-service.openapi.json — exported live OpenAPI 3.0 spec)
├── postman/
│   ├── Oracle-HCM-MCP.postman_collection.json
│   ├── dev.postman_environment.json
│   └── README.md
├── docs/
│   ├── api-specification.md
│   ├── hcm-business-object-mapping.md   # Includes anonymized Live Fusion validation lessons
│   ├── mcp-tool-design.md
│   ├── oic-implementation-guide.md      # Local -> OIC Gen 3 translation guide
│   ├── fde-deployment-playbook.md       # 4-week customer rollout & SLA/escalation plan
│   ├── architecture-decisions.md        # 5 ADRs explaining key trade-offs
│   ├── error-handling.md
│   ├── security.md
│   ├── deployment.md
│   ├── sit-test-cases.md                # 22 SIT test cases
│   ├── uat-scenarios.md                 # 10 UAT business scenarios
│   ├── troubleshooting.md               # 12 production troubleshooting runbooks
│   ├── demo-script.md                   # 10-minute interview walkthrough
│   ├── interview-questions.md           # 55 interview Q&As
│   └── resume-project.md                # Honest resume, LinkedIn & 60s pitch versions
└── scripts/
    ├── run-local.ps1, run-local.sh      # Native launchers (-WithUi / --with-ui)
    ├── run-tests.ps1                    # Single command running all 3 pytest suites
    ├── seed-data.py                     # Seeds 120 offline mock workers
    ├── validate-oracle-endpoints.py     # Calls Fusion /describe on all 8 resources
    ├── chat-demo.py                     # No-API-key natural-language MCP CLI client
    ├── fde-preflight.py                 # Pre-Flight Readiness Doctor (--check-live)
    └── fde-eval.py                      # AI/MCP Tool Selection & Safety Eval Harness
```

---

## 5. Deep Dive Into Every Layer

### Layer 1: Offline Mock Oracle HCM API (`mock-hcm-api`, `:8001`)
- Base path: `/hcmRestApi/resources/11.13.18.05/`
- SQLite schema models Oracle HCM hierarchy: **Person/Worker → Work Relationship → Assignment (date-effective)** plus `leave_balances`, `absences`, `goals`, `learning_records`, `document_records`, and `idempotency_store`.
- **120 deterministic seeded workers** (to exercise real multi-page pagination over 100+ records):
  - `100001` — HR Admin (`admin` role, broad access)
  - `100010` — Manager (`manager` role, manages `100100..100104`)
  - `100100` — Primary demo employee with **date-effective department transfer**:
    - `2025-01-01` → `2026-12-31`: **Finance** (`Financial Systems Analyst`)
    - `2027-01-01` → `4712-12-31`: **IT** (`Senior HCM Integration Analyst`, `ActionCode=TRANSFER`)
- Supports `GET`, `POST`, `PATCH`, `q=` filtering, `limit`/`offset` pagination (`hasMore`), `expand=workRelationships,assignments`, `effectiveDate` query param **and** Oracle `Effective-Of` header.
- Supporting mock endpoints:
  - `POST /oauth/token` (simulated `client_credentials`)
  - `POST /mock/demo-token` (persona JWTs for local RBAC demos)
  - `GET/POST /mock/failure-mode` (`normal`, `timeout`, `500`, `503`, `429`, `invalid-data`, optional `count`)

### Layer 2: Enterprise Integration Service (`integration-service`, `:8002`)
OIC-style orchestration APIs:
- `POST /integrations/employee-profile`
- `POST /integrations/employee-assignment`
- `POST /integrations/employee-leave`
- `POST /integrations/leave-request` (2-step: `confirmed=false` preview → `confirmed=true` submit)
- `PATCH /integrations/absences/{absence_id}/withdraw`
- `POST /integrations/employee-goals`
- `POST /integrations/employee-learning`
- `POST /integrations/employee-documents`
- `GET /integrations/workers/summary?pageSize=50` (admin/service only; returns `totalWorkersRetrieved`, `pagesFetched`, **`truncated`**, `hasMore`)
- `GET /health` (includes `hcmMode`, `authMode`, `circuitBreakerState`)

#### Resilience & Enterprise Engineering Built In
- **Pooled async `httpx.AsyncClient`** (`max_connections=20`, `max_keepalive_connections=10`), closed cleanly on FastAPI lifespan shutdown.
- **Controlled Retry with Full Jitter:** Retries **only** `429` and `503` (never blind retry on `400`, `401`, `403`, `404`, `409`).
- **RFC 7231 `Retry-After` Parsing:** Handles both numeric seconds and HTTP-date timestamps.
- **Circuit Breaker:** State machine (`closed → open → half-open`), configurable threshold (`5`) & cooldown (`30s`), returning `503 HCM-CIRCUIT-OPEN` to stop retry storms.
- **Idempotency & `POST` Timeout Reconciliation:**
  - Deterministic key: `LEAVE-{personNumber}-{YYYYMMDD}-{YYYYMMDD}`.
  - On `POST /absences` timeout, **never blindly retries** — reconciles existing state first (`personId`+`startDate`+`endDate` in `oracle` mode; `IdempotencyKey` in `mock` mode). Returns `200` with existing record if found, otherwise `504 HCM-TIMEOUT-RECONCILE` requiring manual verification.
- **Normalized Error Envelope:** Every 4xx/5xx returns `{errorCode, message, httpStatus, correlationId, retryable, source, details}` and parses real Oracle Fusion RFC-7807 `o:errorDetails`.
- **Two Security Boundaries:**
  1. Caller → Integration/MCP: JWT AuthN (`401`: signature, issuer, audience, `exp`) clearly separated from RBAC AuthZ (`403`: employee=self, manager=direct reports, admin=global). AI-supplied employee IDs are **never** trusted alone.
  2. Integration/OIC → Oracle HCM: OAuth 2.0 (`oauth_jwt_assertion`, `oauth_client_credentials`) or non-prod `basic`.
- **Structured JSON Logging:** Logs `timestamp`, `service`, `correlationId`, `operation`, `personNumber`, `status`, `durationMs`, `retryCount`; automatically redacts `authorization`, `access_token`, `client_secret`, `password`, `private_key`, `dateOfBirth`.
- **Zero-Code Customer Profile (`customer_profile.py`):** Loads `config/customer-profile.example.json` (or `CUSTOMER_PROFILE_PATH`) for tenant-specific absence type aliases, allowed types, Oracle Fusion DFF defaults, and SLA targets.

### Layer 3: Official MCP Server (`mcp-server`, `:8003`)
Built with **`FastMCP`** (`mcp` Python SDK):
- **Transports:** Streamable HTTP (`/mcp/`) + `--stdio` (for Claude Desktop / Cursor / MCP Inspector).
- **8 Fine-Grained Business Tools** (never a monolithic `do_anything_in_hcm()` tool):
  1. `get_employee_profile` (read, date-effective)
  2. `get_employee_assignment` (read, date-effective)
  3. `get_employee_leave_information` (read)
  4. `create_employee_absence` (**write**, requires `confirmed=true` after preview)
  5. `withdraw_employee_absence` (**write**, `PATCH`)
  6. `get_employee_goals` (read)
  7. `get_employee_learning_records` (read)
  8. `get_employee_documents` (read, metadata only)
- **3-Layer Semantic Mapping (`Oracle HCM → Integration Canonical → MCP Semantic`):**
  - `PersonNumber` → `employeeNumber` → `employee_id`
  - `DisplayName` → `displayName` → `full_name`
  - `DepartmentName` → `departmentName` → `department`
  - `JobName` → `jobName` → `job_title`
  - `AssignmentStatusType` → `assignmentStatus` → `employment_status`
  - `LocationName` → `locationName` → `work_location`
  - `ManagerName` → `managerName` → `manager`
  - `EffectiveStartDate` / `EffectiveEndDate` → `effectiveStartDate` / `effectiveEndDate` → `effective_from` / `effective_to`
- Structured JSON logging middleware + `httpx` timeout/network error wrapping (`504 MCP-DOWNSTREAM-TIMEOUT`, `503 MCP-DOWNSTREAM-UNREACHABLE`).
- Debug convenience REST endpoints (`/health`, `/tools`, `/tools/{name}/invoke`) for Postman inspection alongside real JSON-RPC `/mcp/`.

### Layer 4: Demo UI (`demo-ui/app.py`, `:8004`) & CLI (`scripts/chat-demo.py`)
- Zero-paid-LLM-key natural-language clients talking directly to the **real MCP Server** via `mcp.ClientSession` over Streamable HTTP.
- Web UI shows live **`ORACLE` / `MOCK`** badge, target **Employee ID** input box, persona switcher, quick-prompt chips, explicit **Confirm & Submit / Cancel** buttons for writes, `Inject 503` (mock mode only), live tool trace, latency, `correlation_id`, JSON response, and the 3-layer semantic mapping table.

---

## 6. OIC Gen 3 Translation Summary (`docs/oic-implementation-guide.md`)

| Local Reference Component | Real Oracle Integration Cloud (Gen 3) Equivalent |
| --- | --- |
| FastAPI `@app.post("/integrations/...")` | REST Adapter Trigger (import `oic-artifacts/openapi/integration-service.openapi.json`) |
| `OracleHCMClient` (`httpx`) | REST Adapter Invoke or Oracle HCM Cloud Adapter |
| `mappers.py` (Pydantic transforms) | OIC Data Mapper (XSLT) |
| `retry` + `backoff` + `circuit breaker` | Scope + Fault Handler + Bounded Retry Loop |
| Global exception handler | Global Fault Handler |
| `X-Correlation-Id` | Business Identifiers (Observability Tracking) |
| `HCM_ABSENCE_TYPE_MAP.csv` | OIC Lookup (DVM) |
| `get_all_workers_paginated()` | `While` Loop (`hasMore = true`) |
| Bulk file sync (future) | FTP Adapter + Stage File (`Read File in Segments`) |

---

## 7. Real-World Bugs Caught & Fixed (Great Interview Stories!)

1. **Live Fusion Schema Discovery (Read-Only Probe on Real Dev Pod):**
   - `/workRelationships`, `/absenceBalances`, and `/goals` returned **`404`** on the real pod!
   - Real endpoints confirmed `200 OK`: `workers` (with `expand=names,emails,workRelationships.assignments`), `emps`, `absences`, **`planBalances`**, **`performanceGoals`**, `goalPlans`, `learnerLearningRecords`, `documentRecords`.
   - Real casing differences: `workers`/`performanceGoals`/`documentRecords` use **PascalCase**, while `absences`/`planBalances`/`learnerLearningRecords` use **lowerCamelCase** (`assignedToNumber` filter for learning, `personId` filter for absences/balances).
   - Expanded child collections under `onlyData=true` come back wrapped as `{"items": [...]}` dicts, not raw JSON arrays → fixed with `_extract_items()`.
2. **Working-Directory `.env` Bug:** Starting `uvicorn` inside `integration-service/` caused `env_file=".env"` to miss the root `.env`, triggering `401 INT-AUTH-003` signature mismatches. Fixed by pointing all 3 `config.py` files to `Path(__file__).resolve().parents[2] / ".env"`.
3. **Flexible `PersonNumber` Parsing:** Real Fusion pods don't always use 6-digit `100xxx` IDs. Fixed regex in `chat-demo.py` to support arbitrary numeric/alphanumeric IDs while ignoring ISO date years (`2026`, `2027`).
4. **Intent Routing Bug Caught by FDE Eval Harness:** `scripts/fde-eval.py` immediately caught `"Apply annual leave from ..."` and `"Request sick leave ..."` falling through to read-only `get_employee_leave_information` (`83.3%` accuracy, `0%` write gate!). Fixed regex priority → **`12/12 (100%)` accuracy, `2/2 (100%)` write confirmation gate!**
5. **Windows Sandbox Asyncio Loopback Diagnosis:** Diagnosed `pytest-asyncio` hang inside Windows sandbox (`_fallback_socketpair` blocked by sandbox loopback restriction).
6. **Stale Port Listener Diagnosis:** Caught old mock-mode `uvicorn` processes lingering on `8001–8003` serving stale config; added clean port cleanup workflow.

---

## 8. Forward Deployed Engineer (FDE) Toolkit
- **`scripts/fde-preflight.py` (`--check-live`):** Checks Python `>=3.12`, packages, `.env` gitignore safety, secret hygiene, customer profile JSON validity, port availability, and optional live Fusion `/workers/describe`.
- **`config/customer-profile.example.json` + `integration-service/app/customer_profile.py`:** Zero-code per-customer customization for absence aliases, allowed leave types, Fusion DFF defaults, and SLA targets.
- **`scripts/fde-eval.py`:** Automated golden-dataset evaluation scorecard (tool selection accuracy, date/ID disambiguation, **100% write confirmation gate**).
- **`docs/fde-deployment-playbook.md`:** 4-week customer rollout plan (Discovery → Zero-Code Config → Eval/SIT/Pilot → Prod Cutover), SLA table (`read p95 < 2.5s`, `write p95 < 4.0s`, `RBAC leakage = 0%`, `unconfirmed write = 0%`), and L1/L2/L3 escalation matrix.
- **`docs/architecture-decisions.md`:** 5 concise ADRs documenting real architectural trade-offs.

---

## 9. Verified Test & Execution Evidence
- **Pytest Suites (`scripts/run-tests.ps1`):** **27 / 27 PASSED**
  - `mock-hcm-api`: **11** (health, OAuth2, 401, 120-worker pagination, date-effective 2026/2027 + `Effective-Of`, idempotency + 409 overlap, `PATCH` worker/assignment/absence, faults `503`/`500`/`429`/`invalid-data`)
  - `integration-service`: **11** (RFC-7807 `o:errorDetails`, AuthN `401` vs AuthZ `403`, manager scope, `503`/`429` retry + no retry on `400`, `POST` timeout reconcile found & `504` not-found, pagination truncation flag, leave 2-step gate, real Fusion nested `expand` + lowerCamelCase POST, circuit breaker, `Retry-After` HTTP-date parser, withdraw `PATCH`)
  - `mcp-server`: **5** (tool discovery, semantic mapping, dual `local`/`oic` endpoint resolution, routing, Pydantic invalid date + `504` timeout wrapping + `403` propagation + `withdraw_employee_absence`)
- **Postman / Newman (10 folders):** **22 / 22 requests, 22 / 22 test scripts, 42 / 42 assertions PASSED** *(note: `toolCount` assertion later updated to `>= 7` after adding the 8th tool `withdraw_employee_absence`)*
- **FDE Pre-Flight Doctor (`--check-live`):** **`0 FAIL, 4 WARN`** (`live Fusion /workers/describe → HTTP 200 OK`; warnings were expected dev Basic Auth + already-running local ports)
- **FDE AI/MCP Eval Scorecard:** **`12 / 12 (100.0%)` tool selection accuracy**, **`2 / 2 (100.0%)` write confirmation gate**
- **Live Oracle Fusion Cloud HCM Read-Only Verification:**
  - `8 / 8` `/describe` endpoints returned `OK`
  - All `5` live orchestration flows (`employee-profile`, `employee-leave`, `employee-goals`, `employee-learning`, `employee-documents`) returned `OK` with real Fusion data
  - Live real MCP Streamable HTTP (`get_employee_profile` + `create_employee_absence` `confirmed=false` preview) succeeded with **zero writes** to Fusion.

---

## 10. Known Limitations (Always Be Honest in Interviews!)
1. **Live Fusion `POST /absences` (`confirmed=true`) has NOT been executed** against a real pod — only read-only orchestration and `confirmed=false` previews were verified live. Customer-specific mandatory DFFs/reason codes must be configured in `customer-profile.json` first.
2. **Live OIC Gen 3 (`ORCHESTRATION_MODE=oic`) has NOT been executed** against a real OIC tenant (no tenant URL provided; only routing/contracts/lookups/OpenAPI are built and unit-tested).
3. **Basic Auth was used on the non-prod dev pod** by explicit choice for quick testing — production requires OAuth 2.0 (`oauth_jwt_assertion`) and secret rotation.
4. **Demo UI self-mints local caller JWTs** — strictly for `127.0.0.1` local demos; must sit behind SSO / API Gateway before any shared deployment.
5. **No Docker / PostgreSQL by design** — native Python `.venv` and stdlib SQLite (offline mock only) were chosen deliberately.
6. **Screenshots in `README.md`** (`docs/images/*.png`) are still placeholders ready to capture.

---

## 11. Suggested Prompts to Paste Into ChatGPT With This Doc
- *"Act as a strict hiring panel for an Oracle HCM API & MCP Integration Consultant + FDE role. Using the project brief above, ask me 10 tough scenario questions one at a time and grade each answer."*
- *"Help me turn the real bugs caught in Section 7 into 3 crisp STAR-method interview stories."*
- *"Critique my architecture in Sections 2–6 and tell me what a principal architect would challenge first."*
- *"Rewrite my 60-second pitch and 3 tailored resume bullets strictly without exaggerating anything in Section 10."*
