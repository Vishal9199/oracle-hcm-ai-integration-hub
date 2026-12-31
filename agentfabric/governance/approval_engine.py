"""Auditable Approval Engine supporting USER, MANAGER, DUAL, and ADMIN approvals."""

import uuid
from datetime import datetime, timedelta
from agentfabric.domain import (
    Approval,
    ApprovalStatus,
    ApprovalType,
    IdentityContext,
    RoleCode,
    utc_now,
)

# Approval types that require an INDEPENDENT identity (requester != approver)
INDEPENDENT_APPROVAL_TYPES: frozenset[ApprovalType] = frozenset({
    ApprovalType.MANAGER_APPROVAL,
    ApprovalType.HR_APPROVAL,
    ApprovalType.DUAL_APPROVAL,
    ApprovalType.ADMIN_APPROVAL,
})


class SeparationOfDutiesError(ValueError):
    """Raised when a requester attempts to self-approve or an unauthorized identity approves."""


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
        self,
        approval_id: str,
        *,
        tenant_id: str,
        approver_id: str,
        approver_ctx: IdentityContext | None = None,
        manager_graph: object | None = None,
        now: datetime | None = None,
    ) -> Approval:
        ref = now or utc_now()
        apr = self.get(approval_id, tenant_id=tenant_id)
        if apr.is_expired(ref):
            expired = apr.model_copy(update={"status": ApprovalStatus.EXPIRED, "decided_at": ref})
            self._approvals[approval_id] = expired
            raise ValueError("Cannot approve an expired approval request")
        if apr.status in {ApprovalStatus.DENIED, ApprovalStatus.CANCELLED, ApprovalStatus.EXPIRED}:
            raise ValueError(f"Cannot approve request in status '{apr.status}'")

        effective_approver_id = approver_ctx.user_id if approver_ctx is not None else approver_id

        # Separation of Duties (SoD): requester can NEVER self-approve independent actions
        if apr.approval_type in INDEPENDENT_APPROVAL_TYPES and effective_approver_id == apr.requested_by:
            raise SeparationOfDutiesError(
                f"Separation of duties violation: requester '{apr.requested_by}' cannot approve "
                f"their own {apr.approval_type.value} request '{approval_id}'."
            )

        # Optional verified IdentityContext authorization for the approver
        if approver_ctx is not None:
            if not approver_ctx.is_active():
                raise SeparationOfDutiesError(
                    f"Approver '{approver_ctx.user_id}' is not active (status={approver_ctx.user_status.value})"
                )
            if approver_ctx.tenant_id != apr.tenant_id:
                raise SeparationOfDutiesError("Cross-tenant approval denied")
            self._verify_approver_authority(apr, approver_ctx, manager_graph)

        approvers = list(apr.approved_by)
        if effective_approver_id in approvers:
            raise SeparationOfDutiesError(
                f"Approver '{effective_approver_id}' has already approved '{approval_id}'"
            )
        approvers.append(effective_approver_id)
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

    @staticmethod
    def _verify_approver_authority(
        apr: Approval, ctx: IdentityContext, manager_graph: object | None
    ) -> None:
        if apr.approval_type == ApprovalType.USER_CONFIRMATION:
            if ctx.user_id != apr.requested_by and not ctx.has_any_role(RoleCode.HR_ADMIN, RoleCode.TENANT_ADMIN):
                raise SeparationOfDutiesError("Only the requester or tenant/HR admin may confirm this action")
            return
        if apr.approval_type == ApprovalType.HR_APPROVAL:
            if not ctx.has_role(RoleCode.HR_ADMIN):
                raise SeparationOfDutiesError("HR_APPROVAL requires HR_ADMIN role")
            return
        if apr.approval_type == ApprovalType.ADMIN_APPROVAL:
            if not ctx.has_any_role(RoleCode.TENANT_ADMIN, RoleCode.HR_ADMIN):
                raise SeparationOfDutiesError("ADMIN_APPROVAL requires TENANT_ADMIN or HR_ADMIN role")
            return
        if apr.approval_type == ApprovalType.MANAGER_APPROVAL:
            if not ctx.has_any_role(RoleCode.MANAGER, RoleCode.DIRECTOR, RoleCode.HR_ADMIN):
                raise SeparationOfDutiesError("MANAGER_APPROVAL requires MANAGER, DIRECTOR, or HR_ADMIN role")
            if manager_graph is not None and not ctx.has_role(RoleCode.HR_ADMIN):
                allow_indirect = ctx.has_role(RoleCode.DIRECTOR)
                can_access = getattr(manager_graph, "can_access_user", None)
                if callable(can_access) and not can_access(
                    apr.tenant_id, ctx.user_id, apr.requested_by, allow_indirect=allow_indirect
                ):
                    raise SeparationOfDutiesError(
                        f"Approver '{ctx.user_id}' does not manage requester '{apr.requested_by}'"
                    )
            return
        if apr.approval_type == ApprovalType.DUAL_APPROVAL:
            if not ctx.has_any_role(
                RoleCode.MANAGER, RoleCode.DIRECTOR, RoleCode.HR_ADMIN, RoleCode.TENANT_ADMIN
            ):
                raise SeparationOfDutiesError(
                    "DUAL_APPROVAL requires authorized manager, director, HR admin, or tenant admin"
                )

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
