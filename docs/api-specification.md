# API Specification

## A. Enterprise Integration Service (`:8002`) — OIC-Style Orchestration APIs
All endpoints require `Authorization: Bearer <JWT>` and return/accept `X-Correlation-Id`.

| Method | Path | Purpose | Key Input | AuthZ |
| --- | --- | --- | --- | --- |
| `GET` | `/health` | Service health & active `hcmMode` | — | Public |
| `POST` | `/integrations/employee-profile` | Orchestrate worker + WR + assignment + transform | `{"personNumber":"100100","effectiveDate":"2027-01-15"}` | Self / Manager / Admin |
| `POST` | `/integrations/employee-assignment` | Active date-effective assignment | `{"personNumber":"100100","effectiveDate":"2026-12-28"}` | Self / Manager / Admin |
| `POST` | `/integrations/employee-leave` | Leave balances + absence history | `{"personNumber":"100100"}` | Self / Manager / Admin |
| `POST` | `/integrations/leave-request` | Leave preview (`confirmed=false`) or create (`confirmed=true`) | `personNumber, absenceType, startDate, endDate, confirmed` + optional `Idempotency-Key` | Self / Manager / Admin + write scope |
| `POST` | `/integrations/employee-goals` | Employee goals | `{"personNumber":"100100"}` | Self / Manager / Admin |
| `POST` | `/integrations/employee-learning` | Learner learning records | `{"personNumber":"100100"}` | Self / Manager / Admin |
| `POST` | `/integrations/employee-documents` | HR document records (metadata only) | `{"personNumber":"100100"}` | Self / Manager / Admin |
| `GET` | `/integrations/workers/summary` | Paginated multi-page worker scan | `?pageSize=50` | Admin / Service only |

### Normalized Error Response (All 4xx/5xx)
```json
{
  "errorCode": "HCM-VALIDATION-001",
  "message": "Invalid absence date",
  "httpStatus": 400,
  "correlationId": "f9a1...",
  "retryable": false,
  "source": "integration-service"
}
```

---

## B. Oracle Fusion HCM REST API Contract (`HCM_MODE=oracle` or Offline Mock `:8001`)
Base prefix: `/hcmRestApi/resources/11.13.18.05/`

> **Disclaimer:** The local mock service is a **behaviorally representative mock** implementing these key conventions for offline dev/SIT only. Always verify exact field names, finders, privileges, and payload requirements against your target Fusion pod via `scripts/validate-oracle-endpoints.py` (`/describe`).

| Method | Endpoint | Notes |
| --- | --- | --- |
| `GET` | `/workers` | Supports `q=PersonNumber='100100'`, `limit`, `offset`, `expand=workRelationships,assignments`, `Effective-Of` |
| `GET` | `/workers/{PersonId}` | Single worker retrieval |
| `PATCH` | `/workers/{PersonId}` | Update `DisplayName`, `WorkEmail`, `Country` |
| `GET` | `/workers/{PersonId}/child/workRelationships` | Child work relationships |
| `GET` | `/workers/{PersonId}/child/assignments` | Date-effective assignments (`effectiveDate` or `Effective-Of`) |
| `PATCH` | `/workers/{PersonId}/child/assignments/{AssignmentId}` | Update department, job, location, status |
| `GET` | `/absences` | Filter via `q=PersonNumber='...'`, `q=IdempotencyKey='...'` |
| `POST` | `/absences` | Idempotent create with `Idempotency-Key` header + overlap & balance check |
| `PATCH` | `/absences/{PersonAbsenceEntryId}` | Update status (`WITHDRAWN`) or comments |
| `GET` | `/absenceBalances` | Leave plan balances |
| `GET` | `/goals` | Employee goals |
| `GET` | `/learnerLearningRecords` | Learning assignments & completions |
| `GET` | `/documentRecords` | Document of Record metadata |

### Mock-Only Support Endpoints (`:8001`)
- `POST /oauth/token` — Simulated OAuth 2.0 `client_credentials` token endpoint
- `POST /mock/demo-token` — Local persona token generator (`100100`, `100010`, `100001`)
- `GET/POST /mock/failure-mode` — Fault injection (`normal`, `timeout`, `500`, `503`, `429`, `invalid-data`)
- `GET /health` — Service health & seeded worker count
