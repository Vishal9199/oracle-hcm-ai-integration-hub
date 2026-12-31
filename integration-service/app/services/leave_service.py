"""OIC-style orchestration for Leave Request submission & withdrawal.

Supports declarative per-customer mapping via customer_profile.py (FDE pattern)
and mode-aware Fusion lowerCamelCase vs mock PascalCase payloads.
"""

from datetime import date
from typing import Any
from app.config import settings
from app.customer_profile import load_customer_profile
from app.errors import IntegrationError
from app.hcm_client import OracleHCMClient
from app.idempotency import build_leave_idempotency_key
from app.mappers import map_absence
from app.schemas import LeaveRequestInput
from app.security import CallerContext, authorize_employee_access


def _match_balance(balances: list[dict[str, Any]], mapped_type: str) -> dict[str, Any] | None:
    target = mapped_type.lower()
    for b in balances:
        candidates = [
            str(b.get("AbsenceType") or ""),
            str(b.get("planTypeCode") or ""),
            str(b.get("PlanName") or ""),
            str(b.get("assignmentName") or ""),
        ]
        if any(target == c.lower() or target in c.lower() for c in candidates if c):
            return b
    return None


async def orchestrate_leave_request(
    client: OracleHCMClient,
    caller: CallerContext,
    req: LeaveRequestInput,
    *,
    header_idempotency_key: str | None,
    correlation_id: str,
) -> tuple[dict[str, Any], int]:
    authorize_employee_access(caller, req.personNumber, write=True)
    profile = load_customer_profile()
    allowed_types = set(profile["allowedAbsenceTypes"])
    type_map: dict[str, str] = profile["absenceTypeMap"]
    canonical_type = type_map.get(req.absenceType, req.absenceType)

    if canonical_type not in allowed_types and req.absenceType not in allowed_types:
        raise IntegrationError(
            error_code="INT-VALIDATION-010",
            message=f"Invalid absence type '{req.absenceType}'. Allowed: {sorted(allowed_types)}",
            http_status=400,
            retryable=False,
        )

    try:
        start_dt = date.fromisoformat(req.startDate)
        end_dt = date.fromisoformat(req.endDate)
    except ValueError as exc:
        raise IntegrationError(
            error_code="INT-VALIDATION-011",
            message="Invalid date format. Expected YYYY-MM-DD.",
            http_status=400,
            retryable=False,
        ) from exc

    if start_dt > end_dt:
        raise IntegrationError(
            error_code="INT-VALIDATION-012",
            message="Leave startDate cannot be after endDate.",
            http_status=400,
            retryable=False,
        )

    duration_days = float((end_dt - start_dt).days + 1)

    worker = await client.get_worker_by_person_number(
        req.personNumber, correlation_id=correlation_id, effective_date=req.startDate
    )
    person_id = int(worker["PersonId"])
    assignments = await client.get_assignments(
        person_id,
        correlation_id=correlation_id,
        effective_date=req.startDate,
        person_number=req.personNumber,
        worker=worker,
    )
    primary_asg = assignments[0] if assignments else {}

    balances = await client.get_absence_balances(
        req.personNumber, correlation_id=correlation_id, person_id=person_id
    )
    matching_balance = _match_balance(balances, canonical_type)
    raw_remaining = (
        matching_balance.get("RemainingDays")
        if matching_balance and matching_balance.get("RemainingDays") is not None
        else (
            matching_balance.get("balanceAsOfBalanceCalculationDate")
            if matching_balance
            else None
        )
    )
    remaining_before = float(raw_remaining) if raw_remaining is not None else None

    idem_key = (
        header_idempotency_key
        or req.idempotencyKey
        or build_leave_idempotency_key(req.personNumber, req.startDate, req.endDate)
    )

    if not req.confirmed:
        return (
            {
                "status": "CONFIRMATION_REQUIRED",
                "message": (
                    f"Please confirm that you want to submit {duration_days:g} day(s) of "
                    f"{canonical_type} for {worker.get('DisplayName')} ({req.personNumber}) "
                    f"from {req.startDate} to {req.endDate}."
                ),
                "preview": {
                    "employeeNumber": req.personNumber,
                    "displayName": worker.get("DisplayName"),
                    "departmentName": primary_asg.get("DepartmentName"),
                    "absenceType": canonical_type,
                    "startDate": req.startDate,
                    "endDate": req.endDate,
                    "durationDays": duration_days,
                    "remainingBalanceBefore": remaining_before,
                    "idempotencyKey": idem_key,
                    "targetMode": settings.hcm_mode,
                },
                "correlationId": correlation_id,
            },
            200,
        )

    if remaining_before is not None and remaining_before < duration_days:
        raise IntegrationError(
            error_code="INT-VALIDATION-013",
            message=(
                f"Insufficient {canonical_type} balance: "
                f"remaining={remaining_before}, requested={duration_days}."
            ),
            http_status=400,
            retryable=False,
        )

    if settings.hcm_mode == "oracle":
        # Real Oracle Fusion Cloud HCM lowerCamelCase payload + customer defaults/DFFs
        hcm_payload: dict[str, Any] = {
            **profile.get("oracleAbsenceDefaults", {}),
            "personId": person_id,
            "absenceType": canonical_type,
            "startDate": req.startDate,
            "endDate": req.endDate,
            "comments": req.comments or "Submitted via Oracle HCM AI Integration Hub",
        }
    else:
        hcm_payload = {
            "PersonId": person_id,
            "PersonNumber": req.personNumber,
            "AbsenceType": canonical_type,
            "StartDate": req.startDate,
            "EndDate": req.endDate,
            "Comments": req.comments or "Submitted via Oracle HCM AI Integration Hub",
        }

    created, status_code, retry_count = await client.create_absence(
        hcm_payload,
        correlation_id=correlation_id,
        idempotency_key=idem_key,
        person_number=req.personNumber,
        person_id=person_id,
        start_date=req.startDate,
        end_date=req.endDate,
    )

    return (
        {
            "status": "SUBMITTED" if status_code == 201 else "REPLAYED_EXISTING",
            "transaction": map_absence(created),
            "departmentAtLeaveDate": primary_asg.get("DepartmentName"),
            "retryCount": retry_count,
            "idempotencyKey": idem_key,
            "correlationId": correlation_id,
        },
        status_code,
    )


async def orchestrate_withdraw_absence(
    client: OracleHCMClient,
    caller: CallerContext,
    absence_id: str | int,
    person_number: str,
    *,
    comments: str | None = None,
    correlation_id: str,
) -> dict[str, Any]:
    authorize_employee_access(caller, person_number, write=True)
    updated = await client.withdraw_absence(
        absence_id, comments=comments, correlation_id=correlation_id, person_number=person_number
    )
    return {
        "status": "WITHDRAWN",
        "transaction": map_absence(updated),
        "correlationId": correlation_id,
    }
