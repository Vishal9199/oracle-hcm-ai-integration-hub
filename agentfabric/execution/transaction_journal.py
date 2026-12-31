"""Durable-ready Transaction Journal tracking every AI action lifecycle."""

from typing import Any
from agentfabric.domain import Transaction, TransactionStatus, VerificationStatus, utc_now


class TransactionJournal:
    def __init__(self) -> None:
        self._txs: dict[str, Transaction] = {}

    def create(self, tx: Transaction) -> Transaction:
        self._txs[tx.transaction_id] = tx
        return tx

    def get(self, transaction_id: str, *, tenant_id: str) -> Transaction:
        tx = self._txs.get(transaction_id)
        if not tx or tx.tenant_id != tenant_id:
            raise KeyError(f"Transaction '{transaction_id}' not found for tenant '{tenant_id}'")
        return tx

    def update(self, transaction_id: str, *, tenant_id: str, **fields: Any) -> Transaction:
        tx = self.get(transaction_id, tenant_id=tenant_id)
        fields["updated_at"] = utc_now()
        updated = tx.model_copy(update=fields)
        self._txs[transaction_id] = updated
        return updated

    def find_by_idempotency_key(
        self, tenant_id: str, idempotency_key: str
    ) -> Transaction | None:
        for tx in self._txs.values():
            if (
                tx.tenant_id == tenant_id
                and tx.idempotency_key == idempotency_key
                and tx.execution_status in {TransactionStatus.SUCCEEDED, TransactionStatus.VERIFIED}
            ):
                return tx
        return None

    def list_transactions(
        self,
        *,
        tenant_id: str,
        status: TransactionStatus | None = None,
        verification_status: VerificationStatus | None = None,
    ) -> list[Transaction]:
        rows = [t for t in self._txs.values() if t.tenant_id == tenant_id]
        if status:
            rows = [t for t in rows if t.execution_status == status]
        if verification_status:
            rows = [t for t in rows if t.verification_status == verification_status]
        return rows
