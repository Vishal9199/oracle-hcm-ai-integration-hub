# Production Troubleshooting Guide

| Issue | Symptoms | Possible Causes | Investigation | Resolution | Prevention |
| --- | --- | --- | --- | --- | --- |
| **401 from HCM** | `HCM-AUTH-401`, OAuth failure | Expired token, wrong `client_secret`, bad JWT `kid`/audience | Check `oauth_token_acquired` logs & clock skew | Rotate credentials / sync NTP / clear cached token | Auto-refresh 60s pre-expiry; monitor secret expiry |
| **403 from HCM** | `HCM-AUTHZ-403` or empty `items: []` | Missing Fusion duty role or data security policy | Verify integration user roles in Fusion Security Console | Grant least-privilege REST role & Person security profile | Validate `/describe` & test non-admin user in SIT |
| **400 Validation** | `HCM-VALIDATION-001`, RFC-7807 `o:errorDetails` | Bad date format, missing DFF, invalid `absenceType` | Inspect `correlationId` payload & Fusion `/describe` | Fix field mapping or OIC Lookup (`HCM_ABSENCE_TYPE_MAP`) | Strict Pydantic validation + contract tests |
| **404 Worker** | `HCM-NOTFOUND-404` | Invalid `PersonNumber` or data-security-filtered worker | Query `/workers?q=PersonNumber='...'` with admin token | Verify employee exists & is active in target env | Friendly AI error prompt asking user to verify ID |
| **429 Throttling** | `HCM-THROTTLED-429` | Burst calls exceeding Fusion rate limits | Check `retryCount` & `Retry-After` header in logs | Backoff, reduce concurrency, add caching | Bounded retry + rate smoothing + `onlyData=true` |
| **500 HCM Error** | `HCM-SERVER-500` | Fusion pod incident or unexpected bug | Capture full `correlationId`, `o:errorDetails`, timestamp | Escalate Oracle SR with correlation ID & payload | Global fault handler + support alerting |
| **Timeout on POST** | `HCM-TIMEOUT-RECONCILE` (`504`) | Slow Fusion transaction or dropped response | Query `GET /absences?q=IdempotencyKey='...'` | Confirm if committed before resubmitting | Mandatory `Idempotency-Key` + reconciliation check |
| **Duplicate POST** | `409` or double leave deduction | Caller retried without `Idempotency-Key` | Check `absences` table for matching dates/comments | Withdraw duplicate absence in Fusion | Enforce deterministic `Idempotency-Key` |
| **Wrong Semantic Mapping** | AI shows `null` or wrong field name | Canonical key renamed without updating `semantic_mapper.py` | Compare `/integrations/*` JSON vs `/tools/*/invoke` output | Update mapper & re-run `mcp-server/tests` | Automated contract tests across all 3 layers |
| **Pagination Missing Records** | Only first 25/50 workers returned | Consumer ignored `hasMore: true` | Check `pagesFetched` & `offset` progression | Loop while `hasMore == true` | Reusable `get_all_workers_paginated()` helper |
| **Expired Caller Token** | `401 INT-AUTH-004` | Token `exp` in past | Decode JWT `exp` claim (never log full token) | Re-authenticate caller | Short TTL + automated token refresh |
| **MCP Tool Schema Mismatch** | Client rejects tool call | Old cached schema or wrong arg type (`employee_id` vs `personNumber`) | Inspect `GET /tools` or `list_tools()` | Refresh MCP client tool cache / align Pydantic model | Strict versioned tool schemas |
