"""Governed Execution Engine enforcing Policy -> Risk -> Approval -> Execute -> Verify -> Audit."""

import uuid
from typing import Any
from pydantic import BaseModel, Field
from agentfabric.connectors.registry import ConnectorRegistry
from agentfabric.domain import (
    AccessMode,
    Approval,
    Connection,
    ExecutionMode,
    Identity,
    Policy,
    PolicyEffect,
    Tenant,
    Tool,
    Transaction,
    TransactionStatus,
    VerificationStatus,
    compute_input_hash,
)
from agentfabric.execution.audit import AuditTrail
from agentfabric.execution.reconciliation import ReconciliationEngine
from agentfabric.execution.transaction_journal import TransactionJournal
from agentfabric.governance.approval_engine import ApprovalEngine
from agentfabric.governance.policy_engine import PolicyEngine
from agentfabric.governance.risk_engine import RiskEngine


class ExecutionResponse(BaseModel):
    transaction_id: str
    status: TransactionStatus
    policy_effect: PolicyEffect
    risk_level: str
    approval_id: str | None = None
    data: dict[str, Any] | list[dict[str, Any]] | None = None
    error: str | None = None
    replayed: bool = False
    mode: ExecutionMode = ExecutionMode.LIVE
    metadata: dict[str, Any] = Field(default_factory=dict)


