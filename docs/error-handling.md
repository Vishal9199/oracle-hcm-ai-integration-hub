# Error Handling, Retry Strategy & Idempotency

## 1. Error Classification Matrix
| HTTP Status | Normalized Error Code | Retryable? | Action |
| --- | --- | --- | --- |
| `400` | `HCM-VALIDATION-001` | **No** | Fix payload / business rule; return immediately |
| `401` | `HCM-AUTH-401` | **No** | Refresh OAuth token or fix client credentials |
| `403` | `HCM-AUTHZ-403` | **No** | Review Fusion data security / RBAC role |
| `404` | `HCM-NOTFOUND-404` | **No** | Resource/worker does not exist |
| `409` | `HCM-CONFLICT-409` | **No** | Reconcile existing state (e.g., overlapping leave) |
| `429` | `HCM-THROTTLED-429` | **Yes** | Exponential backoff honoring `Retry-After` header |
| `500` | `HCM-SERVER-500` | **Investigate** | Do not blindly retry writes; alert support |
| `503` | `HCM-UNAVAILABLE-503` | **Yes** | Exponential backoff up to `RETRY_MAX_ATTEMPTS` |
| `504` / Timeout | `HCM-TIMEOUT-RECONCILE` | **Conditional** | **GET**: safe to retry; **POST**: reconcile first! |

## 2. Why Blindly Retrying `POST` Requests Is Dangerous
If `POST /absences` times out on the client side, the Oracle Fusion server **may have already committed the absence** before the network response dropped. Blindly retrying creates **duplicate leave deductions** or `409` conflicts.

### How This Hub Prevents Duplicates
1. **Deterministic Idempotency-Key:** `LEAVE-{personNumber}-{YYYYMMDD}-{YYYYMMDD}`
2. **Idempotency Store:** Repeated requests with the same key return the **original transaction** (`200`, `X-Idempotent-Replay: true`).
3. **Timeout Reconciliation:** On `httpx.TimeoutException` during `POST /absences`, `OracleHCMClient` queries `GET /absences?q=IdempotencyKey='...'` first. If found, it returns the persisted record cleanly; otherwise it surfaces `504 HCM-TIMEOUT-RECONCILE` for manual verification instead of blindly duplicating.

## 3. Simulating Failures Locally (`HCM_MODE=mock`)
```powershell
Invoke-RestMethod -Method Post http://127.0.0.1:8001/mock/failure-mode `
  -ContentType "application/json" -Body '{"mode":"503","count":1}'
```
Supported modes: `normal`, `timeout`, `500`, `503`, `429`, `invalid-data`.
