# Oracle Integration Cloud (OIC) Implementation Guide

> **Transparency Note:** The Python `integration-service` in this repository is a **local reference implementation of the OIC architecture** — it is **NOT** Oracle Integration Cloud itself. This guide shows exactly how every local building block translates into real **Oracle Integration Cloud (Generation 3)** components, and `mcp-server` already supports routing directly to live OIC REST Triggers via `ORCHESTRATION_MODE=oic`.

## 1. Local Reference Implementation → Real OIC Component Mapping

| Local Component | Real Oracle Integration Cloud Equivalent | Notes |
| --- | --- | --- |
| FastAPI `@app.post("/integrations/...")` | **REST Adapter Trigger** | Import `/openapi.json` directly into OIC Trigger |
| `OracleHCMClient` (`httpx` async call) | **REST Adapter Invoke** or **Oracle HCM Cloud Adapter** | Use HCM Adapter when Atom feeds / SOAP / HCM events / schema discovery add value |
| `mappers.py` (Pydantic transforms) | **OIC Data Mapper (XSLT)** | Map source JSON to canonical target schema |
| `services/leave_service.py` validation | **Switch / Assign / Validate Actions** | Fail fast before calling Fusion HCM |
| `retry_max_attempts` + backoff | **Scope + Fault Handler + Retry Strategy** | Controlled retry for `429`/`503`; no blind retry on `400`/`403` |
| `register_exception_handlers` | **Global Fault Handler** | Return normalized error envelope on unhandled faults |
| `X-Correlation-Id` middleware | **Business Identifiers (Tracking)** | Track `personNumber`, `idempotencyKey`, `correlationId` in OIC Observability |
| `HCM_ABSENCE_TYPE_MAP.csv` | **OIC Lookup (DVM)** | Map AI/external codes to Fusion absence types |
| `get_all_workers_paginated()` | **While Loop Action** (`hasMore = true`) | Paginate large datasets without exhausting OIC payload limits |
| Bulk file export / SFTP (future) | **FTP Adapter + Stage File** | Read/segment/transform large CSV/HDL files in chunks |
| DB persistence (future) | **Database Adapter** (ATP / Oracle DB) | Audit logs, reconciliation staging, or custom extension tables |

## 2. Core OIC Concepts Explained

### Trigger vs. Invoke
- **Trigger** starts an integration (inbound request from `mcp-server`, scheduled timer, or HCM Atom feed event).
- **Invoke** calls an external/target system (Oracle Fusion HCM REST API, Notification API, ATP DB).

### Application Integration vs. Scheduled Integration
- **App-Driven Orchestration:** Real-time REST request/response (used for all 7 MCP tools here).
- **Scheduled Orchestration:** Batch jobs (e.g., nightly worker delta sync, HDL bulk loads, or pending leave reconciliation).

### Adapter Selection Guide
- **REST Adapter:** Lightweight JSON APIs (`workers`, `absences`, `goals`, `learnerLearningRecords`, `documentRecords`).
- **Oracle HCM Cloud Adapter:** Out-of-the-box Fusion discovery, Atom feeds (new hire / termination events), HCM Data Loader (HDL) submission, and automatic WSDL/REST metadata browsing.
- **SOAP Adapter:** Legacy/composite Fusion services (e.g., `HCMDataLoader` or older ReportService BIP calls).
- **Database Adapter:** Staging tables, audit tracking, or custom PaaS extensions.
- **FTP Adapter + Stage File:** High-volume flat-file integrations (50,000+ employee records processed in 200-record batches via `Read File in Segments`).

### Fault Handling, Monitoring & Reprocessing
1. Wrap each HCM Invoke inside a **Scope** with a targeted **Fault Handler** (`APIInvocationError`).
2. Extract HTTP status from fault details and check against `HCM_ERROR_CLASSIFICATION` Lookup.
3. For `429`/`503`: retry inside a bounded loop with Wait activity.
4. For `POST` timeout: execute a reconciliation **GET** lookup by `IdempotencyKey` before failing or resubmitting.
5. Configure **Business Identifiers** (`personNumber`, `correlationId`, `idempotencyKey`) so production support can filter instances in **OIC Monitoring → Integrations → Tracking**.
6. For asynchronous/scheduled flows, failed instances can be **resubmitted** from Monitoring after fixing data or downstream outages (only safe when idempotency is enforced!).

## 3. Going Live with OIC (`ORCHESTRATION_MODE=oic`)
See [`oic-artifacts/oic-integration-blueprint.md`](../oic-artifacts/oic-integration-blueprint.md) for the exact connection names, REST trigger paths, and CSV Lookups.
