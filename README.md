# Oracle HCM AI Integration Hub

[![CI — Tests & Newman Postman Suite](https://github.com/Vishal9199/oracle-hcm-ai-integration-hub/actions/workflows/ci.yml/badge.svg)](https://github.com/Vishal9199/oracle-hcm-ai-integration-hub/actions/workflows/ci.yml)

**MCP-enabled Oracle HCM integration using enterprise API orchestration**

> An interview-ready, **Docker-free** enterprise reference architecture demonstrating how AI agents safely integrate with **Oracle Fusion Cloud HCM** through the **Model Context Protocol (MCP)** and **Oracle Integration Cloud (OIC)** orchestration patterns.

---

## Business Problem
Connecting an AI agent directly to Oracle Fusion Cloud HCM APIs creates serious enterprise risks:
- Exposing raw Fusion schemas (`PersonNumber`, `AssignmentStatusType`, HATEOAS `links`) directly to LLMs.
- Uncontrolled writes (duplicate leave requests after `POST` timeouts or accidental unconfirmed submissions).
- Trusting AI-supplied employee IDs without server-side authentication & authorization.
- Zero correlation IDs, retry governance, or OIC-style observability.

## Target Architecture
```text
AI User / Postman / SIT Runner
   │
   ▼
AI Agent / MCP Client
   │  (Real MCP Protocol: JSON-RPC over Streamable HTTP /mcp or stdio)
   ▼
MCP Server (:8003) — Official FastMCP SDK
   │  7 fine-grained business tools + Semantic Mapping layer
   ▼
Orchestration Layer (Dual Mode: ORCHESTRATION_MODE=local | oic)
   ├── local → Enterprise Integration Service (:8002) [OIC-style reference]
   └── oic   → Live Oracle Integration Cloud Gen 3 REST Triggers
   │
   ▼
Oracle Fusion HCM Layer (Dual Mode: HCM_MODE=oracle | mock)
   ├── oracle → Real Oracle Fusion Cloud HCM (/hcmRestApi/resources/11.13.18.05/*)
   │            with OAuth 2.0 (JWT User Assertion / Client Credentials / Basic)
   └── mock   → Offline Mock HCM API (:8001, SQLite, 120 workers, fault injection)
```

See full diagrams in [`architecture/`](architecture/):
- [`architecture/architecture.mmd`](architecture/architecture.mmd)
- [`architecture/sequence-get-worker.mmd`](architecture/sequence-get-worker.mmd)
- [`architecture/sequence-leave-request.mmd`](architecture/sequence-leave-request.mmd)
- [`architecture/sequence-mcp-orchestration.mmd`](architecture/sequence-mcp-orchestration.mmd)
- [`architecture/sequence-error-retry.mmd`](architecture/sequence-error-retry.mmd)
- [`architecture/sequence-unauthorized.mmd`](architecture/sequence-unauthorized.mmd)
- [`architecture/sequence-postman-e2e.mmd`](architecture/sequence-postman-e2e.mmd)

## Real vs. Simulated Components (Honest Transparency)
| Component | Type | Details |
| --- | --- | --- |
| **MCP Server** | **Real Protocol** | Official `mcp` Python SDK (`FastMCP`), Streamable HTTP `/mcp` + `--stdio` |
| **Oracle Fusion HCM Adapter** | **Real Client** | `HCM_MODE=oracle` — OAuth 2.0 JWT User Assertion / Client Credentials / Basic, `REST-Framework-Version: 4`, `Effective-Of`, `onlyData=true`, RFC-7807 `o:errorDetails`, `/describe` validator |
| **OIC Routing** | **Real Trigger Client** | `ORCHESTRATION_MODE=oic` — calls live OIC Gen 3 REST Trigger URLs directly |
| **Postman Collection** | **Real** | 10 folders, automated JS assertions, workflow variable chaining |
| **Local Integration Service** | **Reference Implementation** | Python/FastAPI modeling OIC Trigger/Invoke/Mapper/Scope/Fault/Retry/Tracking (NOT OIC itself) |
| **Mock HCM API** | **Offline Mock** | Behaviorally representative local FastAPI + SQLite API for dev/SIT without a live pod |

## Technology Stack (No Docker Required)
- **Python 3.12+** (verified on **Python 3.14.4**)
- **FastAPI** + **Uvicorn** (REST orchestration, OpenAPI 3.0 exportable into OIC, offline mock)
- **Official MCP Python SDK (`mcp` / `FastMCP`)** (real MCP server)
- **Pydantic v2** & **pydantic-settings** (schema validation & `.env` config)
- **httpx** (async HTTP client, retry/backoff, timeout reconciliation)
- **PyJWT + cryptography** (RS256 JWT User Assertion for Oracle IAM/IDCS)
- **SQLite** (stdlib, zero-install offline persistence)
- **pytest / pytest-asyncio** (automated unit & integration tests)
- **Postman** (v2.1 collection + automated workflow validation)
- **Mermaid** (architecture & sequence diagrams)

## Quick Start (Native Windows PowerShell — No Docker)
```powershell
# 1. Create venv & install dependencies
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r mock-hcm-api\requirements.txt -r integration-service\requirements.txt -r mcp-server\requirements.txt

# 2. Configure environment (keep .env private, never commit!)
Copy-Item .env.example .env

# 3. Run all automated tests (18 tests across all 3 services)
powershell -ExecutionPolicy Bypass -File scripts\run-tests.ps1

# 4. Launch all services locally (add -WithUi for the browser demo on :8004)
powershell -ExecutionPolicy Bypass -File scripts\run-local.ps1 -HcmMode mock -OrchestrationMode local -WithUi

# 5. Optional: Try the no-API-key natural-language MCP CLI demo
.\.venv\Scripts\python.exe scripts\chat-demo.py --persona 100100 --prompt "What department am I in on 2027-01-15?"

# 6. Optional: Run the full 10-folder Postman collection (22 requests, 42 assertions)
npx newman run postman\Oracle-HCM-MCP.postman_collection.json -e postman\dev.postman_environment.json
```

Linux/macOS launcher: `bash scripts/run-local.sh`

### Switch to Real Oracle Fusion HCM & Live OIC
1. Edit `.env` with your live Oracle Fusion pod URL, OAuth 2.0 credentials, and/or OIC REST Trigger URLs.
2. Validate your real Fusion pod endpoints before running:
   ```powershell
   .\.venv\Scripts\python.exe scripts\validate-oracle-endpoints.py
   ```
3. Run:
   ```powershell
   # Real Fusion HCM + Local Orchestration
   powershell -ExecutionPolicy Bypass -File scripts\run-local.ps1 -HcmMode oracle -OrchestrationMode local

   # Live OIC Gen 3 + MCP Server only
   powershell -ExecutionPolicy Bypass -File scripts\run-local.ps1 -OrchestrationMode oic
   ```

## Example: Date-Effective HCM & Semantic Mapping
Employee `100100` (Aarav Sharma) transfers from **Finance** (`2025-01-01`..`2026-12-31`) to **IT** (`2027-01-01`..`4712-12-31`).

| Oracle HCM Field | Integration Field | MCP Semantic Field |
| --- | --- | --- |
| `PersonNumber` | `employeeNumber` | `employee_id` |
| `DisplayName` | `displayName` | `full_name` |
| `DepartmentName` | `departmentName` | `department` |
| `JobName` | `jobName` | `job_title` |
| `AssignmentStatusType` | `assignmentStatus` | `employment_status` |

## Documentation Index
- [API Specification](docs/api-specification.md)
- [HCM Business Object Mapping](docs/hcm-business-object-mapping.md)
- [MCP Tool Design](docs/mcp-tool-design.md)
- [OIC Implementation Guide](docs/oic-implementation-guide.md)
- [OIC Deployment Blueprint & Lookup CSVs](oic-artifacts/oic-integration-blueprint.md)
- [Error Handling, Retry & Idempotency](docs/error-handling.md)
- [Security & OAuth 2.0 Model](docs/security.md)
- [Deployment Guide](docs/deployment.md)
- [SIT Test Cases (22 Cases)](docs/sit-test-cases.md)
- [UAT Scenarios](docs/uat-scenarios.md)
- [Troubleshooting Guide](docs/troubleshooting.md)
- [10-Minute Demo Script](docs/demo-script.md)
- [55 Interview Questions & Answers](docs/interview-questions.md)
- [Resume & LinkedIn Descriptions](docs/resume-project.md)
- [Postman Collection Guide](postman/README.md)

## How This Project Maps to the Oracle HCM API & MCP Integration Consultant Role
| JD Requirement | Implemented In |
| --- | --- |
| Oracle Fusion HCM REST API | `integration-service/app/hcm_client.py` + `scripts/validate-oracle-endpoints.py` |
| OIC-style API orchestration | `integration-service/app/services/` + `oic-artifacts/` + `docs/oic-implementation-guide.md` |
| Oracle HCM business objects | `workers`, `workRelationships`, `assignments`, `absences`, `goals`, `learnerLearningRecords`, `documentRecords` |
| REST, JSON & OAuth 2.0 | `integration-service/app/oauth_client.py` (JWT User Assertion + Client Credentials + Basic) |
| Postman automated validation | `postman/Oracle-HCM-MCP.postman_collection.json` (10 folders) |
| MCP tools & semantic mapping | `mcp-server/app/server.py` (7 `FastMCP` tools) + `mcp-server/app/semantic_mapper.py` |
| Error handling, retry & idempotency | `hcm_client.py`, `errors.py`, `idempotency.py`, `/mock/failure-mode` |
| Security & authorization | `security.py` (AuthN `401` vs AuthZ `403`, two boundaries, secret redaction) |
| SIT/UAT, diagrams & ops | `architecture/*.mmd`, `docs/sit-test-cases.md`, `docs/uat-scenarios.md`, `docs/troubleshooting.md` |

## Screenshots *(Placeholders)*
- `[docs/images/swagger-integration-service.png]` — Integration Service OpenAPI Docs
- `[docs/images/postman-runner-pass.png]` — Postman 10-folder Collection Runner Summary
- `[docs/images/mcp-inspector-tools.png]` — MCP Inspector displaying 7 registered tools
- `[docs/images/structured-logs-retry.png]` — JSON Logs showing 503 retry & correlation ID propagation

## Future Production Enhancements
- Replace SQLite mock persistence with Oracle Autonomous Database / ATP for custom audit staging.
- Export live `/openapi.json` into OIC Gen 3 and wire HCM Atom feeds + HDL batch flows for 50k+ records.
- Add API Gateway rate limiting, mTLS, and secret manager integration (OCI Vault).
