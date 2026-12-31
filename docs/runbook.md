# AgentFabric Operational Runbook

## 1. Quick Launch Commands (Windows PowerShell, No Docker)
```powershell
# Launch AgentFabric Control Plane & FDE Web Console (:8010)
$env:PYTHONPATH = (Get-Location).Path
.\.venv\Scripts\python.exe -m agentfabric.api.main

# Run Flagship Multi-System Onboarding Demo (CLI)
.\.venv\Scripts\python.exe scripts\demo-onboarding.py

# Run All 4 Test Suites (legacy + AgentFabric)
powershell -ExecutionPolicy Bypass -File scripts\run-tests.ps1
```

## 2. Answering "Why Did This AI Action Fail?" (3 Steps)
1. Open the FDE Console (`http://127.0.0.1:8010`) → **Transactions** → filter by `correlation_id` or `transaction_id`.
2. Inspect `policy_result`, `risk_level`, `execution_status`, `verification_status`, and `error`:
   - `CANCELLED` + `DENY` → Policy rule blocked caller (check role, `tenant_id`, or target ownership).
   - `APPROVAL_REQUIRED` → Waiting on human approval or approval expired.
   - `RECONCILIATION_REQUIRED` → Downstream timeout with uncertain persistence — **verify target system before retrying!**
3. Open **Audit** → verify **SHA-256 Chain Integrity** shows **`VERIFIED`**.

## 3. Incident Response
- **Audit integrity check fails:** Freeze writes (`POST`/disable affected tools), export audit JSON, escalate to Security immediately.
- **Repeated `503` / open circuit breaker:** Check `/health` on downstream service/Fusion pod, wait for cooldown, verify recovery before re-enabling traffic.
- **Cross-tenant alert:** Treat as P0 — capture `event_id`, `actor_id`, `tenant_id`, revoke caller token, and run `POST /evals/red-team`.
