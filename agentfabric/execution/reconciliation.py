"""Generalized Reconciliation Engine for uncertain write outcomes (e.g. POST timeouts)."""

from dataclasses import dataclass
from typing import Any
from agentfabric.connectors.base import EnterpriseConnector
from agentfabric.domain import Connection, VerificationStatus


@dataclass
class ReconciliationOutcome:
    verification_status: VerificationStatus
    external_transaction_id: str | None = None
    safe_to_retry: bool = False
    details: dict[str, Any] | None = None


class ReconciliationEngine:
    async def reconcile(
        self,
        connector: EnterpriseConnector,
        connection: Connection,
        capability_name: str,
        context: dict[str, Any],
        *,
        correlation_id: str,
    ) -> ReconciliationOutcome:
        res = await connector.verify(
            connection, capability_name, context, correlation_id=correlation_id
        )
        if res.success:
            return ReconciliationOutcome(
                verification_status=VerificationStatus.VERIFIED,
                external_transaction_id=res.external_transaction_id,
                safe_to_retry=False,
                details=res.data if isinstance(res.data, dict) else {"result": res.data},
            )
        if res.status_code == 404:
            return ReconciliationOutcome(
                verification_status=VerificationStatus.NOT_FOUND,
                safe_to_retry=True,
                details={"reason": res.error_message},
            )
        return ReconciliationOutcome(
            verification_status=VerificationStatus.UNCERTAIN,
            safe_to_retry=False,
            details={"reason": res.error_message, "code": res.error_code},
        )
