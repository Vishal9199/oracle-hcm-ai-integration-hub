-- AgentFabric Production PostgreSQL Schema Migration (001_initial_postgres.sql)
-- Clean separation of: tenant data, configuration, transactions, audit, evaluations.

CREATE TABLE IF NOT EXISTS tenants (
    tenant_id       VARCHAR(64) PRIMARY KEY,
    name            VARCHAR(128) NOT NULL,
    environment     VARCHAR(16) NOT NULL DEFAULT 'DEV',
    status          VARCHAR(32) NOT NULL DEFAULT 'APPROVED',
    execution_mode  VARCHAR(16) NOT NULL DEFAULT 'LIVE',
    settings_json   JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS connections (
    connection_id   VARCHAR(64) PRIMARY KEY,
    tenant_id       VARCHAR(64) NOT NULL REFERENCES tenants(tenant_id),
    connector_id    VARCHAR(64) NOT NULL,
    environment     VARCHAR(16) NOT NULL,
    base_url        TEXT NOT NULL,
    auth_mode       VARCHAR(64) NOT NULL,
    secret_ref      TEXT,
    status          VARCHAR(32) NOT NULL DEFAULT 'UNKNOWN',
    config_json     JSONB NOT NULL DEFAULT '{}'::jsonb,
    last_checked_at TIMESTAMPTZ
);

CREATE TABLE IF NOT EXISTS capabilities (
    capability_id   VARCHAR(128) PRIMARY KEY,
    connector_id    VARCHAR(64) NOT NULL,
    name            VARCHAR(128) NOT NULL,
    entity          VARCHAR(64) NOT NULL,
    access_mode     VARCHAR(16) NOT NULL,
    lifecycle_status VARCHAR(32) NOT NULL DEFAULT 'DRAFT',
    input_schema    JSONB NOT NULL DEFAULT '{}'::jsonb,
    policy_template JSONB NOT NULL DEFAULT '{}'::jsonb,
    promotion_json  JSONB NOT NULL DEFAULT '{}'::jsonb
);

CREATE TABLE IF NOT EXISTS policies (
    policy_id       VARCHAR(128) PRIMARY KEY,
    tenant_id       VARCHAR(64) NOT NULL REFERENCES tenants(tenant_id),
    name            VARCHAR(128) NOT NULL,
    version         VARCHAR(32) NOT NULL,
    environment     VARCHAR(16) NOT NULL,
    lifecycle_status VARCHAR(32) NOT NULL DEFAULT 'DRAFT',
    rules_json      JSONB NOT NULL,
    deny_by_default BOOLEAN NOT NULL DEFAULT TRUE,
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS approvals (
    approval_id        VARCHAR(64) PRIMARY KEY,
    tenant_id          VARCHAR(64) NOT NULL REFERENCES tenants(tenant_id),
    transaction_id     VARCHAR(64),
    action_id          VARCHAR(128) NOT NULL,
    approval_type      VARCHAR(32) NOT NULL,
    status             VARCHAR(32) NOT NULL DEFAULT 'PENDING',
    requested_by       VARCHAR(128) NOT NULL,
    approvers_required INT NOT NULL DEFAULT 1,
    approved_by        JSONB NOT NULL DEFAULT '[]'::jsonb,
    denied_by          VARCHAR(128),
    reason             TEXT,
    requested_at       TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    expires_at         TIMESTAMPTZ NOT NULL,
    decided_at         TIMESTAMPTZ
);

CREATE TABLE IF NOT EXISTS transactions (
    transaction_id          VARCHAR(64) PRIMARY KEY,
    tenant_id               VARCHAR(64) NOT NULL REFERENCES tenants(tenant_id),
    user_id                 VARCHAR(128) NOT NULL,
    agent_id                VARCHAR(64) NOT NULL,
    action                  VARCHAR(128) NOT NULL,
    connector               VARCHAR(64) NOT NULL,
    input_hash              VARCHAR(64) NOT NULL,
    approval_id             VARCHAR(64),
    policy_result           VARCHAR(32) NOT NULL,
    risk_level              VARCHAR(16) NOT NULL,
    execution_status        VARCHAR(32) NOT NULL,
    execution_mode          VARCHAR(16) NOT NULL,
    external_transaction_id VARCHAR(128),
    verification_status     VARCHAR(32) NOT NULL,
    correlation_id          VARCHAR(128) NOT NULL,
    idempotency_key         VARCHAR(128),
    error                   TEXT,
    retry_count             INT NOT NULL DEFAULT 0,
    created_at              TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at              TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_tx_tenant_idem ON transactions(tenant_id, idempotency_key);

-- Append-oriented tamper-aware audit log (hash-chained)
CREATE TABLE IF NOT EXISTS audit_events (
    seq             BIGSERIAL PRIMARY KEY,
    event_id        VARCHAR(64) UNIQUE NOT NULL,
    tenant_id       VARCHAR(64) NOT NULL,
    event_type      VARCHAR(64) NOT NULL,
    actor_id        VARCHAR(128) NOT NULL,
    transaction_id  VARCHAR(64),
    correlation_id  VARCHAR(128),
    trace_id        VARCHAR(64),
    span_id         VARCHAR(64),
    details_json    JSONB NOT NULL DEFAULT '{}'::jsonb,
    prev_hash       VARCHAR(64) NOT NULL,
    event_hash      VARCHAR(64) NOT NULL,
    timestamp       TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS evaluations (
    run_id          VARCHAR(64) PRIMARY KEY,
    tenant_id       VARCHAR(64) NOT NULL,
    eval_type       VARCHAR(32) NOT NULL,
    score_pct       DOUBLE PRECISION NOT NULL,
    report_json     JSONB NOT NULL,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
