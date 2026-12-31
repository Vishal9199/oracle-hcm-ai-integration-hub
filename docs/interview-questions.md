# 55 Interview Questions & Answers — Oracle HCM API, OIC & MCP Consultant

## A. Oracle Integration Cloud (OIC)
1. **Why use OIC between MCP and Oracle HCM instead of calling HCM directly?**  
   Decouples AI agents from Fusion schemas, centralizes OAuth credentials, enforces orchestration/validation/idempotency, provides Monitoring & Business Identifiers, and lets you swap backend APIs without rewriting AI tools.
2. **Why use Oracle HCM Cloud Adapter instead of REST Adapter?**  
   Use the HCM Adapter for Atom feeds (hire/term events), HDL/HSDL bulk loads, built-in schema discovery, and SOAP/REST composite actions. Use REST Adapter for lightweight JSON endpoints where full header control (`Effective-Of`, `REST-Framework-Version`) is desired.
3. **Explain Trigger vs. Invoke in OIC.**  
   Trigger initiates the integration (inbound REST, schedule, event). Invoke calls an external/target system (Fusion HCM, DB, email, Slack).
4. **Application Integration vs. Scheduled Integration?**  
   App-driven = real-time API request/response (MCP tools). Scheduled = timer-driven batch (nightly delta sync, HDL upload, reconciliation).
5. **How do you track a specific employee transaction in OIC Monitoring?**  
   Configure **Business Identifiers** (`personNumber`, `correlationId`, `idempotencyKey`) on the Trigger payload.
6. **What is a Scope in OIC and why use it?**  
   A logical try/catch block grouping one or more actions with a localized Fault Handler so you can recover or classify errors cleanly without aborting the entire flow prematurely.
7. **Difference between local Fault Handler and Global Fault Handler?**  
   Local handles expected errors inside a Scope (e.g., `429` retry); Global catches any unhandled fault and returns a normalized error payload / alerts ops.
8. **How do you handle lookups/code translations in OIC?**  
   Use **OIC Lookups (DVMs)** such as `HCM_ABSENCE_TYPE_MAP.csv` instead of hardcoding values inside XSLT mappings.
9. **When do you use Stage File + FTP Adapter?**  
   For large flat files (CSV/XML/HDL) — Stage File segments files into small chunks (`Read File in Segments`) so OIC never hits memory limits.
10. **What is the Database Adapter used for alongside HCM?**  
    Audit logging, staging/reconciliation tables, watermark tracking, or custom PaaS extension schemas (e.g., Autonomous Database).
11. **How do you process 50,000 employee records safely in OIC?**  
    For bulk loads/extracts, avoid synchronous REST loops: use **HDL** (inbound) or **BIP/HCM Extract → FTP/UCM → Stage File in segments** (outbound). For REST APIs, paginate with `limit`/`offset` + `While` loop and persist watermarks.
12. **How do you migrate OIC integrations across Dev → Test → Prod?**  
    Export/import `.iar` packages or OIC Projects, keep credentials/URLs solely inside environment-specific Connections, and update Lookups/Properties per environment.
13. **What is payload size limit consideration in OIC?**  
    Large JSON responses hit memory/10MB limits fast; always filter (`q=`), project fields (`fields=`), pass `onlyData=true`, and paginate (`limit=50`–`200`).
14. **Can you resubmit failed synchronous REST integrations in OIC?**  
    Typically no — synchronous caller already received the error. Resubmission is mainly for asynchronous/scheduled integrations, and requires idempotency!
15. **How does the local Python `integration-service` map to OIC?**  
    FastAPI route → REST Trigger; `httpx` → REST Invoke; `mappers.py` → XSLT Mapper; retry logic → Scope/Fault Handler; `X-Correlation-Id` → Business Identifier.

## B. Oracle Fusion HCM REST API
16. **Why does date-effective data matter in Oracle HCM?**  
    Assignments/jobs/departments are stored as `[EffectiveStartDate, EffectiveEndDate]` slices (`4712-12-31` end-of-time). Omitting an effective date can return the wrong department/manager during transfers.
