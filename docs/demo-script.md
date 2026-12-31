# 10-Minute Interview Demo Script

1. **(0:00–1:00) Architecture Pitch:** Open [`architecture/architecture.mmd`](../architecture/architecture.mmd). Explain why AI never calls Oracle HCM directly: `AI → MCP → OIC/Integration Layer → Oracle HCM`.
2. **(1:00–1:45) Start Services Natively (No Docker):**
   ```powershell
   powershell -ExecutionPolicy Bypass -File scripts\run-local.ps1
   ```
   Show `/health` on `:8001`, `:8002`, `:8003`.
3. **(1:45–2:45) Run All Automated Tests:**
   ```powershell
   powershell -ExecutionPolicy Bypass -File scripts\run-tests.ps1
   ```
   Highlight all 18 tests passing in ~4 seconds.
4. **(2:45–4:00) Date-Effective Employee Profile:** Run Postman folder `01`, `02`, `03` (or `curl`) showing employee `100100` is in **Finance** on `2026-12-28` and **IT** on `2027-01-15` using `Effective-Of` header.
5. **(4:00–5:30) MCP Tool Discovery & Semantic Mapping:** Call `GET http://127.0.0.1:8003/tools` and `POST /tools/get_employee_profile/invoke`. Show `PersonNumber → employeeNumber → employee_id` and `DepartmentName → departmentName → department`.
6. **(5:30–6:45) Leave Request Confirmation Gate + Idempotency:** Submit leave with `confirmed: false` → show `CONFIRMATION_REQUIRED` preview. Submit with `confirmed: true` → `201 SUBMITTED`. Submit again with same `Idempotency-Key` → `200` replay, zero duplicate!
7. **(6:45–7:45) Fault Injection & Retry:** Trigger `POST /mock/failure-mode {"mode":"503","count":1}`. Call `POST /integrations/employee-profile` → show `200 OK` recovery + structured JSON log with `retryCount: 1` and `correlationId`.
8. **(7:45–8:30) Security Boundary (`401` vs `403`):** Call `100105` with employee `100100`'s token → `403 INT-AUTHZ-001` (HCM never hit!).
9. **(8:30–9:30) Dual Mode Switch & OIC Mapping:** Open `.env.example` and [`docs/oic-implementation-guide.md`](oic-implementation-guide.md). Explain `HCM_MODE=oracle` (real Fusion + JWT User Assertion) and `ORCHESTRATION_MODE=oic` (live OIC REST Triggers) + `oic-artifacts/lookups/`.
10. **(9:30–10:00) Q&A Close:** Mention `scripts/validate-oracle-endpoints.py` (`/describe`) for pre-production verification.
