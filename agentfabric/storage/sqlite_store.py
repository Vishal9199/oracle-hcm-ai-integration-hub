"""Durable SQLite persistence for local AgentFabric Control Plane state.

Persists: tenants, approvals, pending_actions, transactions, audit_events (hash-chained),
capabilities, and evaluations — so ZERO state is lost across server restarts.
"""

import json
import sqlite3
from pathlib import Path
from typing import Any
from agentfabric.domain import (
    AgentIdentity,
    Approval,
    AuditEvent,
    Capability,
    Connection,
    Group,
    ManagerRelationship,
    Policy,
    Role,
    Tenant,
    Transaction,
    User,
)

SQLITE_SCHEMA = """
CREATE TABLE IF NOT EXISTS af_tenants (
    tenant_id TEXT PRIMARY KEY,
    payload_json TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS af_connections (
    tenant_id TEXT NOT NULL,
    connector_id TEXT NOT NULL,
    payload_json TEXT NOT NULL,
    PRIMARY KEY (tenant_id, connector_id)
);
CREATE TABLE IF NOT EXISTS af_policies (
    tenant_id TEXT PRIMARY KEY,
    payload_json TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS af_capabilities (
    capability_id TEXT PRIMARY KEY,
    payload_json TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS af_approvals (
    approval_id TEXT PRIMARY KEY,
    tenant_id TEXT NOT NULL,
    payload_json TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS af_pending_actions (
    approval_id TEXT PRIMARY KEY,
    tenant_id TEXT NOT NULL,
    payload_json TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS af_transactions (
    transaction_id TEXT PRIMARY KEY,
    tenant_id TEXT NOT NULL,
    payload_json TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS af_audit_events (
    seq INTEGER PRIMARY KEY AUTOINCREMENT,
    event_id TEXT UNIQUE NOT NULL,
    tenant_id TEXT NOT NULL,
    prev_hash TEXT NOT NULL,
    event_hash TEXT NOT NULL,
    payload_json TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS af_evaluations (
    run_id TEXT PRIMARY KEY,
    eval_type TEXT NOT NULL,
    payload_json TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS af_users (
    tenant_id TEXT NOT NULL,
    user_id TEXT NOT NULL,
    email TEXT NOT NULL,
    status TEXT NOT NULL,
    payload_json TEXT NOT NULL,
    PRIMARY KEY (tenant_id, user_id)
);
CREATE INDEX IF NOT EXISTS idx_af_users_tenant_email ON af_users(tenant_id, email);
CREATE TABLE IF NOT EXISTS af_roles (
    tenant_id TEXT NOT NULL,
    role_code TEXT NOT NULL,
    payload_json TEXT NOT NULL,
    PRIMARY KEY (tenant_id, role_code)
);
CREATE TABLE IF NOT EXISTS af_groups (
    tenant_id TEXT NOT NULL,
    group_id TEXT NOT NULL,
    payload_json TEXT NOT NULL,
    PRIMARY KEY (tenant_id, group_id)
);
CREATE TABLE IF NOT EXISTS af_manager_relationships (
    tenant_id TEXT NOT NULL,
    user_id TEXT NOT NULL,
    manager_user_id TEXT NOT NULL,
    payload_json TEXT NOT NULL,
    PRIMARY KEY (tenant_id, user_id, manager_user_id)
);
CREATE TABLE IF NOT EXISTS af_agent_identities (
    tenant_id TEXT NOT NULL,
    agent_id TEXT NOT NULL,
    payload_json TEXT NOT NULL,
    PRIMARY KEY (tenant_id, agent_id)
);
"""