17. **What does the `Effective-Of` header do?**  
    Specifies range mode and effective date (e.g., `RangeMode=UPDATE;RangeStartDate=2027-01-15`) for Fusion date-effective REST resources.
18. **What does `onlyData=true` do in Fusion REST?**  
    Strips verbose HATEOAS `links` arrays, drastically reducing payload size and parsing latency.
19. **What is `REST-Framework-Version`?**  
    Controls Fusion REST API behavior/capabilities (version `4` unlocks richer query/child/JSON features).
20. **Explain Person → Worker → Work Relationship → Assignment.**  
    A `Person` holds identity; `Worker` represents workforce role; `Work Relationship` links to a Legal Employer (Employee/Contingent Worker); `Assignment` captures date-effective job, department, location, and manager.
21. **How do `q=`, `finder=`, `expand=`, and `fields=` differ?**  
    `q=` filters attributes; `finder=` invokes predefined server queries (e.g., `findByAbsStartAndEndDate`); `expand=` embeds child resources; `fields=` selects only needed columns.
22. **What causes `GET /workers` to return `200 OK` with `items: []`?**  
    Most commonly missing **Data Security Policy** (Person Security Profile) for the integration user, or an overly narrow effective date/filter!
23. **How do you verify a Fusion REST endpoint before building?**  
    Call `GET /<resource>/describe` (automated here in `scripts/validate-oracle-endpoints.py`) and check Oracle's release-specific REST API docs.
24. **Why might `POST /absences` succeed in mock but fail in real Fusion?**  
    Customer pods frequently require extra fields (absence reason, DFFs, entry units, workflow rules, eligibility profiles) or enforce payroll lock periods.
25. **What is `o:errorDetails`?**  
    Oracle Fusion's RFC-7807-style error array containing structured field-level `title` and `detail` diagnostics.
26. **When should you use REST vs. HDL (HCM Data Loader)?**  
    REST for real-time single/low-volume transactions; HDL for bulk migration, mass updates, or complex multi-object loads.

## C. Model Context Protocol (MCP)
27. **What is MCP and why use it?**  
    An open JSON-RPC protocol standardizing how AI agents discover and invoke external tools, resources, and prompts securely without custom per-model glue code.
28. **How do you expose HCM functions as MCP tools?**  
    Expose small, business-oriented tools (`get_employee_profile`, `create_employee_absence`) with clear descriptions, Pydantic JSON schemas, and semantic outputs — delegating execution to the integration/OIC layer.
29. **Why avoid a single `do_anything_in_hcm()` MCP tool?**  
    Hurts LLM selection accuracy, prevents per-tool RBAC, obscures observability, complicates testing, and increases blast radius.
30. **Explain MCP Semantic Mapping.**  
    Translating ERP-specific names (`PersonNumber`, `DepartmentName`, `AssignmentStatusType`) into stable, business-clear AI fields (`employee_id`, `department`, `employment_status`).
31. **stdio vs. Streamable HTTP transport in MCP?**  
    `stdio` runs locally as a subprocess (Claude Desktop/Cursor); **Streamable HTTP** (`/mcp`) is the modern remote transport behind API gateways/auth middleware.
32. **Why keep the MCP server thin?**  
    All orchestration, RBAC, retries, and HCM coupling remain reusable in OIC/integration layer for non-AI consumers too (web apps, mobile, Postman).
33. **How do you handle write actions safely in MCP?**  
    Require two-step confirmation (`confirmed=false` preview → human confirms → `confirmed=true`), write-specific scopes, and `Idempotency-Key`.

## D. Security & OAuth 2.0
34. **Distinguish Authentication from Authorization.**  
    Authentication verifies identity (`401` on failure); Authorization verifies permission to access a specific resource/employee (`403` on failure).
35. **Why shouldn't you trust an `employee_id` passed by the AI alone?**  
    Prompt injection or hallucination could request another worker's data. Always authorize the target ID against the authenticated caller's token server-side!
36. **What are the two security boundaries in this architecture?**  
    (1) AI/MCP Client → MCP Server/Integration Layer (user context & RBAC); (2) Integration Layer/OIC → Oracle Fusion HCM (service OAuth 2.0 credentials).
