# ADR-002: Tenant vs. User Identity and Enterprise SSO Model

- **Status:** Proposed (pending plan validation before Phase 1 implementation)
- **Date:** 2026-12-31
- **Context:** AgentFabric v1.2 (`d7d8c7c`) — evolving from application-layer multi-tenancy into a credible multi-tenant Enterprise AI Agent Governance & Execution Platform.
- **Supersedes / Extends:** [ADR-001-transform-to-agentfabric.md](./ADR-001-transform-to-agentfabric.md)

## 1. Context & Problem Statement

In AgentFabric v1.2 (`d7d8c7c`), multi-tenancy exists at the application layer:
- Organizations (`Tenant`) have isolated `tenant_connections` (`af_connections`) and `policies` (`af_policies`), with fail-closed `403` checks when a tenant lacks its own connection.
- Read/write APIs accept `?tenant_id=` or body `tenant_id`.

However, strict architectural inspection of the live codebase reveals **six structural identity flaws**:

1. **Identity & tenant conflation:** Controllers construct `Identity` via `_build_identity(tenant_id, user_id, role, emp_ref, claims)` from **untrusted request body/query parameters** in dev mode. Even when a JWT is present, `tenant_id` is **not** forced from the token's `tid`/`tenant_id` claim.
2. **Flat `Identity` model:** `agentfabric/domain/identity.py` has only `Tenant`, `Identity`, and `Agent` — no first-class `User`, `Role`, `Group`, `EmployeeIdentity`, `ManagerRelationship`, `AgentIdentity`, `ServiceIdentity`, or `IdentityContext`, and no user lifecycle state (`INVITED`, `ACTIVE`, `SUSPENDED`, `DISABLED`, `DEPROVISIONED`).
3. **Hardcoded manager graph:** `_build_identity()` hardcodes `managed_employee_refs = {"100100", "100101", "5514"}` for any caller claiming `role == "manager"` — mixing synthetic mock IDs and a dev-pod ID instead of resolving a real tenant-scoped hierarchy.
4. **Missing Separation of Duties (SoD):** `ApprovalEngine.approve()` does not block `requested_by == approver_id`, does not authorize the approver's role/relationship against the approval type (`MANAGER_APPROVAL`, `HR_APPROVAL`, `ADMIN_APPROVAL`, `DUAL_APPROVAL`), and accepts an untrusted `actor_id` string.
5. **Single global audit chain & global tool registry:** `AuditTrail` chains events globally across tenants (preventing independent tenant verification/export), and `CapabilityRegistry`/`ToolRegistry` lack `tenant_id` scoping.
6. **Non-OIDC auth & missing RLS/SecretProvider:** Authentication currently uses a custom HS256 HMAC check (`_verify_bearer_if_required`) optional in dev; `001_initial_postgres.sql` has no identity/hierarchy tables and no PostgreSQL Row-Level Security (RLS) policies; `Connection.secret_ref` is metadata only without a `SecretProvider` abstraction.

## 2. Decision

We will introduce **two strictly separate security dimensions** across AgentFabric v2 without rewriting the working v1 platform:

1. **Dimension 1 — Tenant Isolation (Organization / Customer boundary):**
   - A `Tenant` represents an organization (e.g., `acme`, `northstar`), **never** an individual employee.
   - `tenant_id` is derived exclusively from a **verified identity token** (OIDC/OAuth JWT) or, in explicit `LOCAL_DEMO_AUTH=true` dev mode, from a verified local session identity — **never** overridden by arbitrary request body/query parameters.
2. **Dimension 2 — User Identity & Authorization (Individual within a Tenant):**
   - Every human belongs to a tenant as a `User` with a lifecycle status (`INVITED` → `ACTIVE` → `SUSPENDED` → `DISABLED` → `DEPROVISIONED`).
   - Authentication is delegated to an **OIDC/OAuth Identity Provider** interface (`IdentityProvider`: Microsoft Entra ID, Okta, OCI IAM Identity Domains, Auth0, or generic OIDC/JWKS). Password authentication is **not** built into AgentFabric's production architecture.
   - For local offline development/tests only, `LOCAL_DEMO_AUTH=true` provides deterministic signed local identities clearly flagged as dev-only.
   - Every authenticated request produces a canonical immutable **`IdentityContext`** carrying: `tenant_id`, `user_id`, `employee_id`, `roles`, `groups`, `manager_id`, `claims`, `authentication_method`, `session_id`, `agent_id`, and `service_identity`.
   - **Delegated Agent Authority:** Human principal (`user_id`) and acting agent (`agent_id`) are **never** merged. Agents act strictly *on behalf of* the human principal and cannot gain privileges the human lacks.