class ExecutionEngine:
    def __init__(
        self,
        *,
        connectors: ConnectorRegistry,
        policy_engine: PolicyEngine,
        risk_engine: RiskEngine,
        approval_engine: ApprovalEngine,
        journal: TransactionJournal,
        audit: AuditTrail,
        reconciler: ReconciliationEngine | None = None,
    ) -> None:
        self.connectors = connectors
        self.policy_engine = policy_engine
        self.risk_engine = risk_engine
        self.approval_engine = approval_engine
        self.journal = journal
        self.audit = audit
        self.reconciler = reconciler or ReconciliationEngine()

    async def run(
        self,
        *,
        identity: Identity,
        tenant: Tenant,
        agent_id: str,
        policy: Policy,
        tool: Tool,
        connection: Connection,
        arguments: dict[str, Any],
        approval_id: str | None = None,
        mode: ExecutionMode = ExecutionMode.LIVE,
        correlation_id: str | None = None,
        idempotency_key: str | None = None,
        resume_transaction_id: str | None = None,
    ) -> ExecutionResponse:
        corr = correlation_id or f"corr-{uuid.uuid4().hex[:12]}"
        tx_id = resume_transaction_id or f"tx-{uuid.uuid4().hex[:12]}"
        input_hash = compute_input_hash(arguments)

        # 1. Risk Assessment
        risk = self.risk_engine.assess(tool, arguments)

        # 2. Policy Evaluation (ALWAYS before execution!)
        decision = self.policy_engine.evaluate(
            identity=identity,
            tenant=tenant,
            policy=policy,
            tool=tool,
            arguments=arguments,
            risk=risk,
        )
        self.audit.record(
            tenant_id=tenant.tenant_id,
            event_type="policy_evaluated",
            actor_id=identity.user_id,
            transaction_id=tx_id,
            correlation_id=corr,
            details={"tool": tool.name, "effect": decision.effect, "risk": risk.risk_level, "rule": decision.matched_rule_id},
        )

        # 3. Record durable transaction (or reuse existing APPROVAL_REQUIRED tx when resuming!)
        if resume_transaction_id:
            try:
                tx = self.journal.get(tx_id, tenant_id=tenant.tenant_id)
            except KeyError:
                tx = self.journal.create(
                    Transaction(
                        transaction_id=tx_id,
                        tenant_id=tenant.tenant_id,
                        user_id=identity.user_id,
                        agent_id=agent_id,
                        action=tool.name,
                        connector=tool.connector,
                        input_hash=input_hash,
                        policy_result=decision.effect.value,
                        risk_level=risk.risk_level,
                        execution_status=TransactionStatus.PENDING,
                        execution_mode=mode,
                        correlation_id=corr,
                        idempotency_key=idempotency_key,
                    )
                )
        else:
            tx = self.journal.create(
                Transaction(
                    transaction_id=tx_id,
                    tenant_id=tenant.tenant_id,
                    user_id=identity.user_id,
                    agent_id=agent_id,
                    action=tool.name,
                    connector=tool.connector,
                    input_hash=input_hash,
                    policy_result=decision.effect.value,
                    risk_level=risk.risk_level,
                    execution_status=TransactionStatus.PENDING,
                    execution_mode=mode,
                    correlation_id=corr,
                    idempotency_key=idempotency_key,
                )
            )

        # 4. Handle DENY
        if decision.effect == PolicyEffect.DENY:
            self.journal.update(tx_id, tenant_id=tenant.tenant_id, execution_status=TransactionStatus.CANCELLED, error=decision.reason)
            self.audit.record(
                tenant_id=tenant.tenant_id,
                event_type="policy_denied",
                actor_id=identity.user_id,
                transaction_id=tx_id,
                correlation_id=corr,
                details={"reason": decision.reason, "tool": tool.name},
            )
            return ExecutionResponse(
                transaction_id=tx_id,
                status=TransactionStatus.CANCELLED,
                policy_effect=PolicyEffect.DENY,
                risk_level=risk.risk_level.value,
                error=decision.reason,
                mode=mode,
            )

        # 5. Handle DRY_RUN / SHADOW (never executes downstream writes!)
        if mode in {ExecutionMode.DRY_RUN, ExecutionMode.SHADOW}:
            self.audit.record(
                tenant_id=tenant.tenant_id,
                event_type=f"{mode.value.lower()}_simulated",
                actor_id=identity.user_id,
                transaction_id=tx_id,
                correlation_id=corr,
                details={"tool": tool.name, "connector": tool.connector, "would_require_approval": decision.effect == PolicyEffect.REQUIRE_APPROVAL},
            )
            return ExecutionResponse(
                transaction_id=tx_id,
                status=TransactionStatus.PENDING,
                policy_effect=decision.effect,
                risk_level=risk.risk_level.value,
                mode=mode,
                metadata={
                    "simulated": True,
                    "connector": tool.connector,
                    "approval_required": decision.effect == PolicyEffect.REQUIRE_APPROVAL,
                    "approval_type": decision.required_approval_type.value if decision.required_approval_type else None,
                    "redacted_fields": sorted(decision.redacted_fields),
                },
            )

        # 6. Idempotency replay check for writes
        if idempotency_key and tool.read_or_write == AccessMode.WRITE:
            existing = self.journal.find_by_idempotency_key(tenant.tenant_id, idempotency_key)
            if existing:
                return ExecutionResponse(
                    transaction_id=existing.transaction_id,
                    status=existing.execution_status,
                    policy_effect=decision.effect,
                    risk_level=risk.risk_level.value,
                    replayed=True,
                    mode=mode,
                    metadata={"external_transaction_id": existing.external_transaction_id},
                )

        # 7. Approval Gate (REQUIRE_APPROVAL MUST have valid, unexpired Approval!)
        if decision.effect == PolicyEffect.REQUIRE_APPROVAL:
            if not approval_id:
                apr = self.approval_engine.request(
                    tenant_id=tenant.tenant_id,
                    action_id=tx_id,
                    transaction_id=tx_id,
                    requested_by=identity.user_id,
                    approval_type=decision.required_approval_type,  # type: ignore[arg-type]
                    reason=decision.reason,
                )
                self.journal.update(
                    tx_id,
                    tenant_id=tenant.tenant_id,
                    execution_status=TransactionStatus.APPROVAL_REQUIRED,
                    approval_id=apr.approval_id,
                    approval_status=apr.status.value,
                )
                self.audit.record(
                    tenant_id=tenant.tenant_id,
                    event_type="approval_requested",
                    actor_id=identity.user_id,
                    transaction_id=tx_id,
                    correlation_id=corr,
                    details={"approval_id": apr.approval_id, "approval_type": apr.approval_type.value},
                )
                return ExecutionResponse(
                    transaction_id=tx_id,
                    status=TransactionStatus.APPROVAL_REQUIRED,
                    policy_effect=PolicyEffect.REQUIRE_APPROVAL,
                    risk_level=risk.risk_level.value,
                    approval_id=apr.approval_id,
                    mode=mode,
                )

            apr: Approval = self.approval_engine.get(approval_id, tenant_id=tenant.tenant_id)
            if not apr.is_usable_for_execution():
                self.journal.update(
                    tx_id,
                    tenant_id=tenant.tenant_id,
                    execution_status=TransactionStatus.CANCELLED,
                    approval_id=apr.approval_id,
                    approval_status=apr.status.value,
                    error="Approval is expired, denied, pending, or incomplete",
                )
                return ExecutionResponse(
                    transaction_id=tx_id,
                    status=TransactionStatus.CANCELLED,
                    policy_effect=PolicyEffect.DENY,
                    risk_level=risk.risk_level.value,
                    approval_id=apr.approval_id,
                    error="Approval is expired, denied, pending, or incomplete",
                    mode=mode,
                )
            self.journal.update(
                tx_id,
                tenant_id=tenant.tenant_id,
                execution_status=TransactionStatus.APPROVED,
                approval_id=apr.approval_id,
                approval_status=apr.status.value,
            )

        # 8. Execute through Universal Connector
        self.journal.update(tx_id, tenant_id=tenant.tenant_id, execution_status=TransactionStatus.EXECUTING)
        self.audit.record(
            tenant_id=tenant.tenant_id,
            event_type="execution_started",
            actor_id=identity.user_id,
            transaction_id=tx_id,
            correlation_id=corr,
            details={"connector": tool.connector, "capability": tool.capability},
        )
        connector = self.connectors.get(tool.connector)
        cap_name = tool.capability.split(".")[-1]
        result = await connector.execute(
            connection,
            cap_name,
            arguments,
            correlation_id=corr,
            idempotency_key=idempotency_key,
        )

        # 9. Uncertain timeout -> Reconcile before failing/retrying!
        if not result.success and result.status_code == 504 and tool.read_or_write == AccessMode.WRITE:
            rec = await self.reconciler.reconcile(
                connector,
                connection,
                cap_name,
                {"idempotency_key": idempotency_key, **arguments},
                correlation_id=corr,
            )
            if rec.verification_status == VerificationStatus.VERIFIED:
                self.journal.update(
                    tx_id,
                    tenant_id=tenant.tenant_id,
                    execution_status=TransactionStatus.VERIFIED,
                    verification_status=VerificationStatus.VERIFIED,
                    external_transaction_id=rec.external_transaction_id,
                )
                self.audit.record(
                    tenant_id=tenant.tenant_id,
                    event_type="verification_completed",
                    actor_id=identity.user_id,
                    transaction_id=tx_id,
                    correlation_id=corr,
                    details={"reconciled": True, "external_id": rec.external_transaction_id},
                )
                return ExecutionResponse(
                    transaction_id=tx_id,
                    status=TransactionStatus.VERIFIED,
                    policy_effect=decision.effect,
                    risk_level=risk.risk_level.value,
                    data=rec.details,
                    mode=mode,
                )
            self.journal.update(
                tx_id,
                tenant_id=tenant.tenant_id,
                execution_status=TransactionStatus.RECONCILIATION_REQUIRED,
                verification_status=rec.verification_status,
                error=result.error_message,
            )
            return ExecutionResponse(
                transaction_id=tx_id,
                status=TransactionStatus.RECONCILIATION_REQUIRED,
                policy_effect=decision.effect,
                risk_level=risk.risk_level.value,
                error="Outcome uncertain after timeout; reconciliation required",
                mode=mode,
            )

        if not result.success:
            self.journal.update(
                tx_id,
                tenant_id=tenant.tenant_id,
                execution_status=TransactionStatus.FAILED,
                retry_count=result.retry_count,
                error=result.error_message,
            )
            self.audit.record(
                tenant_id=tenant.tenant_id,
                event_type="execution_failed",
                actor_id=identity.user_id,
                transaction_id=tx_id,
                correlation_id=corr,
                details={"error_code": result.error_code, "error": result.error_message},
            )
            return ExecutionResponse(
                transaction_id=tx_id,
                status=TransactionStatus.FAILED,
                policy_effect=decision.effect,
                risk_level=risk.risk_level.value,
                error=result.error_message,
                mode=mode,
            )

        # 10. Success -> Mark VERIFIED (or SUCCEEDED) + Audit
        final_status = (
            TransactionStatus.VERIFIED if tool.read_or_write == AccessMode.WRITE else TransactionStatus.SUCCEEDED
        )
        ver_status = (
            VerificationStatus.VERIFIED if tool.read_or_write == AccessMode.WRITE else VerificationStatus.NOT_STARTED
        )
        self.journal.update(
            tx_id,
            tenant_id=tenant.tenant_id,
            execution_status=final_status,
            verification_status=ver_status,
            external_transaction_id=result.external_transaction_id,
            retry_count=result.retry_count,
        )
        self.audit.record(
            tenant_id=tenant.tenant_id,
            event_type="execution_completed",
            actor_id=identity.user_id,
            transaction_id=tx_id,
            correlation_id=corr,
            details={"status": final_status.value, "external_id": result.external_transaction_id},
        )
        return ExecutionResponse(
            transaction_id=tx_id,
            status=final_status,
            policy_effect=decision.effect,
            risk_level=risk.risk_level.value,
            data=result.data,
            mode=mode,
        )
