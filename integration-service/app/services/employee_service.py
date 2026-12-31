"""OIC-style orchestration service for employee read integrations."""

from typing import Any
from app.config import settings
from app.errors import IntegrationError
from app.hcm_client import OracleHCMClient
from app.mappers import (
    map_absence,
    map_assignment,
    map_balance,
    map_document,
    map_employee_profile,
    map_goal,
    map_learning,
)
from app.security import CallerContext, authorize_employee_access


async def orchestrate_employee_profile(
    client: OracleHCMClient,
    caller: CallerContext,
    person_number: str,
    *,
    effective_date: str | None,
    correlation_id: str,
) -> dict[str, Any]:
    """Steps: Authorize -> Get Worker -> Get Work Relationships -> Get Assignment -> Transform."""
    authorize_employee_access(caller, person_number, write=False)
    worker = await client.get_worker_by_person_number(
        person_number, correlation_id=correlation_id, effective_date=effective_date
    )
    person_id = int(worker["PersonId"])
    wrs = await client.get_work_relationships(
        person_id, correlation_id=correlation_id, person_number=person_number, worker=worker
    )
    assignments = await client.get_assignments(
        person_id,
        correlation_id=correlation_id,
        effective_date=effective_date,
        person_number=person_number,
        worker=worker,
    )
    return map_employee_profile(
        worker,
        wrs,
        assignments,
        effective_date=effective_date,
        correlation_id=correlation_id,
        hcm_mode=settings.hcm_mode,
    )


async def orchestrate_employee_assignment(
    client: OracleHCMClient,
    caller: CallerContext,
    person_number: str,
    *,
    effective_date: str | None,
    correlation_id: str,
) -> dict[str, Any]:
    authorize_employee_access(caller, person_number, write=False)
    worker = await client.get_worker_by_person_number(
        person_number, correlation_id=correlation_id, effective_date=effective_date
    )
    assignments = await client.get_assignments(
        int(worker["PersonId"]),
        correlation_id=correlation_id,
        effective_date=effective_date,
        person_number=person_number,
        worker=worker,
    )
    if not assignments:
        raise IntegrationError(
            error_code="HCM-NOTFOUND-404",
            message=f"No active assignment found for '{person_number}' on requested date",
            http_status=404,
            retryable=False,
        )
    return map_assignment(
        worker, assignments[0], effective_date=effective_date, correlation_id=correlation_id
    )


async def orchestrate_employee_leave_info(
    client: OracleHCMClient,
    caller: CallerContext,
    person_number: str,
    *,
    correlation_id: str,
) -> dict[str, Any]:
    authorize_employee_access(caller, person_number, write=False)
    worker = await client.get_worker_by_person_number(
        person_number, correlation_id=correlation_id
    )
    person_id = int(worker["PersonId"])
    absences = await client.get_absences(
        person_number, correlation_id=correlation_id, person_id=person_id
    )
    balances = await client.get_absence_balances(
        person_number, correlation_id=correlation_id, person_id=person_id
    )
    return {
        "employeeNumber": worker.get("PersonNumber"),
        "displayName": worker.get("DisplayName"),
        "balances": [map_balance(b) for b in balances],
        "absences": [map_absence(a) for a in absences],
        "correlationId": correlation_id,
    }


async def orchestrate_employee_goals(
    client: OracleHCMClient,
    caller: CallerContext,
    person_number: str,
    *,
    correlation_id: str,
) -> dict[str, Any]:
    authorize_employee_access(caller, person_number, write=False)
    worker = await client.get_worker_by_person_number(
        person_number, correlation_id=correlation_id
    )
    goals = await client.get_goals(person_number, correlation_id=correlation_id)
    return {
        "employeeNumber": worker.get("PersonNumber"),
        "displayName": worker.get("DisplayName"),
        "totalGoals": len(goals),
        "goals": [map_goal(g) for g in goals],
        "correlationId": correlation_id,
    }


async def orchestrate_employee_learning(
    client: OracleHCMClient,
    caller: CallerContext,
    person_number: str,
    *,
    correlation_id: str,
) -> dict[str, Any]:
    authorize_employee_access(caller, person_number, write=False)
    worker = await client.get_worker_by_person_number(
        person_number, correlation_id=correlation_id
    )
    records = await client.get_learning_records(
        person_number, correlation_id=correlation_id
    )
    return {
        "employeeNumber": worker.get("PersonNumber"),
        "displayName": worker.get("DisplayName"),
        "totalRecords": len(records),
        "learningRecords": [map_learning(r) for r in records],
        "correlationId": correlation_id,
    }


async def orchestrate_employee_documents(
    client: OracleHCMClient,
    caller: CallerContext,
    person_number: str,
    *,
    correlation_id: str,
) -> dict[str, Any]:
    authorize_employee_access(caller, person_number, write=False)
    worker = await client.get_worker_by_person_number(
        person_number, correlation_id=correlation_id
    )
    docs = await client.get_documents(person_number, correlation_id=correlation_id)
    return {
        "employeeNumber": worker.get("PersonNumber"),
        "displayName": worker.get("DisplayName"),
        "totalDocuments": len(docs),
        "documents": [map_document(d) for d in docs],
        "correlationId": correlation_id,
    }
