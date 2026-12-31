# OIC Deployment Blueprint (`ORCHESTRATION_MODE=oic`)

This folder provides artifacts ready to import/configure in **Oracle Integration Cloud (Generation 3)**:

## 1. Connections to Create in OIC
| Connection Name | Adapter | Role | Auth |
| --- | --- | --- | --- |
| `CONN_AI_HUB_REST_TRIGGER` | REST Adapter | Trigger | OAuth 2.0 (Oracle IAM/IDCS) |
| `CONN_FUSION_HCM_REST` | REST Adapter (or Oracle HCM Cloud Adapter) | Invoke | OAuth 2.0 JWT User Assertion |

## 2. Integrations to Build (matching `mcp-server/app/config.py`)
| Flow Identifier | REST Trigger Path | HCM Invoke Sequence | Business Identifiers |
| --- | --- | --- | --- |
| `EMP_PROFILE_ORCH` v1.0 | `/employee-profile` | `GET /workers` → `GET /workRelationships` → `GET /assignments` | `personNumber`, `correlationId` |
| `EMP_ASSIGNMENT_ORCH` v1.0 | `/employee-assignment` | `GET /workers` → `GET /assignments` (`Effective-Of`) | `personNumber`, `correlationId` |
| `EMP_LEAVE_ORCH` v1.0 | `/employee-leave` | `GET /workers` → `GET /absences` + `GET /absenceBalances` | `personNumber`, `correlationId` |
| `LEAVE_REQUEST_ORCH` v1.0 | `/leave-request` | Validate → `GET /workers` → `GET /assignments` → `GET /absenceBalances` → Gate(`confirmed`) → `POST /absences` | `personNumber`, `idempotencyKey`, `correlationId` |
| `EMP_GOALS_ORCH` v1.0 | `/employee-goals` | `GET /workers` → `GET /goals` | `personNumber`, `correlationId` |
| `EMP_LEARNING_ORCH` v1.0 | `/employee-learning` | `GET /workers` → `GET /learnerLearningRecords` | `personNumber`, `correlationId` |
| `EMP_DOCUMENTS_ORCH` v1.0 | `/employee-documents` | `GET /workers` → `GET /documentRecords` | `personNumber`, `correlationId` |

## 3. Lookups (DVMs) to Import
- `oic-artifacts/lookups/HCM_ABSENCE_TYPE_MAP.csv`
- `oic-artifacts/lookups/HCM_ERROR_CLASSIFICATION.csv`

## 4. Export Live OpenAPI 3.0 Schema
Run while `integration-service` is up (or fetch `/openapi.json`):
```powershell
Invoke-WebRequest http://127.0.0.1:8002/openapi.json -OutFile oic-artifacts\openapi\integration-service.openapi.json
```
Import that file into OIC REST Trigger configuration so request/response contracts stay 100% identical to `mcp-server`.

## 5. Switching `mcp-server` to Call Live OIC
In `.env`:
```env
ORCHESTRATION_MODE=oic
OIC_BASE_URL=https://YOUR-OIC-INSTANCE.integration.YOUR-REGION.ocp.oraclecloud.com
OIC_AUTH_MODE=oauth_client_credentials
OIC_OAUTH_TOKEN_URL=https://YOUR-OIC-IDCS-HOST/oauth2/v1/token
OIC_OAUTH_CLIENT_ID=...
OIC_OAUTH_CLIENT_SECRET=...
```
No Python code changes required in `mcp-server`!
