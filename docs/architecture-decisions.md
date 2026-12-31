# Architecture Decision Records (ADRs)

Concise FDE decision log explaining the *why* behind key architectural choices.

## ADR-001: Keep MCP Server Thin; Put Orchestration in Integration Layer / OIC
- **Decision:** `mcp-server` handles only MCP protocol, input validation, and semantic mapping. All RBAC, retries, circuit breaking, and Fusion coupling live in `integration-service` (or OIC Gen 3 via `ORCHESTRATION_MODE=oic`).
- **Trade-off:** Adds one local HTTP hop (~5–15ms), but makes every orchestration reusable by web, mobile, and Postman clients and lets customers adopt OIC without rewriting AI tools.

## ADR-002: Two-Step Confirmation Gate for Write Operations
- **Decision:** `create_employee_absence` defaults to `confirmed=false` returning a `confirmation_required` preview; writes execute only after explicit human confirmation (`confirmed=true`).
- **Trade-off:** One extra conversational turn, dramatically lower risk of hallucinated or mis-dated HR transactions.

## ADR-003: Never Blindly Retry `POST` on Timeout
- **Decision:** On `POST /absences` timeout, run reconciliation (`GET /absences` by `personId`+`startDate`+`endDate` in Oracle mode, `IdempotencyKey` in mock mode) before returning `200` (found) or `504 HCM-TIMEOUT-RECONCILE` (human verification required).
- **Trade-off:** Slightly slower failure path, eliminates duplicate leave deductions.

## ADR-004: Zero-Code Customer Profiles (`customer-profile.json`)
- **Decision:** Externalize customer-specific absence aliases, allowed leave types, and Fusion DFF defaults into JSON configuration rather than branching code per tenant.
- **Trade-off:** Slight config validation overhead (mitigated by `scripts/fde-preflight.py`), huge velocity win for FDE deployments across multiple enterprise pods.

## ADR-005: Dual Runtime Modes Without Docker
- **Decision:** Native Python `.venv` with `HCM_MODE=oracle|mock` and `ORCHESTRATION_MODE=local|oic`.
- **Trade-off:** Less container isolation than Kubernetes/Docker, zero daemon dependency for fast laptops and customer jump-boxes.
