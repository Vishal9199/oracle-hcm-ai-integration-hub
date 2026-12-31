# Oracle HCM Business Object Mapping

## 1. Core Entity Hierarchy
```
Person (PersonId, PersonNumber, DisplayName, WorkEmail)
  └── Worker
        └── Work Relationship (PeriodOfServiceId, LegalEmployerName, WorkerType)
              └── Assignment [Date-Effective: EffectiveStartDate..EffectiveEndDate]
                    ├── DepartmentName, JobName, LocationName, BusinessUnitName
                    ├── ManagerPersonId / ManagerName
                    └── AssignmentStatusType (ACTIVE, INACTIVE, etc.)

Related Person Sub-domains:
  ├── Absences (/absences) + Leave Balances (/absenceBalances)
  ├── Goals (/goals)
  ├── Learning (/learnerLearningRecords)
  └── Document Records (/documentRecords)
```

## 2. Three-Layer Field Mapping (Oracle HCM → Integration → MCP)

| Oracle HCM Field | Integration Canonical Field | MCP Semantic Field | Business Meaning |
| --- | --- | --- | --- |
| `PersonNumber` | `employeeNumber` | `employee_id` | Enterprise employee identifier |
| `PersonId` | `personId` | *(internal key)* | Surrogate Fusion primary key |
| `DisplayName` | `displayName` | `full_name` | Employee display name |
| `WorkEmail` | `workEmail` | `email` | Corporate email address |
| `DepartmentName` | `departmentName` | `department` | Assigned department on effective date |
| `JobName` | `jobName` | `job_title` | Assigned job role |
| `AssignmentStatusType` | `assignmentStatus` | `employment_status` | Employment status (`ACTIVE`, etc.) |
| `LocationName` | `locationName` | `work_location` | Work location |
| `ManagerName` | `managerName` | `manager` | Line manager display name |
| `EffectiveStartDate` | `effectiveStartDate` | `effective_from` | Start of date-effective slice |
| `EffectiveEndDate` | `effectiveEndDate` | `effective_to` | End of slice (`4712-12-31` = open-ended) |
| `LegalEmployerName` | `legalEmployerName` | `legal_employer` | Employing legal entity |
| `AbsenceType` | `absenceType` | `leave_type` | Type of leave |
| `CourseTitle` | `courseTitle` | `course_title` | Assigned learning course |
| `CompletionStatus` | `completionStatus` | `completion_status` | Learning completion state |
| `GoalName` | `goalName` | `title` | Performance/development goal title |
| `DocumentType` | `documentType` | `document_type` | HR document category |

## 3. Why Date-Effective Data Matters in Oracle HCM
In Oracle Fusion HCM, worker and assignment history is preserved across non-overlapping `[EffectiveStartDate, EffectiveEndDate]` rows (with `4712-12-31` representing end-of-time).  
For employee `100100`:
- `2025-01-01` → `2026-12-31`: **Finance** (`Financial Systems Analyst`)
- `2027-01-01` → `4712-12-31`: **IT** (`Senior HCM Integration Analyst`)

Querying with `Effective-Of: RangeMode=UPDATE;RangeStartDate=2026-12-28` returns **Finance**, while `2027-01-15` returns **IT**. Failing to pass an effective date silently risks returning the wrong department during year-end or future-dated transfers (e.g., applying leave or routing approvals to the wrong manager).

## 4. How to Validate Actual Oracle HCM REST Endpoints Before Production
Before switching `HCM_MODE=oracle` into production:
1. Run `python scripts/validate-oracle-endpoints.py` against your non-prod Fusion pod to hit `/describe` on every resource.
2. Verify exact **REST API version** supported by your pod update (`11.13.18.05` is the long-lived baseline).
3. Confirm **Data Security Policies & Duty Roles** assigned to the integration user (missing privileges return `403` or empty `items: []`).
4. Verify **required fields & Flexfields (DFFs)** on `POST /absences` (customer pods often mandate `absenceReason`, `absenceEntryBasic`, or `comments`).
5. Confirm **OAuth 2.0 JWT User Assertion** certificate & key ID (`kid`) trust is configured in Oracle IAM / IDCS.
6. Test `Effective-Of` query/header behavior on `assignments` and validate `onlyData=true` payload shape.

## 5. Live Fusion Dev Pod Validation Lessons (Anonymized)
Testing the adapter against a real Oracle Fusion Cloud HCM dev pod (using `/describe` and read-only `GET` probes, **no pod URLs, credentials, or PII stored here**) surfaced several real-world differences compared to simplified mocks:

| Area | Common Assumption | Real Fusion REST Behavior Observed | Fix Implemented |
| --- | --- | --- | --- |
| Worker Name & Email | Top-level `DisplayName` / `WorkEmail` on `/workers` | Stored inside nested child collections `names.items[]` and `emails.items[]` | `expand=names,emails,workRelationships.assignments` + flattening in `hcm_client.py` |
| Work Relationships | Top-level `/workRelationships` (`404`) | Child resource nested under `/workers` (`workRelationships.items[]`) | Nested `expand` extraction via `_extract_items()` |
| Assignments | Direct child of `/workers` | Child of `workRelationships` (`workRelationships.items[].assignments.items[]`) | Nested lookup inside primary work relationship |
| Leave Balances | `/absenceBalances` (`404`) | Exposed at **`/planBalances`** (`lowerCamelCase` keys, filter by `personId=...`) | Mode-aware endpoint & dual-casing mapper |
| Goals | `/goals` (`404`) | Exposed at **`/performanceGoals`** and `/goalPlans` (`PascalCase` keys) | Mode-aware endpoint switch in `hcm_client.py` |
| Absences | `PascalCase` fields | `lowerCamelCase` keys (`absenceStatusCd`, `approvalStatusCd`, `startDate`, `endDate`, `duration`), filter by `personId=...` | `_pick()` multi-key helper in `mappers.py` |
| Learning Records | Filter by `PersonNumber` | Filter by **`assignedToNumber='...'`** (`assignmentRecordId`, `assignmentStatusMeaning`) | Mode-aware query parameter |
| Document Records | `Status` / `ExpirationDate` | `Publish`, `DateTo`, `IssuedDate` | `_pick()` fallback mapping |
| `PersonNumber` format | Fixed 6-digit (`100xxx`) | Customer-specific formats (e.g., 4-digit IDs, alphanumeric) | Flexible regex parser in `scripts/chat-demo.py` (ignores ISO date years) |
| Expanded child shape | Raw JSON array | Object wrapper `{"items": [...], "hasMore": ...}` | `_extract_items()` helper normalizing both dict & list |

