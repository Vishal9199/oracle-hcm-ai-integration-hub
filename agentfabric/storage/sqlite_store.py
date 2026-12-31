"""Durable SQLite persistence for local AgentFabric Control Plane state.

Persists: tenants, approvals, pending_actions, transactions, audit_events (hash-chained),
capabilities, and evaluations — so ZERO state is lost across server restarts.
"""

import json
import sqlite3
from pathlib import Path
from typing import Any
from agentfabric.domain import Approval, AuditEvent, Capability, Connection, Policy, Tenant, Transaction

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
