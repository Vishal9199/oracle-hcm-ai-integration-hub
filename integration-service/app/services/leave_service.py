"""OIC-style orchestration for end-to-end Leave Request submission.

Flow:
1. Authorize caller (AuthZ write scope + employee access)
2. Validate dates & absence type
3. Fetch worker & active assignment (effective on leave startDate)
4. Inspect existing absences & balances
5. Enforce explicit human confirmation gate (confirmed=True required before POST)
6. Build deterministic Idempotency-Key
7. Create absence in Oracle HCM (with POST timeout reconciliation)
8. Transform & return enterprise transaction summary
"""

from datetime import date
from typing import Any
from app.errors import IntegrationError
from app.hcm_client import OracleHCMClient
from app.idempotency import build_leave_idempotency_key
from app.mappers import map_absence
from app.schemas import LeaveRequestInput
from app.security import CallerContext, authorize_employee_access

ALLOWED_ABSENCE_TYPES = {"Annual Leave", "Sick Leave", "Casual Leave", "Unpaid Leave"}


async def orchestrate_leave_request(
    client: OracleHCMClient,
    caller: CallerContext,
    req: LeaveRequestInput,
    *,
    header_idempotency_key: str | None,
    correlation_id: str,
) -> tuple[dict[str, Any], int]:
    authorize_employee_access(caller, req.personNumber, write=True)

    # Validate absence type
    if req.absenceType not in ALLOWED_ABSENCE_TYPES:
        raise IntegrationError(
            error_code="INT-VALIDATION-010",
            message=f"Invalid absence type '{req.absenceType}'. Allowed: {sorted(ALLOWED_ABSENCE_TYPES)}",
            http_status=400,
            retryable=False,
        )

    # Validate date range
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

    # Validate worker & assignment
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

    # Inspect balances & existing absences
    balances = await client.get_absence_balances(
        req.personNumber, correlation_id=correlation_id, person_id=person_id
    )
    matching_balance = next(
        (b for b in balances if b.get("AbsenceType") == req.absenceType), None
    )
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

    # Explicit confirmation gate before mutating enterprise HCM state
    if not req.confirmed:
        return (
            {
                "status": "CONFIRMATION_REQUIRED",
                "message": (
                    f"Please confirm that you want to submit {duration_days:g} day(s) of "
                    f"{req.absenceType} for {worker.get('DisplayName')} ({req.personNumber}) "
                    f"from {req.startDate} to {req.endDate}."
                ),
                "preview": {
                    "employeeNumber": req.personNumber,
                    "displayName": worker.get("DisplayName"),
                    "departmentName": primary_asg.get("DepartmentName"),
                    "absenceType": req.absenceType,
                    "startDate": req.startDate,
                    "endDate": req.endDate,
                    "durationDays": duration_days,
                    "remainingBalanceBefore": remaining_before,
                    "idempotencyKey": idem_key,
                },
                "correlationId": correlation_id,
            },
            200,
        )

    # Validate sufficient balance (fail fast before POST)
    if remaining_before is not None and remaining_before < duration_days:
        raise IntegrationError(
            error_code="INT-VALIDATION-013",
            message=(
                f"Insufficient {req.absenceType} balance: "
                f"remaining={remaining_before}, requested={duration_days}."
            ),
            http_status=400,
            retryable=False,
        )

    hcm_payload = {
        "PersonId": worker["PersonId"],
        "PersonNumber": req.personNumber,
        "AbsenceType": req.absenceType,
        "StartDate": req.startDate,
        "EndDate": req.endDate,
        "Comments": req.comments or "Submitted via Oracle HCM AI Integration Hub",
    }

    created, status_code, retry_count = await client.create_absence(
        hcm_payload,
        correlation_id=correlation_id,
        idempotency_key=idem_key,
        person_number=req.personNumber,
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
