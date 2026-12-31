"""Lightweight SQLite durable persistence for local AgentFabric Transaction Journal & Audit."""

import json
import sqlite3
from pathlib import Path
from agentfabric.domain import AuditEvent, Transaction

SQLITE_SCHEMA = """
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
"""


class SQLiteControlPlaneStore:
    def __init__(self, db_path: str | Path = "./agentfabric_local.db") -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        with sqlite3.connect(self.db_path) as conn:
            conn.executescript(SQLITE_SCHEMA)
            conn.commit()

    def save_transaction(self, tx: Transaction) -> None:
        with sqlite3.connect(self.db_path) as conn:
            conn.execute(
                "INSERT OR REPLACE INTO af_transactions (transaction_id, tenant_id, payload_json, updated_at) VALUES (?, ?, ?, ?)",
                (tx.transaction_id, tx.tenant_id, tx.model_dump_json(), tx.updated_at.isoformat()),
            )
            conn.commit()

    def load_transactions(self, tenant_id: str) -> list[Transaction]:
        with sqlite3.connect(self.db_path) as conn:
            rows = conn.execute(
                "SELECT payload_json FROM af_transactions WHERE tenant_id = ? ORDER BY updated_at DESC",
                (tenant_id,),
            ).fetchall()
        return [Transaction.model_validate_json(r[0]) for r in rows]

    def append_audit(self, event: AuditEvent) -> None:
        with sqlite3.connect(self.db_path) as conn:
            conn.execute(
                "INSERT INTO af_audit_events (event_id, tenant_id, prev_hash, event_hash, payload_json) VALUES (?, ?, ?, ?, ?)",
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
