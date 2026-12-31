"""Capability Registry with strict lifecycle governance (DRAFT -> REVIEW -> APPROVED -> PUBLISHED)."""

from agentfabric.domain import (
    Capability,
    Environment,
    LifecycleStatus,
    PromotionMetadata,
    utc_now,
)

ALLOWED_TRANSITIONS: dict[LifecycleStatus, set[LifecycleStatus]] = {
    LifecycleStatus.DRAFT: {LifecycleStatus.REVIEW, LifecycleStatus.DISABLED},
    LifecycleStatus.REVIEW: {LifecycleStatus.APPROVED, LifecycleStatus.DRAFT, LifecycleStatus.DISABLED},
    LifecycleStatus.TESTING: {LifecycleStatus.APPROVED, LifecycleStatus.DRAFT, LifecycleStatus.DISABLED},
    LifecycleStatus.APPROVED: {LifecycleStatus.PUBLISHED, LifecycleStatus.TESTING, LifecycleStatus.DISABLED},
    LifecycleStatus.PUBLISHED: {LifecycleStatus.DISABLED},
    LifecycleStatus.DISABLED: {LifecycleStatus.DRAFT, LifecycleStatus.REVIEW},
}


class CapabilityRegistry:
    def __init__(self) -> None:
        self._caps: dict[str, Capability] = {}

    def register(self, capability: Capability) -> Capability:
        self._caps[capability.capability_id] = capability
        return capability

    def get(self, capability_id: str) -> Capability:
        if capability_id not in self._caps:
            raise KeyError(f"Capability '{capability_id}' not found")
        return self._caps[capability_id]

    def transition(
        self,
        capability_id: str,
        target_status: LifecycleStatus,
        *,
        actor: str = "system",
        to_environment: Environment | None = None,
        notes: str | None = None,
    ) -> Capability:
        cap = self.get(capability_id)
        if target_status not in ALLOWED_TRANSITIONS.get(cap.lifecycle_status, set()):
            raise ValueError(
                f"Illegal lifecycle transition: {cap.lifecycle_status} -> {target_status} "
                f"for '{capability_id}'. Generated capabilities cannot bypass REVIEW/APPROVED."
            )
        promo = PromotionMetadata(
            from_environment=cap.promotion.to_environment,
            to_environment=to_environment or cap.promotion.to_environment,
            promoted_by=actor,
            promoted_at=utc_now(),
            notes=notes,
        )
        updated = cap.model_copy(update={"lifecycle_status": target_status, "promotion": promo})
        self._caps[capability_id] = updated
        return updated

    def list_capabilities(
        self,
        *,
        connector_id: str | None = None,
        status: LifecycleStatus | None = None,
    ) -> list[Capability]:
        result = list(self._caps.values())
        if connector_id:
            result = [c for c in result if c.connector_id == connector_id]
        if status:
            result = [c for c in result if c.lifecycle_status == status]
        return result
