# Architecture Overview — Oracle HCM AI Integration Hub

**Subtitle:** MCP-enabled Oracle HCM integration using enterprise API orchestration

## 1. Design Philosophy
This project is an **enterprise-style integration reference implementation** — NOT a toy CRUD app (`Frontend → FastAPI → DB`).

```
AI User → AI Agent / MCP Client → MCP Server (FastMCP)
  → Orchestration Layer (Local Python Integration Service OR Live OIC Gen 3)
  → Oracle Fusion Cloud HCM REST API (HCM_MODE=oracle) OR Offline Mock (HCM_MODE=mock)
```

## 2. Dual-Mode Architecture (Real Oracle Ready, Zero Docker Required)
| Switch | Value | Behavior |
| --- | --- | --- |
| `HCM_MODE` | `oracle` | Real Oracle Fusion Cloud HCM (`https://<pod>.fa.<region>.oraclecloud.com/hcmRestApi/resources/11.13.18.05/*`) with OAuth 2.0 JWT User Assertion / Client Credentials / Basic |
| `HCM_MODE` | `mock` | Local offline `mock-hcm-api` (`:8001`, SQLite, 120 workers, date-effective assignments, fault injection) |
| `ORCHESTRATION_MODE` | `local` | MCP Server calls local `integration-service` (`:8002`) |
| `ORCHESTRATION_MODE` | `oic` | MCP Server calls live **Oracle Integration Cloud** REST Triggers directly |

## 3. Native Execution Model (No Docker)
All three services run natively inside a single Python `>=3.12` virtual environment (`.venv`) managed by `scripts/run-local.ps1` (Windows) or `scripts/run-local.sh` (Linux/macOS).

## 4. Diagrams
- [`architecture.mmd`](architecture.mmd) — High-level component & dual-mode routing
- [`sequence-get-worker.mmd`](sequence-get-worker.mmd) — Date-effective employee profile
- [`sequence-leave-request.mmd`](sequence-leave-request.mmd) — End-to-end leave with confirmation gate
- [`sequence-mcp-orchestration.mmd`](sequence-mcp-orchestration.mmd) — MCP JSON-RPC & dual OIC routing
- [`sequence-error-retry.mmd`](sequence-error-retry.mmd) — 503/429 retry + POST timeout reconciliation
- [`sequence-unauthorized.mmd`](sequence-unauthorized.mmd) — 401 AuthN vs 403 AuthZ
- [`sequence-postman-e2e.mmd`](sequence-postman-e2e.mmd) — Postman automated workflow
