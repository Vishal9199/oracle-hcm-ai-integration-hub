# SIT Test Plan (22 System Integration Test Cases)

| Test ID | Scenario | Input | Expected Result | Expected Status | Pass Criteria |
| --- | --- | --- | --- | --- | --- |
| TC01 | Valid worker retrieval | `GET /workers?q=PersonNumber='100100'` | Returns Aarav Sharma (`PersonId=30000000100100`) | 200 | `items[0].PersonNumber == '100100'` |
| TC02 | Invalid worker retrieval | `GET /workers/999999999` | Normalized `HCM-NOTFOUND-001` error | 404 | `retryable == false` |
| TC03 | Worker pagination (120 records) | `limit=50&offset=0,50,100` | Pages return 50, 50, 20; `hasMore` true, true, false | 200 | All 120 unique records retrieved |
| TC04 | Date-effective assignment (2026 vs 2027) | `effectiveDate=2026-12-28` vs `2027-01-15` | `Finance` in 2026, `IT` in 2027 | 200 | Exact department per date slice |
| TC05 | Valid assignment via `Effective-Of` header | `Effective-Of: RangeMode=UPDATE;RangeStartDate=2027-01-15` | Returns `IT` assignment | 200 | Header overrides default date |
| TC06 | Valid leave request (2-step) | `confirmed=false`, then `confirmed=true` | Preview first, then `SUBMITTED` | 200 / 201 | Absence ID generated only on step 2 |
| TC07 | Invalid absence type | `absenceType="Sabbatical"` | Rejected before HCM POST | 400 | `INT-VALIDATION-010`, no retry |
| TC08 | Invalid date range (`start > end`) | `2027-02-10` to `2027-02-05` | Rejected fast | 400 | `INT-VALIDATION-012` |
| TC09 | Duplicate leave request (same Idempotency-Key) | Submit same `Idempotency-Key` twice | Returns original absence record | 201 / 200 | `X-Idempotent-Replay: true`, single DB row |
| TC10 | Overlapping leave (different key) | Same dates, new key | Conflict detected | 409 | `HCM-CONFLICT-001` |
| TC11 | Unauthorized cross-employee access | Employee `100100` asks for `100105` | Blocked at integration AuthZ | 403 | `INT-AUTHZ-001`, HCM not called |
| TC12 | Missing / expired auth token | No header or expired `exp` | Blocked at AuthN | 401 | `INT-AUTH-001` / `INT-AUTH-004` |
| TC13 | Manager accessing direct report | Manager `100010` requests `100100` | Allowed | 200 | Returns profile |
| TC14 | Manager accessing non-report | Manager `100010` requests `100199` | Denied | 403 | `INT-AUTHZ-001` |
| TC15 | `429` throttling retry | Inject `429` then `200` | Retries honoring `Retry-After` | 200 | Succeeds after retry |
| TC16 | `503` service unavailable retry | Inject `503` (count=1) | Auto-recovers on attempt 2 | 200 | `retryCount >= 1` in logs |
| TC17 | `POST` timeout reconciliation | Timeout on POST after server commit | Queries `IdempotencyKey` and returns existing | 200 | Zero duplicate leave records |
| TC18 | MCP tool discovery | `list_tools()` | Returns all 7 fine-grained tools | 200 | Valid JSON `inputSchema` on all 7 |
| TC19 | Malformed MCP input | `effective_date="15-01-2027"` | Pydantic validation rejects | Error | Format error before HTTP call |
| TC20 | Semantic mapping verification | `get_employee_profile("100100")` | Returns `employee_id`, `full_name`, `department` | 200 | No raw Fusion field leakage |
| TC21 | Correlation ID propagation | Send `X-Correlation-Id: sit-abc-123` | Echoed in all responses & logs | 200 | Exact match across all 3 hops |
| TC22 | Dual OIC mode routing | `ORCHESTRATION_MODE=oic` | Resolves `/ic/api/integration/v1/flows/rest/...` | Unit | Exact OIC trigger URL returned |
