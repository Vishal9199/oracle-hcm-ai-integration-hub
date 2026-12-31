# ADR-001: Transform Oracle HCM AI Integration Hub into AgentFabric

- **Status:** Proposed (Ready for Phase 1 approval)
- **Date:** 2026-12-31
- **Context:** See [`docs/product-architecture.md`](../product-architecture.md) and existing vertical ADRs in [`docs/architecture-decisions.md`](../architecture-decisions.md)

## Context
The repository currently implements **Oracle HCM AI Integration Hub** — a well-tested, Oracle-specific integration hub with a real `FastMCP` server, a live read-only-verified Oracle Fusion HCM REST client, OIC-style orchestration, resilience patterns, RBAC, Postman automation, CI, and FDE scripts.

While strong as an Oracle consultant portfolio project, Oracle concepts (`PersonNumber`, `leave_service`, `hcm_client`) are coupled directly into orchestration and MCP layers, and governance concerns (policy, risk, approval, transaction journal, audit, multi-tenancy) are not generalized platform primitives.

## Decision
Evolve the repository incrementally (using the **strangler-fig pattern**) into **AgentFabric — Enterprise AI Action & Integration Control Plane** (*"Connect. Govern. Approve. Execute. Audit."*):

1. Introduce a vendor-agnostic core package `agentfabric/` with pure typed domain models (`domain/`), a Universal Connector SDK (`connectors/`), Capability & Tool Registry (`registry/`), Semantic Layer (`semantic/`), explicit Policy/Risk/Approval engines (`governance/`), Execution/Reconciliation/Transaction Journal/Audit Trail (`execution/`), Model-agnostic Agent Runtime (`runtime/`), Evaluation & Red-Team platform (`evals/`), Storage abstraction (`storage/`), and FDE Console (`console/`).
2. Migrate **Oracle HCM** behind `connectors/oracle_hcm/` and **OIC Gen 3** behind `connectors/orchestration/oic/` by **wrapping** existing tested code rather than rewriting it.
3. Prove platform agnosticism with a **second connector (`connectors/servicenow/`)** running through the exact same Policy, Risk, Approval, Transaction Journal, and Audit pipeline.
4. Keep **MCP** as a thin protocol gateway (`mcp-server/`) exposing `tools`, `resources`, and `prompts` — **never** allowing any AI agent or MCP tool to execute writes bypassing `Policy → Risk → Approval → Execution`.
5. Keep **local deterministic mode** (zero paid LLM key, zero Docker, SQLite dev storage) working alongside **production-ready abstractions** (PostgreSQL repository + migrations, Redis-ready cache, OAuth/OIDC, OpenTelemetry-compatible tracing).

## Alternatives Considered
- **Option A — Rewrite from scratch in a new repo:** Rejected; discards working live-verified Oracle Fusion logic, 27 passing tests, Postman suite, and OIC artifacts.
- **Option B — Keep adding features inside `integration-service/`:** Rejected; deepens Oracle coupling and blocks multi-connector SaaS evolution.
- **Option C — Wrap existing vertical behind `agentfabric/` abstractions (Chosen):** Preserves 100% of working behavior while cleanly isolating platform governance from enterprise connectors.

## Consequences
### Positive
- Becomes a true multi-tenant, multi-connector Enterprise AI Action Gateway foundation.
- Reuses all existing Oracle HCM resilience, live schema lessons, and OIC artifacts.
- Enables FDE zero-code onboarding, Action Replay, Shadow Mode, AI Red-Teaming, and tamper-aware auditing.
- Keeps existing 27 pytest tests & Newman suite green throughout migration.

### Trade-Offs / Risks
- Temporary dual structure (`agentfabric/` alongside legacy `integration-service/` and `mock-hcm-api/`) until migration finishes.
- Requires disciplined phase-by-phase delivery (16 phases) with strict exit gates.
- External live backends (OIC Gen 3 tenant, real ServiceNow instance, hosted PostgreSQL) will be clearly labeled as adapters/mocks until actually verified live.

## Next Step
Upon approval, begin **Phase 1: Core domain abstractions** (`agentfabric/domain/` + unit tests, zero breaking changes to existing services).
