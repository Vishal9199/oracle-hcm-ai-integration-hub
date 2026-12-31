"""Auditable Approval Engine supporting USER, MANAGER, DUAL, and ADMIN approvals."""

import uuid
from datetime import datetime, timedelta
from agentfabric.domain import Approval, ApprovalStatus, ApprovalType, utc_now


class ApprovalEngine:
    def __init__(self, default_ttl_minutes: int = 30) -> None:
        self._default_ttl = timedelta(minutes=default_ttl_minutes)
        self._approvals: dict[str, Approval] = {}

    def request(
        self,
        *,
        tenant_id: str,
        action_id: str,
        requested_by: str,
        approval_type: ApprovalType,
        transaction_id: str | None = None,
        reason: str = "",
        ttl_minutes: int | None = None,
    ) -> Approval:
        now = utc_now()
        ttl = timedelta(minutes=ttl_minutes) if ttl_minutes is not None else self._default_ttl
        required_count = 2 if approval_type == ApprovalType.DUAL_APPROVAL else 1
        approval = Approval(
            approval_id=f"apr-{uuid.uuid4().hex[:12]}",
            tenant_id=tenant_id,
            transaction_id=transaction_id,
            action_id=action_id,
            approval_type=approval_type,
            status=ApprovalStatus.PENDING,
            requested_by=requested_by,
            approvers_required=required_count,
            reason=reason,
            requested_at=now,
            expires_at=now + ttl,
        )
        self._approvals[approval.approval_id] = approval
        return approval

    def get(self, approval_id: str, *, tenant_id: str) -> Approval:
        apr = self._approvals.get(approval_id)
        if not apr or apr.tenant_id != tenant_id:
            raise KeyError(f"Approval '{approval_id}' not found for tenant '{tenant_id}'")
        return apr

    def approve(
        self, approval_id: str, *, tenant_id: str, approver_id: str, now: datetime | None = None
    ) -> Approval:
        ref = now or utc_now()
        apr = self.get(approval_id, tenant_id=tenant_id)
        if apr.is_expired(ref):
            expired = apr.model_copy(update={"status": ApprovalStatus.EXPIRED, "decided_at": ref})
            self._approvals[approval_id] = expired
            raise ValueError("Cannot approve an expired approval request")
        if apr.status in {ApprovalStatus.DENIED, ApprovalStatus.CANCELLED, ApprovalStatus.EXPIRED}:
            raise ValueError(f"Cannot approve request in status '{apr.status}'")
        approvers = list(apr.approved_by)
        if approver_id not in approvers:
            approvers.append(approver_id)
        new_status = (
            ApprovalStatus.APPROVED if len(approvers) >= apr.approvers_required else ApprovalStatus.PENDING
        )
        updated = apr.model_copy(
            update={
                "approved_by": approvers,
                "status": new_status,
                "decided_at": ref if new_status == ApprovalStatus.APPROVED else None,
            }
        )
        self._approvals[approval_id] = updated
        return updated

    def deny(self, approval_id: str, *, tenant_id: str, denier_id: str, reason: str = "") -> Approval:
        apr = self.get(approval_id, tenant_id=tenant_id)
        updated = apr.model_copy(
            update={
                "status": ApprovalStatus.DENIED,
                "denied_by": denier_id,
                "reason": reason or apr.reason,
                "decided_at": utc_now(),
            }
        )
        self._approvals[approval_id] = updated
        return updated

    def cancel(self, approval_id: str, *, tenant_id: str) -> Approval:
        apr = self.get(approval_id, tenant_id=tenant_id)
        updated = apr.model_copy(update={"status": ApprovalStatus.CANCELLED, "decided_at": utc_now()})
        self._approvals[approval_id] = updated
        return updated

    def expire_overdue(self, *, now: datetime | None = None) -> int:
        ref = now or utc_now()
        count = 0
        for aid, apr in list(self._approvals.items()):
            if apr.status == ApprovalStatus.PENDING and apr.is_expired(ref):
                self._approvals[aid] = apr.model_copy(
                    update={"status": ApprovalStatus.EXPIRED, "decided_at": ref}
                )
                count += 1
        return count

    def list_approvals(
        self, *, tenant_id: str, status: ApprovalStatus | None = None
    ) -> list[Approval]:
        self.expire_overdue()
        rows = [a for a in self._approvals.values() if a.tenant_id == tenant_id]
        if status:
            rows = [a for a in rows if a.status == status]
        return rows
