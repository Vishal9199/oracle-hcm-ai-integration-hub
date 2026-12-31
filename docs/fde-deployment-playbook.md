# Forward Deployed Engineer (FDE) Customer Deployment Playbook

How to deploy **Oracle HCM AI Integration Hub** into a real enterprise customer environment in **4 weeks** — from Day-1 discovery to production handoff.

---

## Week 1 — Discovery, Security & Pod Audit
1. **Run Pre-Flight Doctor:**
   ```powershell
   .\.venv\Scripts\python.exe scripts\fde-preflight.py
   ```
2. **Validate Customer Fusion Pod Schemas (`/describe`):**
   ```powershell
   .\.venv\Scripts\python.exe scripts\validate-oracle-endpoints.py
   ```
   Document any customer-specific differences (mandatory DFFs on `POST /absences`, custom absence types, REST version, security profile restrictions).
3. **IAM & Security Sign-Off:**
   - Move from Dev Basic Auth to **OAuth 2.0 JWT User Assertion** (`oauth_jwt_assertion`).
   - Confirm two-boundary threat model ([security.md](security.md)): caller token AuthN/AuthZ (`401`/`403`) + least-privilege Fusion integration user.
   - Verify `.env` and RSA keys live outside source control (e.g., OCI Vault / secret manager).

## Week 2 — Zero-Code Customer Configuration
1. Copy [customer-profile.example.json](../config/customer-profile.example.json) to `customer-profile.json` and point `CUSTOMER_PROFILE_PATH` in `.env`.
2. Map customer absence aliases (`PTO` → `Annual Leave`, custom Fusion leave plan names) and mandatory `oracleAbsenceDefaults` DFF fields without modifying Python code.
3. Import CSV Lookups (`oic-artifacts/lookups/`) and OpenAPI 3.0 contract into **OIC Gen 3** if deploying with `ORCHESTRATION_MODE=oic`.

## Week 3 — Evaluation, SIT & Pilot Rollout
1. **Run Automated Quality & Safety Gates:**
   - Unit + integration tests: `scripts\run-tests.ps1`
   - AI/MCP Eval Scorecard: `python scripts\fde-eval.py` (**target:** `>= 95%` tool-selection accuracy, **`100%` write confirmation gate**)
   - Postman/Newman regression: 10 folders, 42+ assertions
2. **Pilot Cohort (10–25 users):**
   - Start **read-only** first (disable write tools or keep `confirmed=false` only).
   - Monitor JSON logs for `correlationId`, `durationMs`, `retryCount`, and `circuitBreakerState`.

## Week 4 — Production Cutover & Handoff
1. Set `ENVIRONMENT=prod` (enforces startup check rejecting default dev `APP_JWT_SECRET`).
2. Confirm SLA targets:
   | Metric | Target | Gate |
   | --- | --- | --- |
   | Read tool latency (`p95`) | `< 2.5s` | Alert > `4s` |
   | Write tool latency (`p95`) | `< 4.0s` | Reconcile timeout |
   | Error rate (`5xx`) | `< 1.0%` | Circuit breaker trips at 5 consecutive transient faults |
   | Cross-employee RBAC leakage | **`0.0%`** | Hard blocker |
   | Unconfirmed write execution | **`0.0%`** | Hard blocker |
3. Hand over [troubleshooting.md](troubleshooting.md), [oic-implementation-guide.md](oic-implementation-guide.md), and on-call escalation mapping.

## Escalation Matrix
- **L1 (Platform Ops):** Check `/health` (`circuitBreakerState`), `401`/`429`/`503` spikes, pod maintenance.
- **L2 (Oracle HCM / OIC Consultant):** Investigate `403` data security policies, `400` DFF/validation errors, `504 HCM-TIMEOUT-RECONCILE`.
- **L3 (Oracle Support / SR):** Attach `correlationId`, timestamp, HTTP status, and `o:errorDetails` payload.
