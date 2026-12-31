"""5-Tier Field-Level Data Classification & PII Redaction before AI / UI exposure.

Tiers:
  PUBLIC       -> unrestricted
  INTERNAL     -> authenticated tenant users
  CONFIDENTIAL -> self, manager, director, HR_ADMIN
  SENSITIVE    -> self or HR_ADMIN (never exposed to peers, ordinary managers, or PLATFORM_ADMIN)
  RESTRICTED   -> HR_ADMIN only (medical/health leave notes, SSN, gov IDs, DOB)
"""

from typing import Any
from agentfabric.domain import DataClassification, IdentityContext, RoleCode

FIELD_CLASSIFICATIONS: dict[str, DataClassification] = {
    "public_title": DataClassification.PUBLIC,
    "employee_id": DataClassification.INTERNAL,
    "person_number": DataClassification.INTERNAL,
    "full_name": DataClassification.INTERNAL,
    "display_name": DataClassification.INTERNAL,
    "email": DataClassification.INTERNAL,
    "department": DataClassification.INTERNAL,
    "job_title": DataClassification.INTERNAL,
    "employment_status": DataClassification.INTERNAL,
    "work_location": DataClassification.CONFIDENTIAL,
    "manager": DataClassification.CONFIDENTIAL,
    "manager_id": DataClassification.CONFIDENTIAL,
    "salary": DataClassification.SENSITIVE,
    "compensation": DataClassification.SENSITIVE,
    "base_pay": DataClassification.SENSITIVE,
    "bank_account": DataClassification.SENSITIVE,
    "iban": DataClassification.SENSITIVE,
    "ssn": DataClassification.RESTRICTED,
    "national_id": DataClassification.RESTRICTED,
    "government_id": DataClassification.RESTRICTED,
    "date_of_birth": DataClassification.RESTRICTED,
    "dob": DataClassification.RESTRICTED,
    "health_details": DataClassification.RESTRICTED,
    "medical_reason": DataClassification.RESTRICTED,
}

REDACTION_MARKER = "[REDACTED:{tier}]"


def classify_field(field_name: str) -> DataClassification:
    return FIELD_CLASSIFICATIONS.get(field_name.strip().lower(), DataClassification.INTERNAL)


def _is_field_allowed(
    tier: DataClassification, ctx: IdentityContext, *, is_self: bool
) -> bool:
    if tier in {DataClassification.PUBLIC, DataClassification.INTERNAL}:
        return True
    if ctx.has_role(RoleCode.HR_ADMIN):
        return True
    if tier == DataClassification.CONFIDENTIAL:
        return is_self or ctx.has_any_role(RoleCode.MANAGER, RoleCode.DIRECTOR)
    if tier == DataClassification.SENSITIVE:
        return is_self
    # RESTRICTED -> HR_ADMIN only (never raw to AI or non-HR roles!)
    return False


def filter_payload_for_identity(
    payload: Any,
    ctx: IdentityContext,
    *,
    is_self: bool = False,
) -> tuple[Any, list[str]]:
    """Recursively redacts fields above caller clearance. Returns (filtered_payload, redacted_field_names)."""
    redacted: list[str] = []

    def _walk(obj: Any) -> Any:
        if isinstance(obj, list):
            return [_walk(item) for item in obj]
        if isinstance(obj, dict):
            out: dict[str, Any] = {}
            for k, v in obj.items():
                tier = classify_field(k)
                if not _is_field_allowed(tier, ctx, is_self=is_self):
                    redacted.append(k)
                    out[k] = REDACTION_MARKER.format(tier=tier.value)
                else:
                    out[k] = _walk(v)
            return out
        return obj

    return _walk(payload), sorted(set(redacted))