37. **Compare OAuth 2.0 Client Credentials vs. JWT User Assertion in Oracle Fusion.**  
    Client Credentials uses client ID/secret (good for service-to-service OIC); **JWT User Assertion** signs an RS256 assertion with a private key representing an IAM user (Oracle's recommended pattern for Fusion REST APIs!).
38. **Why prefer OAuth 2.0 over Basic Auth?**  
    Short-lived scoped tokens, no static password reuse, instant revocation, key rotation, and better auditability.
39. **What PII/secrets must NEVER appear in MCP outputs or logs?**  
    Passwords, access tokens, client secrets, private keys, DOB/SSN/national IDs, bank details, and raw document attachments.
40. **How should tokens be cached?**  
    Cache in memory/secure store and proactively refresh ~60s before `exp` (and retry once on unexpected `401` after forced refresh).

## E. Error Handling, Retry, Idempotency & Pagination
41. **What happens if an HCM `POST /absences` times out?**  
    The transaction may already have committed server-side! Never blindly retry — query by `Idempotency-Key` first to reconcile state.
42. **How do you prevent duplicate leave requests?**  
    Deterministic `Idempotency-Key` (`LEAVE-{emp}-{start}-{end}`), server-side uniqueness/idempotency store, overlapping-date conflict check (`409`), and reconciliation on timeout.
43. **How do you handle `429 Too Many Requests`?**  
    Retry with exponential backoff + jitter, honoring the `Retry-After` header, bounded by `RETRY_MAX_ATTEMPTS`.
44. **Which HTTP status codes should NEVER be blindly retried?**  
    `400` (bad input), `401` (auth failed), `403` (forbidden), `404` (not found), `409` (business conflict).
45. **How does `hasMore` pagination work in Fusion REST?**  
    Fetch `limit=N&offset=0`; while `hasMore == true`, increment `offset += N` (with a safety `max_pages` cap).

## F. Postman, SIT/UAT & Production Support
46. **How do you automate workflow validation in Postman?**  
    Chain requests via `pm.environment.set()` (extract `userToken`, `personId`, `assignmentId`, `absenceId`), assert status/schemas/headers in Tests, and run via Collection Runner or `newman` in CI.
47. **What is the difference between SIT and UAT?**  
    SIT validates technical integration contracts, retries, auth, pagination, and error handling across systems; UAT validates real business workflows with end users.
48. **Why propagate `X-Correlation-Id` end to end?**  
    Lets support trace a single user request across AI client → MCP → OIC → Fusion HCM logs in seconds.
49. **How do you troubleshoot a sudden spike in `503` errors?**  
    Check Fusion/OIC pod maintenance windows, inspect correlation IDs & retry counts, verify backoff isn't causing retry storms, and consider circuit breaking.
50. **What if an employee asks an ambiguous leave question ("apply leave tomorrow")?**  
    The tool/agent should gather missing parameters (leave type, exact dates) and show a `confirmation_required` preview before writing.
51. **How do you design structured logs for observability without leaking PII?**  
    JSON logs containing `timestamp`, `correlationId`, `operation`, `status`, `durationMs`, `retryCount`, and `personNumber` — with automatic redaction of auth headers, tokens, secrets, and DOB.
52. **Why test with fault injection (`/mock/failure-mode`)?**  
    Proves retry, backoff, timeout reconciliation, and error normalization actually work before a real Fusion outage hits production.
53. **What makes an API contract "backward compatible"?**  
    Adding optional fields instead of renaming/removing required fields, and versioning endpoints/OIC flows (`v1.0` → `v2.0`).
54. **How would you extend this hub with Notifications or Document Upload?**  
    Add an OIC sub-process invoking Email/Slack/Teams notifications after leave submission, and expose a separate scoped tool for document upload using malware scanning & size limits.
55. **What would you validate first when moving from mock to a real Fusion pod?**  
    Run `scripts/validate-oracle-endpoints.py` (`/describe`), confirm OAuth JWT trust & Fusion data security roles, validate mandatory fields/DFFs on `POST /absences`, and run the SIT suite in a Test/Dev pod before Prod.
