"""Fine-grained business-oriented MCP tools for leave information, absence submission, and withdrawal."""

from typing import Any
from app.client import IntegrationClientError, OrchestrationClient
from app.semantic_mapper import to_semantic_leave_info, to_semantic_leave_result


async def run_get_employee_leave_information(
    client: OrchestrationClient,
    employee_id: str,
    *,
    caller_token: str | None = None,
    correlation_id: str | None = None,
) -> dict[str, Any]:
    try:
        data = await client.invoke(
            "employee_leave",
            {"personNumber": employee_id},
            caller_token=caller_token,
            correlation_id=correlation_id,
        )
        return to_semantic_leave_info(data)
    except IntegrationClientError as exc:
        return {"error": True, **exc.payload}


async def run_create_employee_absence(
    client: OrchestrationClient,
    employee_id: str,
    leave_type: str,
    start_date: str,
    end_date: str,
    comments: str | None = None,
    confirmed: bool = False,
    idempotency_key: str | None = None,
    *,
    caller_token: str | None = None,
    correlation_id: str | None = None,
) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "personNumber": employee_id,
        "absenceType": leave_type,
        "startDate": start_date,
        "endDate": end_date,
        "comments": comments,
        "confirmed": confirmed,
    }
    if idempotency_key:
        payload["idempotencyKey"] = idempotency_key
    try:
        data = await client.invoke(
            "leave_request",
            payload,
            caller_token=caller_token,
            correlation_id=correlation_id,
            idempotency_key=idempotency_key,
        )
        return to_semantic_leave_result(data)
    except IntegrationClientError as exc:
        return {"error": True, **exc.payload}


async def run_withdraw_employee_absence(
    client: OrchestrationClient,
    employee_id: str,
    absence_id: str,
    comments: str | None = None,
    *,
    caller_token: str | None = None,
    correlation_id: str | None = None,
) -> dict[str, Any]:
    try:
        data = await client.invoke(
            "withdraw_absence",
            {"personNumber": employee_id, "comments": comments},
            caller_token=caller_token,
            correlation_id=correlation_id,
            method="PATCH",
            path_params={"absence_id": absence_id},
        )
        return data
    except IntegrationClientError as exc:
        return {"error": True, **exc.payload}
