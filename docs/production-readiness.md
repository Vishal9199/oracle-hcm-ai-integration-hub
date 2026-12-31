# AgentFabric v2 — Production Readiness Matrix

> **Honesty Rule:** Nothing in this table is claimed as production-verified unless backed by live execution and tests. Every capability is labeled **`Implemented`**, **`Prototype`**, **`Blueprint`**, or **`Not tested`**.

| Area | Status | What Exists Today | Required Before External Production SaaS |
| --- | --- | --- | --- |
| **Tenant vs. User Identity Domain** | **Implemented** | `User`, `Role`, `Group`, `EmployeeIdentity`, `ManagerRelationship`, `AgentIdentity`, `ServiceIdentity`, immutable `IdentityContext`, `UserStatus` lifecycle (`agentfabric/domain/identity.py`) | Wire SCIM 2.0 / automated IdP directory sync for real-time deprovisioning |
| **SSO / OIDC Authentication** | **Prototype** | Provider-agnostic `GenericOIDCProvider` (RS256/JWKS, `iss`/`aud`/`exp`/sig/`tenant_id`/`sub`), presets for Entra ID / Okta / OCI IAM / Auth0; dev-only `LocalDemoAuthProvider` strictly blocked in `ENVIRONMENT=prod` | Connect and test against a live enterprise IdP tenant; enforce mandatory Bearer auth on **all** endpoints (drop optional dev fallback) |
| **Manager Hierarchy & AuthZ** | **Implemented** | Cycle-safe, effective-date-aware `ManagerGraph` + 5-layer default-deny `AuthorizationEngine` + `PlanValidator` + `TENANT_ADMIN` ≠ `PLATFORM_ADMIN` | Sync real reporting edges from Oracle Fusion HCM `workRelationships.assignments` |
| **Separation of Duties (SoD)** | **Implemented** | `ApprovalEngine.approve()` enforces `requester != approver`, active status, tenant match, role/manager-graph authority, and 2 distinct approvers for `DUAL_APPROVAL` | Add configurable SLA escalation timers and email/Slack/Teams approval webhooks |
| **Field-Level Data Classification & PII** | **Implemented** | 5-tier classification (`PUBLIC`/`INTERNAL`/`CONFIDENTIAL`/`SENSITIVE`/`RESTRICTED`) + recursive `filter_payload_for_identity()` redacting fields before AI/UI exposure | Attach classifier automatically to every connector `normalize()` response across all endpoints |
| **Secrets Management** | **Blueprint** | `SecretProvider` ABC + `LocalEnvironmentSecretProvider` (`env://`) + `InMemorySecretProvider`; DB stores `secret_ref` only. `AzureKeyVaultProvider` / `AWSSecretsManagerProvider` / `OCIVaultProvider` fail loudly with `NotImplementedError` | Wire a live Vault SDK, enforce automated rotation, remove shared local `.env` credentials |
| **PostgreSQL & Row-Level Security (RLS)** | **Blueprint** | `001_initial_postgres.sql` + `002_identity_rls.sql` (`ENABLE` + `FORCE ROW LEVEL SECURITY` using `app.current_tenant_id`) | Provision managed PostgreSQL, wire asyncpg/SQLAlchemy repo, run cross-tenant RLS integration tests against real PG |
| **Audit Trail & Retention** | **Implemented (local) / Blueprint (per-tenant)** | SHA-256 hash-chained `AuditTrail`, persisted in SQLite (`af_audit_events`), verified via `/audit/verify` | Split into independent per-tenant hash chains, ship immutable copies to WORM/S3 Object Lock, define retention TTLs |
| **Oracle Fusion HCM Connector** | **Implemented (read-only live verified)** | Real `OracleHCMClient` (`REST-Framework-Version: 4`, `expand=`, `/planBalances`, `/performanceGoals`, `assignedToNumber`, RFC-7807 parsing, live `/describe`) | Rotate dev Basic Auth to `oauth_jwt_assertion`, configure customer mandatory DFFs, execute verified write test (`POST /absences`) in UAT |
| **Oracle Integration Cloud (OIC Gen 3)** | **Blueprint / Not tested live** | `ORCHESTRATION_MODE=oic` routing client, DVM CSV lookups, exported OpenAPI 3.0 spec, translation guide | Import into a live OIC Gen 3 tenant and run end-to-end SIT |
| **ServiceNow Connector (2nd System)** | **Local Mock / Not tested live** | Implements full `EnterpriseConnector` ABC & canonical semantic mapping | Configure live ServiceNow PDI/instance + OAuth2 |
| **AI Red-Team & Evals** | **Implemented** | 7 functional metrics + adversarial red-team suite (`agentfabric/evals/`) + `scripts/fde-eval.py` (`12/12`, `100%` write gate) | Add continuous scheduled red-team regression against real LLM providers when enabled |
| **Role-Aware Web Portal** | **Prototype** | Single-file `agentfabric/console/index.html` with XSS escaping, persona switcher, Identity Bar, Employee/Manager/Tenant Admin/FDE views, AI Action Review, Users & Org Tree | Migrate to React/TypeScript SPA with CSP headers, CSRF protection, and OIDC Authorization Code + PKCE flow |
| **Rate Limiting & mTLS** | **Not tested** | Downstream `429` handling & circuit breaker exist in `integration-service` | Add API Gateway ingress rate limiting (per-tenant/per-user), WAF, and mTLS between services |
| **HA, Backups & Disaster Recovery** | **Not tested** | Stateless FastAPI design + SQLite persistence locally | Multi-AZ Kubernetes/ECS deployment, automated PG backups + PITR drills, Redis HA cluster |
| **Monitoring & Alerting** | **Prototype** | Structured JSON logs (PII-redacted), OpenTelemetry-compatible `TraceSpan`, `/health?deep=true`, `/traces` | Export OTLP traces/metrics to Datadog/Grafana/Prometheus with SLO paging alerts |
| **Security & Dependency Scanning** | **Prototype** | GitHub Actions CI runs pytest, preflight, evals, Newman; secret-free repo hygiene | Add `pip-audit`/`safety`, Bandit/Semgrep SAST, SBOM generation, container image scanning (Trivy), external pentest |
| **Data Residency & Compliance** | **Not tested** | Tenant-scoped models support regional deployment design | Regional PG/Vault placement, GDPR/DPDP deletion workflows, SOC 2 Type II evidence collection |
| **Incident Response** | **Prototype** | `docs/runbook.md` and `docs/troubleshooting.md` (12 runbooks) | On-call escalation, automated breach notification playbooks, chaos testing |

---

## Verified Automated Test Baseline (2026-12-31)
- **Pytest total: `68 / 68 PASSED`** (`scripts/run-tests.ps1`):
  - `mock-hcm-api`: **11**
  - `integration-service`: **11**
  - `mcp-server`: **5**
  - `agentfabric`: **41** (includes domain purity, multi-tenancy, OIDC/SSO, persistence/RLS blueprint, `ManagerGraph`, 5-layer `AuthorizationEngine`, `PlanValidator`, SoD approvals, Employee/Manager/Tenant Admin APIs, AI Action Review, 5-tier data classification, `SecretProvider`)
- **Postman / Newman:** `22 / 22` requests, `42 / 42` assertions *(historical baseline from v1; re-run whenever legacy routes change)*
- **Live Oracle Fusion Cloud HCM:** Read-only verified (`8/8` `/describe`, `5/5` orchestration flows, zero writes executed)