3. **5-Layer Authorization Pipeline (Default-Deny):**
   - Layer 1: **Tenant Isolation** (`token.tenant_id == resource.tenant_id == connection.tenant_id`)
   - Layer 2: **Role-Based Access Control** (`EMPLOYEE`, `MANAGER`, `DIRECTOR`, `HR_ADMIN`, `TENANT_ADMIN`, `PLATFORM_ADMIN` — note `TENANT_ADMIN` ≠ `PLATFORM_ADMIN`)
   - Layer 3: **Relationship-Based Access Control** (`ManagerRelationship` graph supporting self, direct report, indirect report depth, and peer denial)
   - Layer 4: **Policy-Based Authorization** (tenant-scoped rules, `PlanValidator`, risk escalation, Separation of Duties `requester_user_id != approver_user_id`)
   - Layer 5: **Field-Level Data Classification & Redaction** (`PUBLIC`, `INTERNAL`, `CONFIDENTIAL`, `SENSITIVE`, `RESTRICTED`) applied *before* data reaches an AI agent or UI.
4. **Backwards-Compatible Strangler-Fig Migration:**
   - Preserve the existing `Identity` class as a compatibility wrapper / adapter to `IdentityContext` during Phases 1–5 so all **48 existing tests** continue passing at every step.
   - Keep `OracleHCMConnector`, legacy `:8001–:8004` services, MCP FastMCP server, `ServiceNowConnector`, and deterministic no-paid-LLM mode completely intact.

## 3. Target Flow

```text
Employee / Manager / Tenant Admin / FDE
   │
   ▼
Enterprise IdP (Entra ID / Okta / OCI IAM / Auth0)  [or LOCAL_DEMO_AUTH=true in dev]
   │  OIDC / OAuth 2.0 (ID / Access Token)
   ▼
AuthN Middleware  (validates iss, aud, sig/JWKS, exp, tenant_id, user_id, roles, claims)
   │  rejects inactive / suspended / disabled / deprovisioned users
   ▼
Immutable IdentityContext (tenant_id, user_id, employee_id, roles, groups,
                           manager_id, agent_id, service_identity, session_id)
   │
   ▼
5-Layer Authorization + PlanValidator + Policy + Risk + Approval (SoD)
   │
   ▼
Execution Engine (tenant-scoped SecretProvider + Connector) → Verify / Reconcile → Per-Tenant Audit
```

## 4. Alternatives Considered

| Alternative | Why Rejected |
| --- | --- |
| Keep tenant-per-request-param and add more `if` checks | Fails security review: any client can spoof `tenant_id`, `role`, or `employee_ref`. |
| Build username/password auth inside AgentFabric | Creates credential-storage liability and fights enterprise SSO adoption. |
| Model each employee as a tenant | Completely wrong SaaS boundary; breaks shared org policies, connectors, and manager graphs. |
| Rewrite AgentFabric from scratch into v2 | High risk of breaking 48 verified tests, live Fusion integration, and MCP stack. |

## 5. Consequences

### Positive
- Clear SaaS security boundary between organizations (`Tenant`) and individuals (`User`).
- Real Separation of Duties (`requester != approver`) and auditable delegated agent execution (`user_id` + `agent_id`).
- Clean upgrade path to Microsoft Entra ID, Okta, OCI IAM Identity Domains, Auth0, and PostgreSQL RLS.
- Role-appropriate experiences (`Employee`, `Manager`, `Tenant Admin`, `FDE`) instead of one admin-only console.

### Trade-Offs / Costs
- Requires schema migration (both SQLite local store and PostgreSQL `001_initial_postgres.sql` → `002_identity_rls.sql`).
- Legacy tests and demo scripts sending raw `role`/`tenant_id` in JSON require explicit `LOCAL_DEMO_AUTH=true` compatibility mode (disabled in `PROD`).
- Full IdP integration, external Vaults, and live PostgreSQL RLS cannot be declared "production-verified" until tested against real cloud infrastructure.
