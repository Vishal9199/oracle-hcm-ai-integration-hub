-- AgentFabric v2 PostgreSQL Migration Blueprint (002_identity_rls.sql)
-- Adds Tenant-scoped Users, Roles, Groups, Manager Hierarchy, Agent Identities, Sessions,
-- and PostgreSQL Row-Level Security (RLS) so isolation is enforced at the DATABASE layer,
-- not solely by application-layer `WHERE tenant_id = ...`.
--
-- Usage per request transaction in production:
--   SET LOCAL app.current_tenant_id = '<verified_tenant_id_from_oidc_token>';
--
-- NOTE: This migration is a production blueprint; local dev runs on SQLite.

CREATE TABLE IF NOT EXISTS users (
    tenant_id       VARCHAR(64) NOT NULL REFERENCES tenants(tenant_id),
    user_id         VARCHAR(128) NOT NULL,
    email           VARCHAR(256) NOT NULL,
    display_name    VARCHAR(128) NOT NULL,
    idp_subject     VARCHAR(256),
    employee_id     VARCHAR(64),
    manager_id      VARCHAR(128),
    department      VARCHAR(128),
    status          VARCHAR(32) NOT NULL DEFAULT 'INVITED'
                    CHECK (status IN ('INVITED', 'ACTIVE', 'SUSPENDED', 'DISABLED', 'DEPROVISIONED')),
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (tenant_id, user_id),
    UNIQUE (tenant_id, email)
);

CREATE TABLE IF NOT EXISTS roles (
    tenant_id       VARCHAR(64) NOT NULL REFERENCES tenants(tenant_id),
    role_code       VARCHAR(64) NOT NULL,
    display_name    VARCHAR(128) NOT NULL,
    description     TEXT NOT NULL DEFAULT '',
    permissions     JSONB NOT NULL DEFAULT '[]'::jsonb,
    is_system_role  BOOLEAN NOT NULL DEFAULT FALSE,
    PRIMARY KEY (tenant_id, role_code)
);

CREATE TABLE IF NOT EXISTS user_roles (
    tenant_id       VARCHAR(64) NOT NULL,
    user_id         VARCHAR(128) NOT NULL,
    role_code       VARCHAR(64) NOT NULL,
    PRIMARY KEY (tenant_id, user_id, role_code),
    FOREIGN KEY (tenant_id, user_id) REFERENCES users(tenant_id, user_id) ON DELETE CASCADE,
    FOREIGN KEY (tenant_id, role_code) REFERENCES roles(tenant_id, role_code) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS groups (
    tenant_id       VARCHAR(64) NOT NULL REFERENCES tenants(tenant_id),
    group_id        VARCHAR(64) NOT NULL,
    name            VARCHAR(128) NOT NULL,
    idp_group_ref   VARCHAR(256),
    roles_json      JSONB NOT NULL DEFAULT '[]'::jsonb,
    PRIMARY KEY (tenant_id, group_id)
);

CREATE TABLE IF NOT EXISTS user_groups (
    tenant_id       VARCHAR(64) NOT NULL,
    user_id         VARCHAR(128) NOT NULL,
    group_id        VARCHAR(64) NOT NULL,
    PRIMARY KEY (tenant_id, user_id, group_id),
    FOREIGN KEY (tenant_id, user_id) REFERENCES users(tenant_id, user_id) ON DELETE CASCADE,
    FOREIGN KEY (tenant_id, group_id) REFERENCES groups(tenant_id, group_id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS manager_relationships (
    tenant_id         VARCHAR(64) NOT NULL,
    user_id           VARCHAR(128) NOT NULL,
    manager_user_id   VARCHAR(128) NOT NULL,
    relationship_type VARCHAR(32) NOT NULL DEFAULT 'LINE_MANAGER',
    effective_from    TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    effective_to      TIMESTAMPTZ,
    PRIMARY KEY (tenant_id, user_id, manager_user_id),
    CHECK (user_id <> manager_user_id),
    FOREIGN KEY (tenant_id, user_id) REFERENCES users(tenant_id, user_id) ON DELETE CASCADE,
    FOREIGN KEY (tenant_id, manager_user_id) REFERENCES users(tenant_id, user_id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS agent_identities (
    tenant_id            VARCHAR(64) NOT NULL REFERENCES tenants(tenant_id),
    agent_id             VARCHAR(64) NOT NULL,
    name                 VARCHAR(128) NOT NULL,
    allowed_capabilities JSONB NOT NULL DEFAULT '[]'::jsonb,
    execution_mode       VARCHAR(16) NOT NULL DEFAULT 'LIVE',
    model_provider       VARCHAR(64) NOT NULL DEFAULT 'deterministic',
    status               VARCHAR(32) NOT NULL DEFAULT 'PUBLISHED',
    PRIMARY KEY (tenant_id, agent_id)
);

CREATE TABLE IF NOT EXISTS sessions (
    session_id      VARCHAR(128) PRIMARY KEY,
    tenant_id       VARCHAR(64) NOT NULL,
    user_id         VARCHAR(128) NOT NULL,
    auth_method     VARCHAR(64) NOT NULL,
    expires_at      TIMESTAMPTZ NOT NULL,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    FOREIGN KEY (tenant_id, user_id) REFERENCES users(tenant_id, user_id) ON DELETE CASCADE
);

-- Separate human principal (user_id) from delegated agent (agent_id) in audit trail
ALTER TABLE audit_events ADD COLUMN IF NOT EXISTS user_id VARCHAR(128);
ALTER TABLE audit_events ADD COLUMN IF NOT EXISTS agent_id VARCHAR(64);
ALTER TABLE audit_events ADD COLUMN IF NOT EXISTS service_identity VARCHAR(64);

-- Scope approvals to verified requester/approver identities for Separation of Duties
ALTER TABLE approvals ADD COLUMN IF NOT EXISTS requester_user_id VARCHAR(128);
ALTER TABLE approvals ADD COLUMN IF NOT EXISTS approver_user_id VARCHAR(128);
ALTER TABLE approvals ADD COLUMN IF NOT EXISTS separation_of_duties BOOLEAN NOT NULL DEFAULT TRUE;

-- =============================================================================
-- POSTGRESQL ROW-LEVEL SECURITY (RLS) — HARD DATABASE-LAYER TENANT ISOLATION
-- =============================================================================

DO $$
DECLARE
    tbl TEXT;
BEGIN
    FOREACH tbl IN ARRAY ARRAY[
        'connections',
        'policies',
        'approvals',
        'transactions',
        'audit_events',
        'evaluations',
        'users',
        'roles',
        'user_roles',
        'groups',
        'user_groups',
        'manager_relationships',
        'agent_identities',
        'sessions'
    ]
    LOOP
        EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY;', tbl);
        EXECUTE format('ALTER TABLE %I FORCE ROW LEVEL SECURITY;', tbl);
        EXECUTE format('DROP POLICY IF EXISTS tenant_isolation ON %I;', tbl);
        EXECUTE format(
            'CREATE POLICY tenant_isolation ON %I USING (tenant_id = current_setting(''app.current_tenant_id'', true)) WITH CHECK (tenant_id = current_setting(''app.current_tenant_id'', true));',
            tbl
        );
    END LOOP;
END $$;