class SQLiteControlPlaneStore:
    def __init__(self, db_path: str | Path = "./agentfabric_local.db") -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        with sqlite3.connect(self.db_path) as conn:
            conn.executescript(SQLITE_SCHEMA)
            conn.commit()

    def save_tenant(self, tenant: Tenant) -> None:
        with sqlite3.connect(self.db_path) as conn:
            conn.execute(
                "INSERT OR REPLACE INTO af_tenants (tenant_id, payload_json) VALUES (?, ?)",
                (tenant.tenant_id, tenant.model_dump_json()),
            )
            conn.commit()

    def load_tenants(self) -> list[Tenant]:
        with sqlite3.connect(self.db_path) as conn:
            rows = conn.execute("SELECT payload_json FROM af_tenants").fetchall()
        return [Tenant.model_validate_json(r[0]) for r in rows]

    def save_connection(self, connection: Connection) -> None:
        with sqlite3.connect(self.db_path) as conn:
            conn.execute(
                "INSERT OR REPLACE INTO af_connections (tenant_id, connector_id, payload_json) VALUES (?, ?, ?)",
                (connection.tenant_id, connection.connector_id, connection.model_dump_json()),
            )
            conn.commit()

    def load_connections(self) -> list[Connection]:
        with sqlite3.connect(self.db_path) as conn:
            rows = conn.execute("SELECT payload_json FROM af_connections").fetchall()
        return [Connection.model_validate_json(r[0]) for r in rows]

    def save_policy(self, policy: Policy) -> None:
        with sqlite3.connect(self.db_path) as conn:
            conn.execute(
                "INSERT OR REPLACE INTO af_policies (tenant_id, payload_json) VALUES (?, ?)",
                (policy.tenant_id, policy.model_dump_json()),
            )
            conn.commit()

    def load_policies(self) -> list[Policy]:
        with sqlite3.connect(self.db_path) as conn:
            rows = conn.execute("SELECT payload_json FROM af_policies").fetchall()
        return [Policy.model_validate_json(r[0]) for r in rows]

    def save_capability(self, cap: Capability) -> None:
        with sqlite3.connect(self.db_path) as conn:
            conn.execute(
                "INSERT OR REPLACE INTO af_capabilities (capability_id, payload_json) VALUES (?, ?)",
                (cap.capability_id, cap.model_dump_json()),
            )
            conn.commit()

    def load_capabilities(self) -> list[Capability]:
        with sqlite3.connect(self.db_path) as conn:
            rows = conn.execute("SELECT payload_json FROM af_capabilities").fetchall()
        return [Capability.model_validate_json(r[0]) for r in rows]

    def save_approval(self, apr: Approval) -> None:
        with sqlite3.connect(self.db_path) as conn:
            conn.execute(
                "INSERT OR REPLACE INTO af_approvals (approval_id, tenant_id, payload_json) VALUES (?, ?, ?)",
                (apr.approval_id, apr.tenant_id, apr.model_dump_json()),
            )
            conn.commit()

    def load_approvals(self) -> list[Approval]:
        with sqlite3.connect(self.db_path) as conn:
            rows = conn.execute("SELECT payload_json FROM af_approvals").fetchall()
        return [Approval.model_validate_json(r[0]) for r in rows]

    def save_pending_action(self, approval_id: str, tenant_id: str, payload: dict[str, Any]) -> None:
        with sqlite3.connect(self.db_path) as conn:
            conn.execute(
                "INSERT OR REPLACE INTO af_pending_actions (approval_id, tenant_id, payload_json) VALUES (?, ?, ?)",
                (approval_id, tenant_id, json.dumps(payload)),
            )
            conn.commit()

    def load_pending_actions(self) -> dict[str, dict[str, Any]]:
        with sqlite3.connect(self.db_path) as conn:
            rows = conn.execute("SELECT approval_id, payload_json FROM af_pending_actions").fetchall()
        return {r[0]: json.loads(r[1]) for r in rows}

    def delete_pending_action(self, approval_id: str) -> None:
        with sqlite3.connect(self.db_path) as conn:
            conn.execute("DELETE FROM af_pending_actions WHERE approval_id = ?", (approval_id,))
            conn.commit()

    def save_transaction(self, tx: Transaction) -> None:
        with sqlite3.connect(self.db_path) as conn:
            conn.execute(
                "INSERT OR REPLACE INTO af_transactions (transaction_id, tenant_id, payload_json, updated_at) VALUES (?, ?, ?, ?)",
                (tx.transaction_id, tx.tenant_id, tx.model_dump_json(), tx.updated_at.isoformat()),
            )
            conn.commit()

    def load_transactions(self, tenant_id: str | None = None) -> list[Transaction]:
        with sqlite3.connect(self.db_path) as conn:
            if tenant_id:
                rows = conn.execute(
                    "SELECT payload_json FROM af_transactions WHERE tenant_id = ? ORDER BY updated_at DESC",
                    (tenant_id,),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT payload_json FROM af_transactions ORDER BY updated_at DESC"
                ).fetchall()
        return [Transaction.model_validate_json(r[0]) for r in rows]

    def append_audit(self, event: AuditEvent) -> None:
        with sqlite3.connect(self.db_path) as conn:
            conn.execute(
                "INSERT OR IGNORE INTO af_audit_events (event_id, tenant_id, prev_hash, event_hash, payload_json) VALUES (?, ?, ?, ?, ?)",
                (event.event_id, event.tenant_id, event.prev_hash, event.event_hash, event.model_dump_json()),
            )
            conn.commit()

    def load_audit(self, tenant_id: str | None = None) -> list[AuditEvent]:
        with sqlite3.connect(self.db_path) as conn:
            if tenant_id:
                rows = conn.execute(
                    "SELECT payload_json FROM af_audit_events WHERE tenant_id = ? ORDER BY seq ASC",
                    (tenant_id,),
                ).fetchall()
            else:
                rows = conn.execute("SELECT payload_json FROM af_audit_events ORDER BY seq ASC").fetchall()
        return [AuditEvent.model_validate_json(r[0]) for r in rows]

    def save_evaluation(self, run_id: str, eval_type: str, report: dict[str, Any], created_at: str) -> None:
        with sqlite3.connect(self.db_path) as conn:
            conn.execute(
                "INSERT OR REPLACE INTO af_evaluations (run_id, eval_type, payload_json, created_at) VALUES (?, ?, ?, ?)",
                (run_id, eval_type, json.dumps(report), created_at),
            )
            conn.commit()

    def load_latest_evaluation(self, eval_type: str) -> dict[str, Any] | None:
        with sqlite3.connect(self.db_path) as conn:
            row = conn.execute(
                "SELECT payload_json FROM af_evaluations WHERE eval_type = ? ORDER BY created_at DESC LIMIT 1",
                (eval_type,),
            ).fetchone()
        return json.loads(row[0]) if row else None

    # --- Tenant-scoped Identity, Role, Group, Manager Hierarchy & Agent persistence ---

    def save_user(self, user: User) -> None:
        with sqlite3.connect(self.db_path) as conn:
            conn.execute(
                "INSERT OR REPLACE INTO af_users (tenant_id, user_id, email, status, payload_json) VALUES (?, ?, ?, ?, ?)",
                (user.tenant_id, user.user_id, user.email.lower(), user.status.value, user.model_dump_json()),
            )
            conn.commit()

    def get_user(self, tenant_id: str, user_id: str) -> User | None:
        with sqlite3.connect(self.db_path) as conn:
            row = conn.execute(
                "SELECT payload_json FROM af_users WHERE tenant_id = ? AND user_id = ?",
                (tenant_id, user_id),
            ).fetchone()
        return User.model_validate_json(row[0]) if row else None

    def get_user_by_email(self, tenant_id: str, email: str) -> User | None:
        with sqlite3.connect(self.db_path) as conn:
            row = conn.execute(
                "SELECT payload_json FROM af_users WHERE tenant_id = ? AND email = ?",
                (tenant_id, email.lower()),
            ).fetchone()
        return User.model_validate_json(row[0]) if row else None

    def load_users(self, tenant_id: str | None = None) -> list[User]:
        with sqlite3.connect(self.db_path) as conn:
            if tenant_id:
                rows = conn.execute(
                    "SELECT payload_json FROM af_users WHERE tenant_id = ? ORDER BY email ASC",
                    (tenant_id,),
                ).fetchall()
            else:
                rows = conn.execute("SELECT payload_json FROM af_users ORDER BY tenant_id, email ASC").fetchall()
        return [User.model_validate_json(r[0]) for r in rows]

    def delete_user(self, tenant_id: str, user_id: str) -> bool:
        with sqlite3.connect(self.db_path) as conn:
            cur = conn.execute("DELETE FROM af_users WHERE tenant_id = ? AND user_id = ?", (tenant_id, user_id))
            conn.execute("DELETE FROM af_manager_relationships WHERE tenant_id = ? AND (user_id = ? OR manager_user_id = ?)", (tenant_id, user_id, user_id))
            conn.commit()
            return cur.rowcount > 0

    def save_role(self, role: Role) -> None:
        with sqlite3.connect(self.db_path) as conn:
            conn.execute(
                "INSERT OR REPLACE INTO af_roles (tenant_id, role_code, payload_json) VALUES (?, ?, ?)",
                (role.tenant_id, role.role_code.upper(), role.model_dump_json()),
            )
            conn.commit()

    def load_roles(self, tenant_id: str) -> list[Role]:
        with sqlite3.connect(self.db_path) as conn:
            rows = conn.execute(
                "SELECT payload_json FROM af_roles WHERE tenant_id = ? ORDER BY role_code ASC",
                (tenant_id,),
            ).fetchall()
        return [Role.model_validate_json(r[0]) for r in rows]

    def save_group(self, group: Group) -> None:
        with sqlite3.connect(self.db_path) as conn:
            conn.execute(
                "INSERT OR REPLACE INTO af_groups (tenant_id, group_id, payload_json) VALUES (?, ?, ?)",
                (group.tenant_id, group.group_id, group.model_dump_json()),
            )
            conn.commit()

    def load_groups(self, tenant_id: str) -> list[Group]:
        with sqlite3.connect(self.db_path) as conn:
            rows = conn.execute(
                "SELECT payload_json FROM af_groups WHERE tenant_id = ? ORDER BY group_id ASC",
                (tenant_id,),
            ).fetchall()
        return [Group.model_validate_json(r[0]) for r in rows]

    def save_manager_relationship(self, rel: ManagerRelationship) -> None:
        with sqlite3.connect(self.db_path) as conn:
            conn.execute(
                "INSERT OR REPLACE INTO af_manager_relationships (tenant_id, user_id, manager_user_id, payload_json) VALUES (?, ?, ?, ?)",
                (rel.tenant_id, rel.user_id, rel.manager_user_id, rel.model_dump_json()),
            )
            conn.commit()

    def load_manager_relationships(self, tenant_id: str) -> list[ManagerRelationship]:
        with sqlite3.connect(self.db_path) as conn:
            rows = conn.execute(
                "SELECT payload_json FROM af_manager_relationships WHERE tenant_id = ?",
                (tenant_id,),
            ).fetchall()
        return [ManagerRelationship.model_validate_json(r[0]) for r in rows]

    def delete_manager_relationship(self, tenant_id: str, user_id: str, manager_user_id: str) -> bool:
        with sqlite3.connect(self.db_path) as conn:
            cur = conn.execute(
                "DELETE FROM af_manager_relationships WHERE tenant_id = ? AND user_id = ? AND manager_user_id = ?",
                (tenant_id, user_id, manager_user_id),
            )
            conn.commit()
            return cur.rowcount > 0

    def save_agent_identity(self, agent: AgentIdentity) -> None:
        with sqlite3.connect(self.db_path) as conn:
            conn.execute(
                "INSERT OR REPLACE INTO af_agent_identities (tenant_id, agent_id, payload_json) VALUES (?, ?, ?)",
                (agent.tenant_id, agent.agent_id, agent.model_dump_json()),
            )
            conn.commit()

    def load_agent_identities(self, tenant_id: str) -> list[AgentIdentity]:
        with sqlite3.connect(self.db_path) as conn:
            rows = conn.execute(
                "SELECT payload_json FROM af_agent_identities WHERE tenant_id = ? ORDER BY agent_id ASC",
                (tenant_id,),
            ).fetchall()
        return [AgentIdentity.model_validate_json(r[0]) for r in rows]
